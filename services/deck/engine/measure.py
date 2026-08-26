"""
ДИНАЛ · замерное ядро: во что превращается спека и помещается ли она в дизайн-код.

Колоду теперь собирает браузер (`pipeline/webbuild` -> `engine/html` -> `engine/webrender`),
и сборка .pptx отсюда удалена вместе со старым путём (CC-27 Ф1). Осталось то, ради чего
модуль пережил переезд: МОДЕЛЬ ГЕОМЕТРИИ на CPU. Ею пользуются шаги подготовки спеки,
которые обязаны быть быстрыми и работать до всякого браузера:

  - `slide_sizes`   — какие кегли получаются на слайде; по ним форма выбирает ступени;
  - `validate_slide`— лёг ли слайд в дизайн-код; по этому подбираются архетипы;
  - `validate_spec` — схема спеки;
  - `resolve_color` — цвет роли на фоне; его же читают CSS-токены нового пути;
  - `deck_warnings` — мягкие дек-уровневые сигналы методологии.

Замер выполняется отрисовкой слайда в ОДНОРАЗОВУЮ презентацию: примитивы `brand.py`
одновременно рисуют и учитывают нарисованное в `Canvas`, а он умеет себя проверить.
Файл никуда не сохраняется — наружу уходят только размеры и претензии.

Величины (RGB, кегли, интервалы, координаты) — здесь и в `brand.py`/`layout.py`, а не в
спеке: композитор (LLM) даёт только СЕМАНТИКУ — тип блока, цветовую роль, место на сетке
и ДОСЛОВНЫЙ текст. Ступени кегля назначает форма движка.
"""
import json
from collections import Counter
from pathlib import Path

import jsonschema
from pptx import Presentation
from pptx.enum.text import PP_ALIGN

from .brand import (
    ACCENT_FACE, CHALK, CHALK_LINE, CHARCOAL, COLUMNS, CompositionError, GREEN_DARK,
    LINE_BASE, MEASURE_LOGO_H, MARGIN, PATTERN, PATTERN_ON_DARK, SALAT, SLIDE_H, SLIDE_W,
    TEXT_BODY_ON_DARK, TEXT_BODY_ON_LIGHT, TEXT_MUTED_ON_DARK, TEXT_MUTED_ON_LIGHT,
    TYPE, WHITE, Canvas, accent_segments, background, col, contrast_weight, glyph_text,
    image_contain, measure, measure_rich, px, rect, shadow, slide_number, text_block,
    text_line_width, text_width, wrap_lines,
)
from pptx.dml.color import RGBColor

# ЕДИНЫЙ ИСТОЧНИК ГЕОМЕТРИИ (CC-12 Ф1): координаты, замер и ритм живут в layout.py.
# Рисование, проверки, дек-предупреждения и пре-чек ремонта обязаны читать ОДНО и то же —
# иначе получаются две расходящиеся модели мира: рисуем по одной, проверяем по другой.
from . import layout as _layout
from .brand import rect as _draw_rect
from .layout import (
    CARD_PAD as _CARD_PAD,
    CTA_PAD_X as _CTA_PAD_X,
    CTA_PAD_Y as _CTA_PAD_Y,
    CTA_ROLE as _CTA_ROLE,
    HAIRLINE_H as _HAIRLINE_H,
    FIELD_LABEL_GAP as _FIELD_LABEL_GAP,
    FIELD_ROW_GAP as _FIELD_ROW_GAP,
    FIELD_STRETCH_CAP as _FIELD_STRETCH_CAP,
    FIELD_TEXT_ROLE as _FIELD_TEXT_ROLE,
    KPI_LABEL_GAP as _KPI_LABEL_GAP,
    KPI_MIN_COL as _KPI_MIN_COL,
    PARA_GAP as _PARA_GAP,
    SHOT_CAPTION_GAP as _SHOT_CAPTION_GAP,
    SHOT_DEFAULT_H as _SHOT_DEFAULT_H,
    SHOT_PAD as _SHOT_PAD,
    STEP_ROW_GAP as _STEP_ROW_GAP,
    as_paras as _as_paras,
    cta_width as _cta_width,
    decor_items,
    kpi_columns as _kpi_columns,
    kpi_gutter as _kpi_gutter,
    kpi_role as _kpi_role,
    layout_issues,
    shot_caption_h as _shot_caption_h,
    measure_block,
    measure_paras as _measure_paras,
    resolve_layout,
    resolve_zones,
    set_photos_dir,
    steps_geometry,
)

_SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema" / "spec.schema.json"

# `_render_block` принимает прямоугольник в параметре с именем `rect` и тем самым затеняет
# одноимённый примитив. Алиас — чтобы рисование фигур внутри него оставалось возможным.
_rect = rect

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
    # Инк — по РЕАЛЬНОЙ ширине строки (честный воздух), containment — по ОБЪЯВЛЕННОЙ
    # ширине бокса (CC-12 Ф0): короткая строка в боксе, вылезающем за поле, — дефект
    # раскладки, который при инке по строке был не виден.
    c.ink(x, y, ink_w, h, kind='text', declared=(x, y, w, h))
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
    parts = accent_segments(text, accent)
    if parts is None:
        raise CompositionError(
            f"{c.name}: accent-слово {accent!r} не является подстрокой заголовка — "
            f"акцент указывает НА слова автора, не заменяет их."
        )
    base_color = resolve_color(block.get("color") or "strong", bg)
    accent_color = resolve_color("accent", bg)
    segments = [(t, ov, accent_color if ov else base_color) for t, ov in parts]

    # Замер учитывает РЕАЛЬНЫЕ начертания сегментов (Ф3): Light Italic заметно уже
    # ExtraBold, и прежняя «оценка сверху» одним шрифтом роли насчитывала лишнюю строку.
    # Деление на сегменты берётся из brand.accent_segments — того же, что рисует текст.
    h = measure_rich(parts, role, w)
    rich_text_block(c.slide, segments, role, x, y, w, h + 4)
    ink_w = min(w, text_width(text, role, w))
    c.ink(x, y, ink_w, h, kind='text')
    c.sizes.append(TYPE[role]["size"])
    c.count_accent(accent_color, TYPE[role]["size"])


