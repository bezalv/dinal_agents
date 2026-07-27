"""
ДИНАЛ · рендерер: спека блоков -> .pptx через движок дизайн-кода.

Никакого клонирования шаблона. Каждый слайд рисуется с нуля из примитивов `brand.py`,
а дизайн-код гарантируют проверки Canvas (роняют сборку с внятной ошибкой). Композитор
(LLM) даёт только СЕМАНТИКУ: тип блока, роль типошкалы, цветовую роль, место на сетке
и ДОСЛОВНЫЙ текст. Величины (RGB, кегли, интервалы, координаты) — здесь, в коде.

Вход валидируется JSON-схемой (schema/spec.schema.json) ДО отрисовки — движок не должен
гадать по кривой спеке. Вертикаль — поток + gap с двухпроходной укладкой под `anchor`
(top / center): сначала мерим суммарную высоту блоков, потом вычисляем стартовый y.
Картинки на вылет (bleed / region right|full) размещаются ВНЕ потока.
"""
import json
from collections import Counter
from pathlib import Path

import jsonschema
from pptx import Presentation
from pptx.enum.text import PP_ALIGN

from .brand import (
    ACCENT_FACE, CHALK, CHALK_LINE, CHARCOAL, COLUMNS, CompositionError, GREEN_DARK,
    LINE_BASE, MARGIN, SALAT, SLIDE_H, SLIDE_W, TEXT_BODY_ON_DARK, TEXT_BODY_ON_LIGHT,
    TEXT_MUTED_ON_DARK, TEXT_MUTED_ON_LIGHT, TYPE, WHITE, Canvas, background, col,
    image_contain, measure, px, rect, slide_number, text_block, text_line_width,
    text_width, wrap_lines,
)
from pptx.dml.color import RGBColor

_SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema" / "spec.schema.json"

# Фон слайда -> заливка. Роль, а не RGB: движок решает конкретный цвет.
# CC-10: сплошного зелёного фона (accent) больше НЕТ — светлая база, dark редкий.
BG_FILL = {"dark": CHARCOAL, "light": WHITE, "chalk": CHALK}

# Номер шага — ритм, а не акцент: приглушённый, чтобы «пять цифр» не стали пятью акцентами.
_STEP_NUM_DARK = RGBColor(0x2A, 0x38, 0x44)

# Дефолтная цветовая роль по типу блока, если композитор не задал.
_DEFAULT_ROLE = {
    "eyebrow": "accent",
    "heading": "strong",
    "number": "strong",
    "text": "body",
    "list": "body",
    "card": "body",
    # KPI-цифры по умолчанию угольные; зелёная (color: accent) — акцент-масса слайда.
    "kpi_row": "strong",
}

# Межпараграфный и пошаговый ритм (px).
_PARA_GAP = 10
_STEP_ROW_GAP = 32
_CARD_PAD = 24
# shot (CC-06) — приложенный СКРИНШОТ как вставка-доказательство. Чужая картинка
# (Bitrix оранжево-синий) живёт в НЕЙТРАЛЬНОЙ рамке-пруфе: тонкий контур НЕ бренд-цвета
# (CHALK_LINE / muted на тёмном), скрин contain с паддингом внутри, подпись small muted
# внизу рамки. Дизайн-код держит ТЕКСТ слайда; на скрин он не натягивается.
# Эталон — .scratch/sell/sell-sheet.jpg слайд 04.
_SHOT_PAD = 16
_SHOT_DEFAULT_H = 320
_SHOT_CAPTION_GAP = 8
# Right-зона: рамка НЕ во всю рабочую высоту (стена 35% чернил валит воздух на любом
# живом слайде), а ~60% по центру — как в эталоне sell-04. Калибровано на primary CC-06.
_SHOT_RIGHT_DEFAULT_H = 360
# KPI-ряд (CC-10): колонка = ширина СВОЕЙ цифры одной строкой (min — под подпись),
# сумма ряда обязана влезть в блок — иначе роняем (меньше цифр в ряду / короче значение).
# Цифра НЕ переносится: неразрывные шпации внутри числа — не точки переноса (замер
# text_line_width, не wrap_lines). Подпись переносится свободно (small, 2-3 строки — норма).
_KPI_LABEL_GAP = 10
_KPI_COL_GUTTER = 48
_KPI_MIN_COL = 150
# Watermark-знак (CC-10): бледный фирменный знак в правом-нижнем углу слайда-раздела.
# Позиция/размер — детерминированно здесь; в контракте только флаг слайда `mark`.
_MARK_WIDTH = 430
# labeled-строки (fields) — закон близости: метка ЛИПНЕТ к своему тексту (пара «лейбл→текст»
# читается как один блок), а РАЗНЫЕ поля разведены крупным воздухом. Иначе три поля идут
# встык одинаковым ритмом и глаз не видит границ. Большой межблочный зазор ещё и распределяет
# контент по высоте, убирая нижнюю мёртвую зону на плотных слайдах-шагах (правка Сани).
_FIELD_LABEL_GAP = 6
# Базовый интервал между полями — МИНИМУМ (плотный слайд остаётся компактным);
# на свободных слайдах растяжка (2b в _render_slide) добирает воздух сама.
_FIELD_ROW_GAP = 28
# Кегль текста поля: body (20px = 30px в пересчёте на 1080p), НЕ small (16px = 24px —
# нижняя граница читаемости с экрана). Заодно даёт контраст пары: метка 14 / текст 20.
_FIELD_TEXT_ROLE = "body"
# Вертикальное распределение (правка Сани, «низ мёртвый»): остаток высоты рабочей зоны
# уходит в межполевые интервалы ПОСЛЕДНЕГО fields-блока — поля растягиваются вниз.
# Потолок добавки на один интервал, чтобы 2 поля на лёгком слайде не разлетались.
_FIELD_STRETCH_CAP = 72


def _is_dark(bg):
    return bg == "dark"


def resolve_color(role, bg):
    """Семантическая цветовая роль -> RGB под конкретный фон. Это делает ДВИЖОК, не LLM."""
    dark = _is_dark(bg)
    if role == "strong":
        return WHITE if dark else CHARCOAL
    if role == "body":
        return TEXT_BODY_ON_DARK if dark else TEXT_BODY_ON_LIGHT
    if role == "muted":
        return TEXT_MUTED_ON_DARK if dark else TEXT_MUTED_ON_LIGHT
    if role == "accent":
        # Салат виден на тёмном; на светлом акцентный eyebrow — тёмно-зелёный.
        return SALAT if dark else GREEN_DARK
    if role == "on-accent":
        return CHARCOAL
    raise ValueError(f"неизвестная цветовая роль: {role!r}")


def _block_color(block, bg):
    role = block.get("color") or _DEFAULT_ROLE.get(block["type"], "body")
    return resolve_color(role, bg)


def _block_xw(block):
    col_i = block.get("col", 0)
    span = block.get("span", COLUMNS - col_i)
    return col(col_i, span)


def _measure_paras(paras, role, w):
    """Высота блока из нескольких абзацев: сумма замеров + межпараграфный ритм."""
    if not paras:
        return 0.0
    return sum(measure(p, role, w) for p in paras) + _PARA_GAP * (len(paras) - 1)


def _as_paras(content):
    return content if isinstance(content, (list, tuple)) else [content]


# ---------------------------------------------------------------- измерение блока

def _steps_geometry():
    """Геометрия шага: узкая колонка номера слева, текст с отступом в 2 колонки."""
    text_x = col(2)[0]
    text_w = col(2, COLUMNS - 4)[1]  # от 2-й колонки, оставляя правое поле
    return text_x, text_w