def _render_block(c, block, rect, bg, photos_dir, missing, extra_field_gap=0.0):
    """Нарисовать блок в ЗАДАННОМ прямоугольнике. Координаты приходят из
    layout.resolve_layout — рендер их не пересчитывает (CC-12 Ф1: один источник)."""
    t = block["type"]
    x, y, w = rect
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
        text_x, text_w, num_w = steps_geometry(x, w)
        num_color = _STEP_NUM_DARK if _is_dark(bg) else CHALK_LINE
        txt_color = resolve_color("strong", bg)
        yy = y
        for item in block["items"]:
            nh = _draw_text(c, item["num"], "h1", x, yy, num_w, num_color)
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

    if t == "bars":
        # Полосы: подпись — дорожка — величина. Замеру важны массы и кегли, поэтому
        # рисуем те же три колонки, что и вёрстка, теми же ширинами из движка.
        label_w, track_w, value_w = _layout.bars_geometry(w)
        label_color = resolve_color("muted", bg)
        value_color = resolve_color("strong", bg)
        accent = _layout.bars_accent_index(block)
        yy = y
        for i, (item, share) in enumerate(_layout.bars_shares(block)):
            row_h = max(_layout.BARS_ROW_H,
                        _draw_text(c, item["label"], _layout.BARS_LABEL_ROLE, x, yy,
                                   label_w, label_color, count_size=False))
            track_x = x + label_w + _layout.BARS_GAP
            _draw_rect(c.slide, track_x, yy, track_w, _layout.BARS_ROW_H, fill=CHALK)
            c.ink(track_x, yy, track_w, _layout.BARS_ROW_H, layer="surface",
                  weight=contrast_weight(CHALK, BG_FILL[bg]))
            fill = SALAT if i == accent else TEXT_MUTED_ON_LIGHT
            if share > 0:
                _draw_rect(c.slide, track_x, yy, track_w * share, _layout.BARS_ROW_H, fill=fill)
                c.ink(track_x, yy, track_w * share, _layout.BARS_ROW_H,
                      weight=contrast_weight(fill, BG_FILL[bg]))
            _draw_text(c, item["value"], _layout.BARS_VALUE_ROLE,
                       x + w - value_w, yy, value_w, value_color)
            yy += row_h + _layout.BARS_ROW_GAP
        return

    if t == "table":
        widths = _layout.table_columns(block, w)
        head_color = resolve_color("muted", bg)
        body_color = resolve_color("body", bg)
        strong_color = resolve_color("strong", bg)
        yy = y
        if block.get("head"):
            xx = x
            for title, cw in zip(block["head"], widths):
                _draw_text(c, title, _layout.TABLE_HEAD_ROLE, xx, yy, cw, head_color,
                           count_size=False)
                xx += cw + _layout.TABLE_COL_GAP
            yy += _layout.TABLE_ROW_PAD + _layout.TABLE_RULE_H
        for row in block.get("rows", []):
            role = _layout.table_row_role(row)
            color = strong_color if row.get("total") else body_color
            xx, row_h = x, 0.0
            for cell, cw in zip(row.get("cells", []), widths):
                row_h = max(row_h, _draw_text(c, cell, role, xx, yy, cw, color))
                xx += cw + _layout.TABLE_COL_GAP
            yy += row_h + 2 * _layout.TABLE_ROW_PAD + _layout.TABLE_RULE_H
        return

    if t == "progress":
        yy = y
        if block.get("label"):
            yy += _draw_text(c, block["label"], _layout.PROGRESS_LABEL_ROLE, x, yy, w,
                             resolve_color("muted", bg), count_size=False) + _layout.PROGRESS_GAP
        numbers = f'{block.get("value", "")} из {block.get("cap", "")}'
        yy += _draw_text(c, numbers, _layout.PROGRESS_VALUE_ROLE, x, yy, w,
                         resolve_color("accent", bg)) + _layout.PROGRESS_GAP
        _draw_rect(c.slide, x, yy, w, _layout.PROGRESS_BAR_H, fill=CHALK)
        c.ink(x, yy, w, _layout.PROGRESS_BAR_H, layer="surface",
              weight=contrast_weight(CHALK, BG_FILL[bg]))
        share = _layout.progress_share(block)
        if share > 0:
            _draw_rect(c.slide, x, yy, w * share, _layout.PROGRESS_BAR_H, fill=SALAT)
            c.ink(x, yy, w * share, _layout.PROGRESS_BAR_H,
                  weight=contrast_weight(SALAT, BG_FILL[bg]))
        yy += _layout.PROGRESS_BAR_H
        if block.get("note"):
            _draw_text(c, block["note"], _layout.PROGRESS_NOTE_ROLE, x,
                       yy + _layout.PROGRESS_GAP, w, resolve_color("muted", bg),
                       count_size=False)
        return

    if t == "image":
        _place_flow_image(c, block, (x, y, w), photos_dir, missing)
        return

    if t == "shot":
        # В потоке: рамка на месте блока (грид col/span; region:full = вся ширина контента).
        if block.get("region") == "full":
            x, w = MARGIN, SLIDE_W - 2 * MARGIN
        h = float(block.get("height", _SHOT_DEFAULT_H))
        _draw_shot(c, block, x, y, w, h, bg, photos_dir, missing)
        return

    if t == "callout":                      # CC-18: скриншот с выноской на число
        from .callout import draw_callout
        draw_callout(c, block, x, y, w, measure_block(block, w), bg, photos_dir,
                     missing, _is_dark(bg))
        return

    if t == "hairline":
        # Волосяная отбивка: делит смысл, не кричит. Всегда линия фона, никогда не акцент.
        line = TEXT_MUTED_ON_DARK if _is_dark(bg) else CHALK_LINE
        _rect(c.slide, x, y, w, _HAIRLINE_H, fill=line)
        c.ink(x, y, w, _HAIRLINE_H, kind='decor')
        return

    if t == "cta":
        # Плашка-кнопка: салат + угольный текст. Единственный элемент, который выглядит
        # нажимаемым, — поэтому он всегда акцент-масса и считается в бюджет акцентов.
        cw = _cta_width(block, w)
        text_w = cw - 2 * _CTA_PAD_X
        text_h = measure(block["text"], _CTA_ROLE, text_w)
        h = text_h + 2 * _CTA_PAD_Y
        _rect(c.slide, x, y, cw, h, fill=SALAT)
        text_block(c.slide, block["text"], _CTA_ROLE, x + _CTA_PAD_X, y + _CTA_PAD_Y,
                   text_w, text_h + 4, color=CHARCOAL)
        c.ink(x, y, cw, h, kind='decor')
        c.sizes.append(TYPE[_CTA_ROLE]["size"])
        c.count_accent(SALAT)
        return

    if t == "kpi_row":
        # KPI-ряд (CC-10): колонки по цифрам (см. _kpi_columns). Ряд шире блока —
        # дефект вёрстки (₽/млн уехали бы) — роняем с внятной причиной, а не рисуем криво.
        items = block["items"]
        # Ступень кегля выбирает ЗАМЕР (Ф5): ряд из трёх длинных сумм не помещался при 88
        # и ронял слайд — теперь движок спускается на ступень сам, не трогая слова автора.
        kpi_r = _kpi_role(block, w)
        widths = _kpi_columns(block, w, role=kpi_r)
        gutter = _kpi_gutter(block, w)
        total = sum(widths) + gutter * (len(items) - 1)
        if total > w + 1:
            raise CompositionError(
                f'{c.name}: KPI-ряд шире блока на {total - w:.0f} px '
                f'({len(items)} цифр): меньше цифр в ряду ИЛИ короче значения.'
            )
        value_color = color  # роль блока (деф. strong); зелёная цифра = акцент-масса
        label_color = resolve_color("muted", bg)
        kpi_h = TYPE[kpi_r]["size"] * TYPE[kpi_r]["lh"] * LINE_BASE
        xx = x
        for item, cw in zip(items, widths):
            # CC-13 Ф2: главное число ряда выделяется цветом ПОЭЛЕМЕНТНО. Одна краска на
            # весь ряд делала правило «одно число главное» невыразимым в контракте.
            own = resolve_color(item["color"], bg) if item.get("color") else value_color
            _draw_text(c, item["value"], kpi_r, xx, y, cw + 8, own)
            _draw_text(c, item["label"], "small", xx, y + kpi_h + _KPI_LABEL_GAP, cw,
                       label_color, count_size=False)
            xx += cw + gutter
        return

    raise ValueError(f"неизвестный тип блока: {t!r}")


def _draw_shot(c, block, x, y, w, h, bg, photos_dir, missing):
    """Рамка-пруф под чужой скриншот: белое поле, тонкий нейтральный контур (НЕ бренд-цвет),
    мягкая тень, скрин contain внутри. Подпись — СНАРУЖИ, под рамкой (Ф3).

    `h` — высота всего юнита. Подпись раньше жила в нижней полосе рамки и читалась как
    часть самого интерфейса на скриншоте: пояснение выглядело строкой чужого продукта.
    Снаружи она однозначно наша. Рамка и подпись — один `group`: их взаимное перекрытие
    не может быть коллизией по определению.
    """
    line_color = TEXT_MUTED_ON_DARK if _is_dark(bg) else CHALK_LINE
    caption = block.get("caption")
    caption_h = _shot_caption_h(block, w)
    frame_h = h - caption_h
    group = f"shot-{id(block)}"

    frame = rect(c.slide, x, y, w, frame_h,
                 fill=None if _is_dark(bg) else WHITE, line=line_color, line_w=1)
    if not _is_dark(bg):
        shadow(frame)
    c.ink(x, y, w, frame_h, kind='image', group=group)

    inner_w = w - 2 * _SHOT_PAD
    img_h = frame_h - 2 * _SHOT_PAD
    path = _resolve_photo(block["source"], photos_dir, missing)
    if path is not None and img_h > 0:
        image_contain(c.slide, path, x + _SHOT_PAD, y + _SHOT_PAD, inner_w, img_h)

    if caption:
        cap_color = TEXT_MUTED_ON_DARK if _is_dark(bg) else TEXT_MUTED_ON_LIGHT
        cap_y = y + frame_h + _SHOT_CAPTION_GAP
        text_block(c.slide, caption, "small", x, cap_y, w,
                   caption_h - _SHOT_CAPTION_GAP + 4, color=cap_color,
                   align=PP_ALIGN.CENTER)
        c.ink(x, cap_y, w, caption_h - _SHOT_CAPTION_GAP, kind='text', group=group)
        c.sizes.append(TYPE["small"]["size"])