def measure_block(block):
    """Высота блока в потоке (px). Картинки вне потока сюда не приходят."""
    t = block["type"]
    x, w = _block_xw(block)

    if t == "eyebrow":
        return measure(block["text"], "eyebrow", w)
    if t == "heading":
        return measure(block["text"], block["role"], w)
    if t == "number":
        return measure(block["text"], block["role"], w)
    if t == "text":
        return _measure_paras(_as_paras(block["content"]), block["role"], w)
    if t == "list":
        lines = [f"—  {it}" for it in block["items"]]
        return _measure_paras(lines, block["role"], w)
    if t == "card":
        role = block.get("role", "small")
        inner = _measure_paras(block["paras"], role, w - 2 * _CARD_PAD)
        return inner + 2 * _CARD_PAD
    if t == "rule":
        return 6.0
    if t == "steps":
        _, text_w = _steps_geometry()
        total = 0.0
        for item in block["items"]:
            th = measure(item["text"], "h3", text_w)
            nh = measure(item["num"], "h1", 150)
            total += max(th, nh, 56) + _STEP_ROW_GAP
        return total
    if t == "fields":
        total = 0.0
        for item in block["items"]:
            total += (measure(item["label"], "eyebrow", w) + _FIELD_LABEL_GAP
                      + measure(item["text"], _FIELD_TEXT_ROLE, w) + _FIELD_ROW_GAP)
        return total - _FIELD_ROW_GAP if block["items"] else 0.0
    if t == "image":
        # image в потоке (region flow / отсутствует, без bleed) — высота задаётся явно.
        return float(block.get("height", 240))
    if t == "shot":
        # Рамка-пруф в потоке: высота рамки задаётся явно (или дефолт). Подпись живёт
        # ВНУТРИ рамки (нижняя полоса) — отдельной высоты не добавляет.
        return float(block.get("height", _SHOT_DEFAULT_H))
    if t == "kpi_row":
        # Цифра (kpi, одна строка) + подпись (small, переносится). Высота — по самой
        # высокой подписи в СВОЕЙ колонке (ширины колонок — по цифрам, см. _kpi_columns).
        widths = _kpi_columns(block)
        kpi_h = TYPE["kpi"]["size"] * TYPE["kpi"]["lh"] * LINE_BASE
        label_h = max(measure(item["label"], "small", cw)
                      for item, cw in zip(block["items"], widths))
        return kpi_h + _KPI_LABEL_GAP + label_h
    raise ValueError(f"неизвестный тип блока: {t!r}")


def _kpi_columns(block):
    """Ширины колонок KPI-ряда: каждая — по СВОЕЙ цифре одной строкой, но не уже
    _KPI_MIN_COL (подписи нужно где жить)."""
    return [max(text_line_width(item["value"], "kpi"), _KPI_MIN_COL)
            for item in block["items"]]


# --------------------------------------------------------------- отрисовка блока

def _draw_text(c, paras, role, x, y, w, color, count_size=True):
    """Нарисовать текст и заинкать по РЕАЛЬНОЙ ширине (макс по строкам), не по колонке.

    Инк ширины бокса завышал бы плотность и ложно ронял воздух: короткий заголовок
    в широкой колонке занимает массу своих букв. Высота — по потоку (measure).
    `count_size=False` — текст инкается и красится, но НЕ участвует в проверке доминанты
    (для eyebrow-меток).
    """
    paras = _as_paras(paras)
    h = _measure_paras(paras, role, w)
    text_block(c.slide, paras if len(paras) > 1 else paras[0], role, x, y, w, h + 4, color=color)
    ink_w = min(w, max((text_width(p, role, w) for p in paras), default=0.0))
    c.ink(x, y, ink_w, h, kind='text')
    if count_size:
        c.sizes.append(TYPE[role]["size"])
    c.count_accent(color, TYPE[role]["size"])
    return h