def _resolve_photo(source, photos_dir, missing):
    path = Path(photos_dir) / Path(source).name
    if not path.is_file():
        if source not in missing:
            missing.append(source)
        return None
    return path


def _place_flow_image(c, block, rect, photos_dir, missing):
    x, y, w = rect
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


def _place_out_of_flow_image(c, block, rect, photos_dir, missing):
    """Картинка на вылет. Прямоугольник приходит из layout.out_of_flow_rect."""
    path = _resolve_photo(block["source"], photos_dir, missing)
    if path is None:
        return
    x, y, w, h = rect
    focus = tuple(block.get("focus", (0.5, 0.5)))
    c.picture(path, x, y, w, h, focus=focus, bleed=True)


def _place_right_shot(c, block, rect, bg, photos_dir, missing):
    """shot region:right — рамка-пруф в правой зоне ВНУТРИ полей (не на вылет: чужая
    картинка живёт в аккуратной зоне, не фоном). Слева остаётся текстовая колонка.
    Геометрию зоны считает layout.out_of_flow_rect."""
    x, y, w, h = rect
    _draw_shot(c, block, x, y, w, h, bg, photos_dir, missing)


# --------------------------------------------------------------------- слайд

# Знак-паттерн двух режимов рисуется РАЗНЫМИ ассетами, и это не украшательство:
# `bleed` — крупный фон-текстура, он обязан быть бледным, иначе спорит с заголовком;
# `corner` — маленький акцент в углу, бледным он выглядит грязным контуром, а не знаком.
_MARK_PATHS = {
    "bleed": Path(__file__).resolve().parent / "assets" / "mark_pale.png",
    "corner": Path(__file__).resolve().parent / "assets" / "mark_color.png",
}

# Заливка плиты по роли (композитор называет роль, RGB выбирает движок).
_PLATE_FILL = {"chalk": CHALK, "dark": CHARCOAL}


def _render_decor(c, slide_spec, bg):
    """Декор слайда: плита, цифра-подложка, знак. Геометрия — из decor_items (тот же
    источник, что у блоков), масса — по КОНТРАСТУ к фону.

    Раньше фоновая плашка не инкалась вовсе («это не контент»). Для меловой плиты на белом
    это почти правда, для угольной — нет: она забирает половину слайда, и без веса воздух
    считался бы по пустому холсту.
    """
    bg_color = BG_FILL[bg]
    # Декор инкается КАК BLEED сознательно: поля слайда — закон для контента, а плита в
    # обрез, подложка за краем и знак навылет пересекают их по замыслу. `bleed` снимает
    # проверку границ, но НЕ освобождает от массы — вес по контрасту всё равно уходит
    # в воздух, поэтому «залить слайд бесплатно» по-прежнему нельзя.
    for item in decor_items(slide_spec):
        if item.kind == "plate":
            fill = _PLATE_FILL[item.payload]
            rect(c.slide, item.x, item.y, item.w, item.h, fill=fill)
            c.ink(item.x, item.y, item.w, item.h, bleed=True, layer='surface',
                  weight=contrast_weight(fill, bg_color))
        elif item.kind == "glyph":
            color = PATTERN_ON_DARK if _is_dark(bg) else PATTERN
            glyph_text(c.slide, item.payload, item.size or item.h, item.x, item.y,
                       item.w, item.h, color)
            c.ink(item.x, item.y, item.w, item.h, bleed=True, layer='backdrop',
                  weight=contrast_weight(color, bg_color))
        elif item.kind == "mark":
            c.slide.shapes.add_picture(str(_MARK_PATHS[item.payload]), px(item.x), px(item.y),
                                       px(item.w), px(item.h))
            # Бледный знак весит как паттерн, цветной — как настоящая графика.
            tone = SALAT if item.payload == "corner" else PATTERN
            c.ink(item.x, item.y, item.w, item.h, bleed=True, layer='chrome',
                  weight=contrast_weight(tone, bg_color))