def _draw_accent_heading(c, block, x, y, w, bg):
    """Заголовок с акцент-словом (CC-10): подстрока `accent` — Light Italic зелёным,
    остальное — обычное начертание роли. Слова автора не меняются (accent ⊂ text —
    иначе сборка падает: композитор сослался на несуществующую подстроку)."""
    from .brand import rich_text_block

    role = block["role"]
    text = block["text"]
    accent = block["accent"]
    idx = text.find(accent)
    if idx < 0:
        raise CompositionError(
            f"{c.name}: accent-слово {accent!r} не является подстрокой заголовка — "
            f"акцент указывает НА слова автора, не заменяет их."
        )
    base_color = resolve_color(block.get("color") or "strong", bg)
    accent_color = resolve_color("accent", bg)

    segments = []
    if idx > 0:
        segments.append((text[:idx], None, base_color))
    segments.append((accent, dict(ACCENT_FACE), accent_color))
    if idx + len(accent) < len(text):
        segments.append((text[idx + len(accent):], None, base_color))

    # Замер — шрифтом роли на весь текст: Light Italic уже, чем bold, оценка сверху —
    # безопасно для полей (перелёт словится раньше, чем случится).
    h = measure(text, role, w)
    rich_text_block(c.slide, segments, role, x, y, w, h + 4)
    ink_w = min(w, text_width(text, role, w))
    c.ink(x, y, ink_w, h, kind='text')
    c.sizes.append(TYPE[role]["size"])
    c.count_accent(accent_color, TYPE[role]["size"])


def _render_block(c, block, y, bg, photos_dir, missing, extra_field_gap=0.0):
    t = block["type"]
    x, w = _block_xw(block)
    color = _block_color(block, bg)

    if t in ("eyebrow", "heading", "number"):
        role = "eyebrow" if t == "eyebrow" else block["role"]
        if t == "heading" and block.get("accent"):
            _draw_accent_heading(c, block, x, y, w, bg)
            return
        # eyebrow — кикер-метка: инкает (воздух/поля) и может быть акцентом, но в СРАВНЕНИЕ
        # доминанты не входит (как исключён из verbatim). Иначе слайд «кикер + абзац» ложно
        # падает: 14px против 20px = 1.4x. Доминанту задают заголовки/цифры/текст, не метка.
        _draw_text(c, block["text"], role, x, y, w, color, count_size=(t != "eyebrow"))
        return

    if t == "text":
        _draw_text(c, block["content"], block["role"], x, y, w, color)
        return

    if t == "list":
        lines = [f"—  {it}" for it in block["items"]]
        _draw_text(c, lines, block["role"], x, y, w, color)
        return

    if t == "rule":
        # Салатовая акцент-полоса. Всегда SALAT (это ТОТ САМЫЙ акцент) — считается в бюджет.
        width = block.get("width", 96)
        c.accent(x, y, w=width, h=6)
        return

    if t == "card":
        role = block.get("role", "small")
        inner_w = w - 2 * _CARD_PAD
        inner_h = _measure_paras(block["paras"], role, inner_w)
        h = inner_h + 2 * _CARD_PAD
        if _is_dark(bg):
            c.card(x, y, w, h, fill=None, line=TEXT_MUTED_ON_DARK)
            txt_color = TEXT_BODY_ON_DARK
        else:
            c.card(x, y, w, h, fill=WHITE, line=CHALK_LINE)
            txt_color = TEXT_BODY_ON_LIGHT
        text_block(c.slide, block["paras"] if len(block["paras"]) > 1 else block["paras"][0],
                   role, x + _CARD_PAD, y + _CARD_PAD, inner_w, inner_h + 4, color=txt_color)
        c.sizes.append(TYPE[role]["size"])
        return

    if t == "steps":
        text_x, text_w = _steps_geometry()
        num_color = _STEP_NUM_DARK if _is_dark(bg) else CHALK_LINE
        txt_color = resolve_color("strong", bg)
        yy = y
        for item in block["items"]:
            nh = _draw_text(c, item["num"], "h1", MARGIN, yy, 150, num_color)
            th = _draw_text(c, item["text"], "h3", text_x, yy, text_w, txt_color)
            yy += max(th, nh, 56) + _STEP_ROW_GAP
        return

    if t == "fields":
        # Компактные labeled-строки: метка (eyebrow-роль, приглушённая, ВНЕ доминанты)
        # над текстом (_FIELD_TEXT_ROLE). Служебные поля подчинены доминанте слайда, не
        # равны ей. `extra_field_gap` — добавка вертикального распределения слайда
        # (остаток высоты растягивает интервалы МЕЖДУ полями, убирая мёртвый низ).
        label_color = resolve_color("muted", bg)
        text_color = resolve_color("body", bg)
        yy = y
        for item in block["items"]:
            lh = _draw_text(c, item["label"], "eyebrow", x, yy, w, label_color, count_size=False)
            yy += lh + _FIELD_LABEL_GAP
            th = _draw_text(c, item["text"], _FIELD_TEXT_ROLE, x, yy, w, text_color)
            yy += th + _FIELD_ROW_GAP + extra_field_gap
        return

    if t == "image":
        _place_flow_image(c, block, y, photos_dir, missing)
        return

    if t == "shot":
        # В потоке: рамка на месте блока (грид col/span; region:full = вся ширина контента).
        if block.get("region") == "full":
            x, w = MARGIN, SLIDE_W - 2 * MARGIN
        h = float(block.get("height", _SHOT_DEFAULT_H))
        _draw_shot(c, block, x, y, w, h, bg, photos_dir, missing)
        return

    if t == "kpi_row":
        # KPI-ряд (CC-10): колонки по цифрам (см. _kpi_columns). Ряд шире блока —
        # дефект вёрстки (₽/млн уехали бы) — роняем с внятной причиной, а не рисуем криво.
        items = block["items"]
        widths = _kpi_columns(block)
        total = sum(widths) + _KPI_COL_GUTTER * (len(items) - 1)
        if total > w + 1:
            raise CompositionError(
                f'{c.name}: KPI-ряд шире блока на {total - w:.0f} px '
                f'({len(items)} цифр): меньше цифр в ряду ИЛИ короче значения.'
            )
        value_color = color  # роль блока (деф. strong); зелёная цифра = акцент-масса
        label_color = resolve_color("muted", bg)
        kpi_h = TYPE["kpi"]["size"] * TYPE["kpi"]["lh"] * LINE_BASE
        xx = x
        for item, cw in zip(items, widths):
            _draw_text(c, item["value"], "kpi", xx, y, cw + 8, value_color)
            _draw_text(c, item["label"], "small", xx, y + kpi_h + _KPI_LABEL_GAP, cw,
                       label_color, count_size=False)
            xx += cw + _KPI_COL_GUTTER
        return

    raise ValueError(f"неизвестный тип блока: {t!r}")