def _render_slide(prs, slide_spec, index, total, photos_dir, missing, check=True):
    # CC-13 Ф2: форму задаёт движок, поэтому полей может не быть — это норма, а не порча
    # спеки. Дефолты те же, что и раньше подставлял композитор по умолчанию.
    bg = slide_spec.get("bg") or "light"
    anchor = slide_spec.get("anchor") or "top"
    blocks = slide_spec["blocks"]

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background(slide, prs, BG_FILL[bg])
    c = Canvas(slide, f"слайд {index:02d} ({bg})")

    # Декор (плита / цифра-подложка / знак) — под контентом, но НЕ бесплатно: масса
    # каждого элемента считается по контрасту к фону (CC-12 Ф3).
    _render_decor(c, slide_spec, bg)

    # Вся геометрия — из ОДНОГО источника (CC-12 Ф1). Рендер ничего не пересчитывает:
    # что нарисовано, то и проверено, расходиться нечему.
    items = resolve_layout(slide_spec)

    # 1) фоновый слой — картинки на вылет (под контентом) и shot-рамки правой зоны
    for item in items:
        if item.kind != "oof":
            continue
        rect4 = (item.x, item.y, item.w, item.h)
        if item.block["type"] == "shot":
            _place_right_shot(c, item.block, rect4, bg, photos_dir, missing)
        else:
            _place_out_of_flow_image(c, item.block, rect4, photos_dir, missing)

    # 2) поток: блоки уже уложены (двухпроходка + растяжка fields живут в layout)
    for item in items:
        if item.kind == "flow":
            _render_block(c, item.block, (item.x, item.y, item.w), bg, photos_dir, missing,
                          extra_field_gap=item.extra)

    # 3) логотип на первом и последнем слайде (как в прототипе), затем номер слайда
    if index == 1 or index == total:
        variant = "white" if _is_dark(bg) else "color"
        c.logo(MARGIN, SLIDE_H - MARGIN - MEASURE_LOGO_H, height=MEASURE_LOGO_H,
               variant=variant)
    slide_number(slide, index, total, dark=_is_dark(bg))

    # 4) движок проверяет себя — нарушение дизайн-кода роняет сборку с внятной ошибкой
    if check:
        c.check()
    return c


# --------------------------------------------------------------------- вход

def _load_schema():
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def role_enums():
    """Допустимые роли по типам блоков — ИЗ СХЕМЫ, а не списком в коде.

    Кто порождает варианты (перебор кандидатов), обязан знать границы контракта: у списка
    шкала уже, чем у абзаца, и вариант `list` со ступенью `small` геометрически ложится,
    но роняет сборку колоды на валидации схемы.
    """
    defs = _load_schema().get("$defs", {})
    return {name: tuple(defs[name]["enum"]) for name in defs
            if name.endswith("Role") and "enum" in defs[name]}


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
    # Геометрия рамки-пруфа зависит от ПРОПОРЦИЙ скриншота, а путь к нему знает только
    # вызывающий: сообщаем его единому источнику геометрии до расчёта раскладки.
    set_photos_dir(photos_dir or ".")
    _render_slide(prs, slide_spec, index, total, photos_dir or ".", missing)
    return missing


def slide_canvas(slide_spec, index, total, photos_dir=None):
    """Отрисовать слайд «вхолостую» и вернуть холст с накопленными измерениями.

    Нужно тем, кто принимает решения про иерархию и раскладку (ремонт, перебор
    кандидатов): кегли, инк-боксы и число акцентов — ровно те, по которым потом судят
    проверки. Считать это заново на стороне вызывающего значит завести вторую модель
    мира; она обязательно разойдётся с первой.

    Проверки не запускаются: слайд заведомо может быть кривым — его как раз оценивают.
    """
    prs = Presentation()
    prs.slide_width, prs.slide_height = px(SLIDE_W), px(SLIDE_H)
    set_photos_dir(photos_dir or ".")
    return _render_slide(prs, slide_spec, index, total, photos_dir or ".", [], check=False)


def slide_sizes(slide_spec, index, total, photos_dir=None):
    """Кегли, ФАКТИЧЕСКИ попавшие на слайд, — тем же путём, каким считает проверка.

    Нужно тем, кто принимает решения про иерархию (ремонт): «есть ли на слайде кто-то,
    кроме заголовка, кто удержит доминанту». Список типов блоков для этого не годится —
    крупные номера рисует `steps`, крупную цифру `number`, и знание о том, какой кегль
    во что превращается, живёт здесь. Спрашивать движок честнее, чем повторять его.
    """
    return list(slide_canvas(slide_spec, index, total, photos_dir).sizes)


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
    #    (≥3 блоков) занимает меньше ~55% рабочей высоты. «Одна мысль» (1-2 блока) —
    #    легитимна. CC-12 Ф1: заполненность считается по resolve_layout — ТОМУ ЖЕ
    #    источнику, по которому слайд рисуется. Раньше формула стека и растяжки жила
    #    здесь ВТОРОЙ копией и молча разошлась бы с рендером при первой же правке.
    work_h = SLIDE_H - 2 * MARGIN
    for idx, s in enumerate(slides, 1):
        flow_items = [it for it in resolve_layout(s) if it.kind == "flow"]
        if len(flow_items) < 3:
            continue
        top = min(it.y for it in flow_items)
        bottom = max(it.y + it.h for it in flow_items)
        stack = bottom - top
        if stack < 0.55 * work_h:
            warnings.append(
                f"Слайд {idx}: контент занимает {stack / work_h:.0%} рабочей высоты — низ "
                "пустует. Распределить блоки по высоте или отдать мысль крупнее."
            )

    # 3b) РЕДАКТОРСКАЯ НОРМА (CC-13 Ф2): в ряду из нескольких чисел одно обязано быть
    #     главным. Мягко: это не дизайн-код, а суждение о смысле — движок не знает, какая
    #     цифра важнее для нарратива, и вправе лишь напомнить. Критик такие вещи не ловит:
    #     на живом прогоне он называл на этих слайдах `balance` и `empty`, но не иерархию.
    for idx, s in enumerate(slides, 1):
        for b in s.get("blocks", []):
            if b.get("type") != "kpi_row":
                continue
            items = b.get("items", [])
            if len(items) >= 2 and not any(it.get("color") == "accent" for it in items):
                warnings.append(
                    f"Слайд {idx}: в ряду {len(items)} чисел и ни одно не выделено — глаз "
                    f"читает такой ряд как таблицу. Пометьте главное `color: accent` или "
                    f"уберите лишнее: две цифры бьют сильнее трёх."
                )

    # 4) Геометрия архетипов (CC-12 Ф2) — пока ADVISORY: зоны, containment по слотам,
    #    наезд на служебный слой. Жёсткими станут после Фазы 3, когда геометрия будет
    #    доказана против ручного ряда B; включать сейчас — утонуть в ложных
    #    срабатываниях на голых слотах и не измерить ни одного порога.
    for idx, s in enumerate(slides, 1):
        for issue in layout_issues(s, index=idx, total=len(slides)):
            warnings.append(f"Слайд {idx}: {issue}")
    return warnings