def _draw_shot(c, block, x, y, w, h, bg, photos_dir, missing):
    """Нейтральная рамка-пруф: тонкий контур (НЕ бренд-цвет), скрин contain с паддингом,
    подпись small muted в нижней полосе рамки. Рамка целиком — image-зона для коллизий;
    подпись внутри рамки — нейтральна (часть юнита, не внешний текст)."""
    line_color = TEXT_MUTED_ON_DARK if _is_dark(bg) else CHALK_LINE
    rect(c.slide, x, y, w, h, fill=None, line=line_color, line_w=1)
    c.ink(x, y, w, h, kind='image')

    caption = block.get("caption")
    inner_w = w - 2 * _SHOT_PAD
    caption_h = measure(caption, "small", inner_w) if caption else 0.0
    img_h = h - 2 * _SHOT_PAD - (caption_h + _SHOT_CAPTION_GAP if caption else 0.0)

    path = _resolve_photo(block["source"], photos_dir, missing)
    if path is not None and img_h > 0:
        image_contain(c.slide, path, x + _SHOT_PAD, y + _SHOT_PAD, inner_w, img_h)

    if caption:
        cap_color = TEXT_MUTED_ON_DARK if _is_dark(bg) else TEXT_MUTED_ON_LIGHT
        text_block(c.slide, caption, "small", x + _SHOT_PAD,
                   y + _SHOT_PAD + img_h + _SHOT_CAPTION_GAP, inner_w, caption_h + 4,
                   color=cap_color)
        c.sizes.append(TYPE["small"]["size"])


def _resolve_photo(source, photos_dir, missing):
    path = Path(photos_dir) / Path(source).name
    if not path.is_file():
        if source not in missing:
            missing.append(source)
        return None
    return path


def _place_flow_image(c, block, y, photos_dir, missing):
    x, w = _block_xw(block)
    h = float(block.get("height", 240))
    path = _resolve_photo(block["source"], photos_dir, missing)
    if path is None:
        return
    if block.get("mode") == "contain":
        image_contain(c.slide, path, x, y, w, h)
    else:
        focus = tuple(block.get("focus", (0.5, 0.5)))
        c.picture(path, x, y, w, h, focus=focus)
    c.ink(x, y, w, h)


def _place_out_of_flow_image(c, block, photos_dir, missing):
    """Картинка на вылет: region right — правая зона до края; full — весь слайд."""
    path = _resolve_photo(block["source"], photos_dir, missing)
    region = block.get("region")
    focus = tuple(block.get("focus", (0.5, 0.5)))
    if region == "full":
        x, y, w, h = 0, 0, SLIDE_W, SLIDE_H
    else:  # right (или bleed без региона) — правая зона от col до правого края
        col_i = block.get("col", 7)
        x = col(col_i)[0]
        y, w, h = 0, SLIDE_W - x, SLIDE_H
    if path is None:
        return
    c.picture(path, x, y, w, h, focus=focus, bleed=True)


def _place_right_shot(c, block, bg, photos_dir, missing):
    """shot region:right — рамка-пруф в правой зоне ВНУТРИ полей (не на вылет: чужая
    картинка живёт в аккуратной зоне, не фоном). Слева остаётся текстовая колонка.
    `col` задаёт левый край зоны (деф. 6 = правая половина); `height` — фикс высоты
    (центрируется по вертикали), иначе рамка на всю рабочую высоту."""
    ci = block.get("col", 6)
    x = col(ci)[0]
    w = SLIDE_W - MARGIN - x
    h = float(block.get("height", _SHOT_RIGHT_DEFAULT_H))
    y = MARGIN + (SLIDE_H - 2 * MARGIN - h) / 2
    _draw_shot(c, block, x, y, w, h, bg, photos_dir, missing)


def _is_out_of_flow(block):
    if block["type"] == "image":
        return block.get("bleed") or block.get("region") in ("right", "full")
    # shot region:right — рамка-пруф в правой зоне (эталон sell-sheet слайд 04):
    # текст слайда живёт слева в дизайн-коде, скрин — в своей зоне справа, вне потока.
    return block["type"] == "shot" and block.get("region") == "right"


# --------------------------------------------------------------------- слайд

_MARK_PATH = Path(__file__).resolve().parent / "assets" / "mark_pale.png"
# Пропорции знака святы: 589x451 (брендбук). Ширину задаём — высота следует.
_MARK_AR = 451 / 589


def _place_mark(slide):
    slide.shapes.add_picture(
        str(_MARK_PATH),
        px(SLIDE_W - _MARK_WIDTH * 0.82),
        px(SLIDE_H - _MARK_WIDTH * _MARK_AR * 0.72),
        px(_MARK_WIDTH),
        px(_MARK_WIDTH * _MARK_AR),
    )


def _render_slide(prs, slide_spec, index, total, photos_dir, missing):
    bg = slide_spec["bg"]
    anchor = slide_spec["anchor"]
    blocks = slide_spec["blocks"]

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background(slide, prs, BG_FILL[bg])
    c = Canvas(slide, f"слайд {index:02d} ({bg})")

    # CC-10: деликатный знак-паттерн — фон-ТЕКСТУРА (бледный, в правом-нижнем углу,
    # частично на вылет). НЕ инкается: это не контент, воздух он не ест.
    if slide_spec.get("mark"):
        _place_mark(slide)

    flow = [b for b in blocks if not _is_out_of_flow(b)]
    oof = [b for b in blocks if _is_out_of_flow(b)]

    # 1) фоновый слой — картинки на вылет (под контентом) и shot-рамки правой зоны
    for b in oof:
        if b["type"] == "shot":
            _place_right_shot(c, b, bg, photos_dir, missing)
        else:
            _place_out_of_flow_image(c, b, photos_dir, missing)

    # 2) двухпроходная укладка потока: сначала меряем, потом ставим стартовый y
    heights = [measure_block(b) for b in flow]
    gaps = [b.get("gap", 0) for b in flow]
    stack_h = sum(heights) + sum(gaps[:-1]) if flow else 0.0
    work_top, work_bottom = MARGIN, SLIDE_H - MARGIN

    # 2b) вертикальное распределение (правка Сани, «верх плотный — низ мёртвый»):
    # свободный остаток рабочей зоны уходит в интервалы МЕЖДУ полями последнего
    # fields-блока — служебные поля растягиваются вниз, а не висят под заголовком
    # плотной колонной. Потолок _FIELD_STRETCH_CAP держит лёгкие слайды от разлёта.
    # Держать синхронно с deck_warnings._effective_fill.
    extra_field_gap = 0.0
    fields_i = next((i for i in range(len(flow) - 1, -1, -1) if flow[i]["type"] == "fields"), None)
    if fields_i is not None:
        n_stretch = len(flow[fields_i]["items"]) - 1
        leftover = (work_bottom - work_top) - stack_h
        if n_stretch > 0 and leftover > 0:
            extra_field_gap = min(_FIELD_STRETCH_CAP, leftover / n_stretch)
            heights[fields_i] += extra_field_gap * n_stretch
            stack_h += extra_field_gap * n_stretch

    if anchor == "center":
        # НЕ клампим к MARGIN: если стек выше рабочей зоны, стартовый y уходит ВЫШЕ
        # верхнего поля — и _check_bounds роняет сборку по верху (п.1). Молчаливого
        # среза сверху быть не должно: перегруженный центр — сигнал переразложить.
        y = work_top + (work_bottom - work_top - stack_h) / 2
    else:
        y = work_top

    for i, (b, h, gap) in enumerate(zip(flow, heights, gaps)):
        _render_block(c, b, y, bg, photos_dir, missing,
                      extra_field_gap=extra_field_gap if i == fields_i else 0.0)
        y += h + gap

    # 3) логотип на первом и последнем слайде (как в прототипе), затем номер слайда
    if index == 1 or index == total:
        variant = "white" if _is_dark(bg) else "color"
        c.logo(MARGIN, SLIDE_H - MARGIN - 30, height=30, variant=variant)
    slide_number(slide, index, total, dark=_is_dark(bg))

    # 4) движок проверяет себя — нарушение дизайн-кода роняет сборку с внятной ошибкой
    c.check()


# --------------------------------------------------------------------- вход

def _load_schema():
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def validate_spec(spec):
    """Валидировать спеку JSON-схемой ДО отрисовки. Кривой вход — понятная ошибка, не рендер."""
    validator = jsonschema.Draft202012Validator(_load_schema())
    errors = sorted(validator.iter_errors(spec), key=lambda e: list(e.path))
    if errors:
        lines = "\n".join(f"- {list(e.path)}: {e.message}" for e in errors[:15])
        raise ValueError(f"Спека не соответствует контракту:\n{lines}")


def validate_slide(slide_spec, index, total, photos_dir=None):
    """Отрендерить ОДИН слайд в throwaway-презентацию и прогнать проверки движка.

    Слайды независимы по вертикали (каждый — свой холст), поэтому проверить слайд можно
    в изоляции: `index`/`total` берём настоящими (влияют на логотип/номер и потому на поля).
    Схему валидирует вызывающий (build) один раз для всей колоды. Raises `CompositionError`
    при нарушении дизайн-кода. Возвращает список недостающих фото ЭТОГО слайда.
    """
    prs = Presentation()
    prs.slide_width, prs.slide_height = px(SLIDE_W), px(SLIDE_H)
    missing: list[str] = []
    _render_slide(prs, slide_spec, index, total, photos_dir or ".", missing)
    return missing


# Дек-уровневые МЯГКИЕ проверки методологии (CC-07): предупреждают, НЕ роняют сборку.
# Жёсткие правила дизайн-кода — в Canvas.check() (слайд). Здесь то, что видно только на
# уровне ВСЕЙ колоды: ритм фонов и единство шкалы крупных цифр. Решение Сани — мягко:
# сборку не валят, нарратив/ритм ведёт промпт; чек лишь сигналит в отчёт.
_MAX_BASE_BACKGROUNDS = 2


def deck_warnings(spec):
    """Список advisory-предупреждений по колоде (пусто = всё по методологии). Не роняет."""
    warnings = []
    slides = spec.get("slides", [])

    # 1) ≤2 базовых фона. «Базовый» = встречается на ≥2 слайдах; единичный — пунктуация.
    bg_counts = Counter(s.get("bg") for s in slides)
    base = sorted(bg for bg, n in bg_counts.items() if n >= 2)
    if len(base) > _MAX_BASE_BACKGROUNDS:
        warnings.append(
            f"Фонов-основ {len(base)} ({', '.join(base)}) — методология рекомендует ≤2 базовых "
            "фона + пунктуацию. Свести ритм к двум основным."
        )
    # 1b) CC-10: тёмный — редкий драматичный ход. Больше одного dark — прошлый язык.
    if bg_counts.get("dark", 0) > 1:
        warnings.append(
            f"Тёмных слайдов {bg_counts['dark']} — светлый язык позволяет максимум один "
            "(финал/CTA). Остальные перевести на light/chalk."
        )

    # 2) Единая шкала крупных цифр. numberRole уже ограничен схемой (hero|display), но
    #    мешать оба размера на колоде без явной иерархии — сигнал. Advisory.
    number_roles = set()
    number_count = 0
    for s in slides:
        for b in s.get("blocks", []):
            if b.get("type") == "number":
                number_count += 1
                number_roles.add(b.get("role"))
    if number_count >= 3 and len(number_roles) > 1:
        warnings.append(
            f"Крупные цифры смешивают размеры {sorted(number_roles)} — методология просит "
            "единую шкалу. Свести к одному размеру, если нет явной иерархии."
        )

    # 3) Вертикальный баланс (правка Сани): «верх плотный — низ мёртвый» проходит чеки
    #    воздуха (они меряют СКОЛЬКО пустоты, не ГДЕ). Ловим слайды, где плотный стек
    #    (≥3 блоков) занимает меньше ~55% рабочей высоты — с учётом fields-растяжки
    #    (держать синхронно с _render_slide 2b). «Одна мысль» (1-2 блока) — легитимна.
    work_h = SLIDE_H - 2 * MARGIN
    for idx, s in enumerate(slides, 1):
        flow = [b for b in s.get("blocks", []) if not _is_out_of_flow(b)]
        if len(flow) < 3:
            continue
        heights = [measure_block(b) for b in flow]
        gaps = [b.get("gap", 0) for b in flow]
        stack = sum(heights) + sum(gaps[:-1])
        fields_i = next((i for i in range(len(flow) - 1, -1, -1) if flow[i]["type"] == "fields"), None)
        if fields_i is not None:
            n_stretch = len(flow[fields_i]["items"]) - 1
            leftover = work_h - stack
            if n_stretch > 0 and leftover > 0:
                stack += min(_FIELD_STRETCH_CAP, leftover / n_stretch) * n_stretch
        if stack < 0.55 * work_h:
            warnings.append(
                f"Слайд {idx}: контент занимает {stack / work_h:.0%} рабочей высоты — низ "
                "пустует. Распределить блоки по высоте или отдать мысль крупнее."
            )
    return warnings


def render(spec, out_path, photos_dir=None):
    """Спека блоков -> .pptx. Возвращает {slides, missing_photos, warnings}.

    Любое нарушение дизайн-кода на слайде роняет сборку `CompositionError` с указанием
    правила и величины нарушения — это сигнал композитору переразложить контент.
    `warnings` — мягкие дек-уровневые сигналы методологии (CC-07), сборку НЕ валят.
    """
    validate_spec(spec)
    photos_dir = photos_dir or "."
    missing: list[str] = []

    prs = Presentation()
    prs.slide_width, prs.slide_height = px(SLIDE_W), px(SLIDE_H)

    slides = spec["slides"]
    total = len(slides)
    for i, slide_spec in enumerate(slides, 1):
        _render_slide(prs, slide_spec, i, total, photos_dir, missing)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return {"slides": total, "missing_photos": missing, "warnings": deck_warnings(spec)}
