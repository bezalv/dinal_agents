#!/usr/bin/env python3
"""
Динал — прототип генератора презентаций.

Идея (наш конвейер):
    JSON-спека слайдов  ->  [этот генератор]  ->  заполненный .pptx

Генератор НЕ рисует слайды с нуля. Он берёт фирменную колоду-шаблон
(10 готовых слайдов-примеров от Claude Design), для каждого слайда из
спеки КЛОНИРУЕТ нужный макет и подставляет текст в именованные боксы,
сохраняя всю фирменную вёрстку (фон, шрифт, цвета, логотип).

Запуск:
    python dinal_generator.py <template.pptx> <spec.json> <out.pptx>
"""
import sys, os, json, copy, re
from io import BytesIO
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Pt
from pptx.dml.color import RGBColor
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN, MSO_AUTO_SIZE

# --- Привязка имён макетов к индексам слайдов в колоде-шаблоне ----------
# (какой слайд-пример служит шаблоном для какого типа макета)
TEMPLATES = {
    "title":   0,   # слайд 1 — титульный
    "section": 1,   # слайд 2 — разделитель раздела
    "bullets": 2,   # слайд 3 — текст + буллеты
    "icons":   3,   # слайд 4 — карточки-преимущества (до 3)
    "columns": 4,   # слайд 5 — две колонки сравнения (ровно 2)
    "quote":   5,   # слайд 6 — цитата
    "image":   8,   # слайд 9 — изображение + подпись
    "final":   9,   # слайд 10 — финал / контакты
    "table":   6,   # слайд 7 — НАРИСОВАННАЯ таблица -> заменяем нативной add_table
    "chart":   7,   # слайд 8 — НАРИСОВАННЫЙ график -> заменяем нативным add_chart
}

# --- Какое поле спеки в какой названный бокс кладётся (по типу макета) --
# Значение — путь в объекте слайда: "key", "key.sub", "list[0].field",
# "list[1].sub[2]" (см. resolve). Старое сокращение "bN" для bullets сохранено.
FILL = {
    "title":   {"Text 1": "kicker", "Text 2": "title",
                "Text 3": "subtitle", "Text 4": "footer"},
    "section": {"Text 1": "number", "Text 2": "label", "Text 3": "title"},
    "bullets": {"Text 1": "kicker", "Text 2": "title", "Text 4": "lead",
                "Text 6": "b0", "Text 8": "b1", "Text 10": "b2"},
    "icons":   {"Text 1": "kicker", "Text 2": "title",
                "Text 7":  "items[0].title", "Text 8":  "items[0].desc",
                "Text 13": "items[1].title", "Text 14": "items[1].desc",
                "Text 19": "items[2].title", "Text 20": "items[2].desc"},
    "columns": {"Text 1": "kicker", "Text 2": "title",
                "Text 5":  "columns[0].header", "Text 6":  "columns[0].lead",
                "Text 7":  "columns[0].bullets[0]", "Text 8":  "columns[0].bullets[1]",
                "Text 9":  "columns[0].bullets[2]",
                "Text 12": "columns[1].header", "Text 13": "columns[1].lead",
                "Text 14": "columns[1].bullets[0]", "Text 15": "columns[1].bullets[1]",
                "Text 16": "columns[1].bullets[2]"},
    "quote":   {"Text 1": "quote", "Text 3": "author"},
    "image":   {"Text 1": "kicker", "Text 2": "title", "Text 7": "caption"},
    "final":   {"Text 1": "eyebrow", "Text 2": "title",
                "Text 4": "contacts.phone", "Text 6": "contacts.site",
                "Text 8": "contacts.email"},
    # table/chart: текст кикера/заголовка/подписи заполняем как обычно;
    # сам объект (таблица/график) строится нативно (см. build_table/build_chart).
    "table":   {"Text 1": "kicker", "Text 2": "title"},
    "chart":   {"Text 1": "kicker", "Text 2": "title", "Text 19": "caption"},
}

# --- Повторяющиеся слоты: если в спеке элементов меньше, чем слотов в макете,
#     лишние боксы чистим И прячем (текст + фигуры-маркеры рядом), не удаляя.
#     Имена боксов/маркеров — из прямого осмотра колоды (geometry).
# layout -> (ключ-список в спеке, [ {text:[боксы], markers:[фигуры-маркеры]}, ... ])
SLOTS = {
    "bullets": ("bullets", [
        {"text": ["Text 6"],  "markers": ["Shape 5"]},
        {"text": ["Text 8"],  "markers": ["Shape 7"]},
        {"text": ["Text 10"], "markers": ["Shape 9"]},
    ]),
    "icons": ("items", [
        {"text": ["Text 7",  "Text 8"],  "markers": ["Shape 3",  "Shape 4",  "Shape 5",  "Shape 6"]},
        {"text": ["Text 13", "Text 14"], "markers": ["Shape 9",  "Shape 10", "Shape 11", "Shape 12"]},
        {"text": ["Text 19", "Text 20"], "markers": ["Shape 15", "Shape 16", "Shape 17", "Shape 18"]},
    ]),
}

# columns: буллеты — «·» инлайн в тексте (отдельных фигур-маркеров нет).
# По колонке: боксы буллетов по порядку. Лишние просто чистим+прячем.
COLUMN_BULLETS = [
    ["Text 7",  "Text 8",  "Text 9"],    # колонка 0
    ["Text 14", "Text 15", "Text 16"],   # колонка 1
]
COLUMN_BULLET_NAMES = {n for col in COLUMN_BULLETS for n in col}
COLUMN_BULLET_PREFIX = "· "   # фирменный инлайн-маркер буллета в колонках

PAGENUM_RE = re.compile(r"^\s*\d+\s*/\s*\d+\s*$")
_PATH_RE = re.compile(r"([A-Za-z_]\w*)((?:\[\d+\])*)$")

# Боксы, где в колоде осталась авто-гиперссылка (синий 0000EE + подчёркивание),
# созданная автором шаблона. После подстановки текста ссылка протухает —
# нормализуем под фирменный вид (цвет = как у соседних контактов).
HYPERLINK_FIX = {("final", "Text 8"): "F9F4F4"}

# --- Бренд-токены для нативных объектов (из design-system/styles.css) ----
BRAND_FONT = "Core Sans M"
CLR_CHARCOAL = RGBColor(0x11, 0x1C, 0x24)   # угольный — текст
CLR_CHALK    = RGBColor(0xF9, 0xF4, 0xF4)   # меловой — текст на тёмном / зебра
CLR_WHITE    = RGBColor(0xFF, 0xFF, 0xFF)   # белый — зебра
CLR_GREEN    = RGBColor(0x1E, 0xB5, 0x19)   # зелёный — столбцы графика
CLR_SALAT    = RGBColor(0x72, 0xD3, 0x2C)   # салатовый — акцент (последний столбец)
CLR_HAIRLINE = RGBColor(0xE8, 0xE1, 0xE1)   # волосок на меловом

# Фигуры НАРИСОВАННЫХ объектов в колоде (только их удаляем; кикер/заголовок/
# подпись/логотип/фон/номер страницы — НЕ трогаем). Имена — из осмотра колоды.
TABLE_CLUSTER = [
    "Shape 3", "Shape 8", "Shape 9", "Shape 14", "Shape 15", "Shape 20", "Shape 21",
    "Text 4", "Text 5", "Text 6", "Text 7", "Text 10", "Text 11", "Text 12", "Text 13",
    "Text 16", "Text 17", "Text 18", "Text 19", "Text 22", "Text 23", "Text 24", "Text 25",
]
CHART_CLUSTER = [
    "Shape 3", "Shape 5", "Shape 7", "Shape 9", "Shape 11", "Shape 13",
    "Text 4", "Text 6", "Text 8", "Text 10", "Text 12",
    "Text 14", "Text 15", "Text 16", "Text 17", "Text 18",
]

# Макет image (слайд 8): зона под фото — рамка Shape 3 (НЕ картинка-заглушка).
# При наличии фото прячем рамку + иконку-подсказку с подписью «ЗОНА ПОД ФОТО».
IMAGE_ZONE = "Shape 3"
# при вставке фото прячем: рамку (Shape 3), иконку-подсказку (Shape 4/5),
# подпись «ЗОНА ПОД ФОТО» (Text 6) и декор-водяной знак (Image 0, торчит из зоны)
IMAGE_HINT = ["Shape 3", "Shape 4", "Shape 5", "Text 6", "Image 0"]
PHOTO_MAXSIDE = 2000   # длинная сторона, px — чтобы .pptx не распухал
PHOTO_QUALITY = 85     # JPEG


def set_text_keep_format(shape, text):
    """Заменить текст, сохранив форматирование первого run'а (шрифт/размер/цвет)."""
    tf = shape.text_frame
    p = tf.paragraphs[0]
    if p.runs:
        p.runs[0].text = text
        for extra in p.runs[1:]:               # лишние run'ы первого абзаца
            extra._r.getparent().remove(extra._r)
    else:
        p.add_run().text = text
    for extra_p in tf.paragraphs[1:]:           # лишние абзацы
        extra_p._p.getparent().remove(extra_p._p)


def clone_slide(prs, index):
    """Глубоко скопировать слайд-шаблон (вместе с картинками) и вернуть копию."""
    src = prs.slides[index]
    dest = prs.slides.add_slide(src.slide_layout)
    # убрать плейсхолдеры, которые add_slide подставил с макета
    for sh in list(dest.shapes):
        sh._element.getparent().remove(sh._element)
    # перенести все фигуры исходного слайда
    for sh in src.shapes:
        dest.shapes._spTree.append(copy.deepcopy(sh._element))
    # перенести фон слайда (<p:bg> — у Динала тёмный/светлый фон задан на уровне слайда)
    dest_cSld = dest.part._element.find(qn("p:cSld"))
    src_bg = src.part._element.find(qn("p:cSld")).find(qn("p:bg"))
    if src_bg is not None:
        dest_cSld.insert(0, copy.deepcopy(src_bg))   # <p:bg> идёт первым в <p:cSld>, до spTree
    # перенести связи (картинки и т.п.) и переназначить rId по всему cSld (фон + фигуры)
    rid_map = {}
    for rId, rel in src.part.rels.items():
        if rel.reltype in (RT.SLIDE_LAYOUT, RT.NOTES_SLIDE):
            continue                            # макет у копии свой; заметки создаём заново
        if rel.is_external:
            new = dest.part.relate_to(rel.target_ref, rel.reltype, is_external=True)
        else:
            new = dest.part.relate_to(rel.target_part, rel.reltype)
        rid_map[rId] = new
    for el in dest_cSld.iter():
        for attr in (qn("r:embed"), qn("r:id"), qn("r:link")):
            if el.get(attr) in rid_map:
                el.set(attr, rid_map[el.get(attr)])
    return dest


def resolve(field, spec):
    """Достать значение по пути в объекте слайда.

    Поддержка путей: "key", "key.sub", "list[0].field", "list[1].sub[2]".
    Сохранено старое сокращение "bN" -> spec["bullets"][N].
    Возвращает None, если любого звена пути нет (бокс не заполняется).
    """
    if field is None:
        return None
    if re.fullmatch(r"b\d+", field):                 # обратная совместимость
        bullets = spec.get("bullets", [])
        i = int(field[1:])
        return bullets[i] if i < len(bullets) else None
    cur = spec
    for part in field.split("."):
        m = _PATH_RE.match(part)
        if not m:
            return None
        key, idxs = m.group(1), m.group(2)
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
        for ix in re.findall(r"\[(\d+)\]", idxs):     # цепочка индексов [i][j]
            ix = int(ix)
            if not isinstance(cur, list) or ix >= len(cur):
                return None
            cur = cur[ix]
    return cur


def normalize_link_run(shape, hex_color):
    """Снять протухшую авто-гиперссылку (подчёркивание + синий + hlinkClick)
    с первого run'а и привести цвет к фирменному. set_text_keep_format не трогаем."""
    runs = shape.text_frame.paragraphs[0].runs
    if not runs:
        return
    rPr = runs[0]._r.find(qn("a:rPr"))
    if rPr is None:
        return
    if rPr.get("u"):                                  # подчёркивание-ссылка
        del rPr.attrib["u"]
    hlink = rPr.find(qn("a:hlinkClick"))
    if hlink is not None:                             # сама гиперссылка
        rPr.remove(hlink)
    fill = rPr.find(qn("a:solidFill"))
    if fill is not None:                              # синий -> фирменный
        clr = fill.find(qn("a:srgbClr"))
        if clr is not None:
            clr.set("val", hex_color)


# --- Авто-фит дословного текста под бокс РЕАЛЬНЫМ шрифтом ----------------
# normAutofit рендер/LibreOffice игнорируют, поэтому кегль подбираем сами,
# меряя текст настоящим шрифтом run'а. Две границы (по требованию):
#   1) только ступени фирменной типошкалы (единый вид заголовков), ближайшая вниз;
#   2) нижний предел кегля — упёрся и не влезло, НЕ жмём дальше, флагаем в лог.
BRAND_STEPS_PX = [88, 60, 40, 28, 24, 20, 16, 14]   # из tokens/typography.css
EMU_PER_PX = 9525                                    # 1280px = 12192000 EMU
PX_PER_PT = 96 / 72
# Core Sans M .otf files ship inside services/deck/assets/fonts (bundled with the
# service so the autofit measurement works on any OS, including Linux containers).
_FONT_DIR_CORE = os.path.join(os.path.dirname(__file__), "..", "assets", "fonts")
# Arial fallback for non-brand typefaces. Windows keeps them here; on Linux the
# lookup simply misses (isfile == False) and autofit is skipped for that run.
_WIN_FONTS = r"C:\Windows\Fonts"
_pil_font_cache = {}


def _resolve_font_path(typeface, bold, italic):
    tf = (typeface or "").lower()
    if "coresansm" in tf or "core sans" in tf:
        # вес — в имени семейства (CoreSansM65Bold и т.п.); меряем тем же начертанием
        if "75" in tf or "extrabold" in tf:
            name = "CoreSansM-75ExtraBold.otf"
        elif "65" in tf or "bold" in tf:
            name = "CoreSansM-65Bold.otf"
        elif "55" in tf or "medium" in tf:
            name = "CoreSansM-55Medium.otf"
        elif "35" in tf or "light" in tf:
            name = "CoreSansM-35LightItalic.otf" if italic else "CoreSansM-35Light.otf"
        else:
            name = "CoreSansM-45Regular.otf"
        p = os.path.join(_FONT_DIR_CORE, name)
        return p if os.path.isfile(p) else None
    # Arial и неизвестные (метрически близко к Arial)
    fn = ("arialbi.ttf" if bold and italic else
          "arialbd.ttf" if bold else
          "ariali.ttf" if italic else "arial.ttf")
    p = os.path.join(_WIN_FONTS, fn)
    return p if os.path.isfile(p) else None


def _pil_font(typeface, bold, italic, size_px):
    key = (typeface, bold, italic, int(size_px))
    if key not in _pil_font_cache:
        from PIL import ImageFont
        path = _resolve_font_path(typeface, bold, italic)
        _pil_font_cache[key] = ImageFont.truetype(path, int(size_px)) if path else None
    return _pil_font_cache[key]


def _wrap_lines(text, font, max_w):
    """Жадный перенос по словам с измерением реальной ширины (как рисует рендер)."""
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            trial = word if not cur else cur + " " + word
            if not cur or font.getlength(trial) <= max_w:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def _fits(text, font, max_w, max_h):
    lines = _wrap_lines(text, font, max_w)
    asc, desc = font.getmetrics()
    line_h = (asc + desc) * 1.15
    if len(lines) * line_h > max_h:
        return False
    return all(font.getlength(ln) <= max_w for ln in lines)


SLIDE_H_EMU = 6858000          # высота слайда 16:9 (7.5in)


def _is_blocker(other):
    """Снизу «мешает» только то, на что текст НЕ должен наехать: другой текст или фото.
    Карточки/линии/фон и скрытые фигуры — не в счёт (текст по дизайну втекает в их пустоту)."""
    cNvPr = other._element.find(".//" + qn("p:cNvPr"))
    if cNvPr is not None and cNvPr.get("hidden") == "1":
        return False
    if other.shape_type == 13:                       # PICTURE
        return True
    return bool(other.has_text_frame and other.text_frame.text.strip())


def _available_height_emu(shape, slide):
    """Сколько по вертикали реально доступно: от верха бокса до ближайшего
    текста/фото СНИЗУ, что пересекается по горизонтали. Пусто снизу — до низа слайда."""
    top, left, right = shape.top, shape.left, shape.left + shape.width
    limit = SLIDE_H_EMU
    for other in slide.shapes:
        if other is shape or other.top is None:
            continue
        o_top, o_left, o_right = other.top, other.left, other.left + other.width
        if o_top <= top:                             # не ниже верхней кромки бокса
            continue
        if o_right <= left or o_left >= right:        # нет горизонтального пересечения
            continue
        if _is_blocker(other):
            limit = min(limit, o_top)
    return max(0, limit - top)


def _fit_to_brand_scale(shape, slide):
    tf = shape.text_frame
    text = tf.text
    if not text.strip():
        return
    runs = tf.paragraphs[0].runs
    if not runs or not runs[0].font.size:
        return                                       # нет кегля — остаётся normAutofit
    rPr = runs[0]._r.find(qn("a:rPr"))
    latin = rPr.find(qn("a:latin")) if rPr is not None else None
    typeface = latin.get("typeface") if latin is not None else "Arial"
    bold = bool(runs[0].font.bold)
    italic = bool(runs[0].font.italic)
    start_px = round(runs[0].font.size.pt * PX_PER_PT)

    ml = tf.margin_left if tf.margin_left is not None else 91440     # дефолты OOXML
    mr = tf.margin_right if tf.margin_right is not None else 91440
    mt = tf.margin_top if tf.margin_top is not None else 45720
    max_w = (shape.width - ml - mr) / EMU_PER_PX
    max_h = (_available_height_emu(shape, slide) - mt) / EMU_PER_PX   # до текста/фото снизу
    if max_w <= 0 or max_h <= 0:
        return

    font = _pil_font(typeface, bold, italic, start_px)
    if font is None:
        print(f"[autofit] шрифт {typeface!r} не найден — фит пропущен (бокс {shape.name})")
        return
    if _fits(text, font, max_w, max_h):              # влезает на дизайн-кегле — не трогаем
        return
    if len(_wrap_lines(text, font, max_w)) <= 1:     # однострочник по ширине:
        return                                       # высоту по дизайну НЕ жмём (номер/кикер)

    floor = 24 if start_px >= 40 else 14             # пол: ~24px для заголовков
    steps = [s for s in BRAND_STEPS_PX if s < start_px and s >= floor]   # вниз по шкале
    chosen, floored = None, False
    for s in steps:
        f = _pil_font(typeface, bold, italic, s)
        if f and _fits(text, f, max_w, max_h):
            chosen = s
            break
    if chosen is None:                               # ни одна ступень не влезла -> пол
        chosen = floor
        floored = True

    new_pt = Pt(chosen * 0.75)
    for p in tf.paragraphs:
        for r in p.runs:
            r.font.size = new_pt
    tag = " УПОР В ПОЛ (не влезло даже на полу — оставляю на полу)" if floored else ""
    snippet = text.replace("\n", " ")[:46]
    print(f"[autofit] {shape.name}: {start_px}px -> {chosen}px{tag} | «{snippet}»")


def enable_autofit(shape, slide):
    """Подогнать дословный текст реальным шрифтом по фирменной шкале так, чтобы он не
    наехал на текст/фото снизу (см. _fit_to_brand_scale). Плюс <a:normAutofit> как
    страховка для живого PowerPoint (рендер/LibreOffice его игнорируют — потому и фитим)."""
    if not shape.has_text_frame:
        return
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
    _fit_to_brand_scale(shape, slide)


def _by_name(slide, name):
    for sh in slide.shapes:
        if sh.name == name:
            return sh
    return None


def hide_shape(shape):
    """Спрятать фигуру, не удаляя (атрибут hidden у <p:cNvPr>). Вёрстка не плывёт."""
    cNvPr = shape._element.find(".//" + qn("p:cNvPr"))
    if cNvPr is not None:
        cNvPr.set("hidden", "1")


def prune_slots(slide, spec):
    """Лишние слоты (элементов меньше, чем боксов): очистить текст + спрятать.

    Маркеры-фигуры (ромбы/иконки/карточки) прячем вместе с текстом, чтобы
    пустые слоты не висели. Для колонок маркер «·» инлайн — прячем сам бокс.
    """
    layout = spec.get("layout")
    if layout in SLOTS:
        list_key, slots = SLOTS[layout]
        n = len(spec.get(list_key) or [])
        for i, slot in enumerate(slots):
            if i < n:
                continue
            for nm in slot["text"]:
                sh = _by_name(slide, nm)
                if sh is not None and sh.has_text_frame:
                    set_text_keep_format(sh, "")
                    hide_shape(sh)
            for nm in slot["markers"]:
                sh = _by_name(slide, nm)
                if sh is not None:
                    hide_shape(sh)
    if layout == "columns":
        cols = spec.get("columns") or []
        for c, boxes in enumerate(COLUMN_BULLETS):
            provided = len(cols[c].get("bullets") or []) if c < len(cols) else 0
            for j, nm in enumerate(boxes):
                if j < provided:
                    continue
                sh = _by_name(slide, nm)
                if sh is not None and sh.has_text_frame:
                    set_text_keep_format(sh, "")
                    hide_shape(sh)


def cluster_bbox_and_remove(slide, names):
    """Посчитать общий bounding box фигур кластера и удалить ТОЛЬКО их.
    Возвращает (left, top, width, height) в EMU."""
    wanted = set(names)
    L = T = R = B = None
    targets = []
    for sh in slide.shapes:
        if sh.name in wanted:
            targets.append(sh)
            l, t = sh.left, sh.top
            r, b = l + sh.width, t + sh.height
            L = l if L is None else min(L, l)
            T = t if T is None else min(T, t)
            R = r if R is None else max(R, r)
            B = b if B is None else max(B, b)
    for sh in targets:
        sh._element.getparent().remove(sh._element)
    return L, T, R - L, B - T


def _apply_font(run, size, bold, color, name=BRAND_FONT):
    """Шрифт run'а с фирменным начертанием для латиницы И кириллицы (latin/ea/cs)."""
    f = run.font
    f.name = name
    f.size = size
    f.bold = bold
    f.color.rgb = color
    rPr = run._r.find(qn("a:rPr"))
    latin = rPr.find(qn("a:latin"))
    idx = list(rPr).index(latin)
    for k, tag in enumerate(("a:ea", "a:cs"), start=1):
        if rPr.find(qn(tag)) is None:
            el = rPr.makeelement(qn(tag), {"typeface": name})
            rPr.insert(idx + k, el)


def _clear_cell_borders(cell):
    """Убрать жёсткие линии ячейки (границы lnL/lnR/lnT/lnB -> noFill).
    Перебивает рамки табличного стиля по умолчанию."""
    tcPr = cell._tc.get_or_add_tcPr()
    for edge in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
        old = tcPr.find(qn(edge))
        if old is not None:
            tcPr.remove(old)
    for k, edge in enumerate(("a:lnL", "a:lnR", "a:lnT", "a:lnB")):  # порядок важен
        ln = tcPr.makeelement(qn(edge), {})
        ln.append(tcPr.makeelement(qn("a:noFill"), {}))
        tcPr.insert(k, ln)


def _style_cell(cell, text, fill, color, bold):
    cell.fill.solid()
    cell.fill.fore_color.rgb = fill
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    cell.margin_left = Pt(10)
    cell.margin_right = Pt(10)
    cell.margin_top = Pt(3)
    cell.margin_bottom = Pt(3)
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    p.text = text
    _apply_font(p.runs[0], size=Pt(12), bold=bold, color=color)
    _clear_cell_borders(cell)


def build_table(slide, spec, bbox):
    """Нативная таблица в bbox кластера. Шапка тёмная, тело — зебра, без жёстких линий."""
    L, T, W, H = bbox
    data = spec["table"]
    headers = data["headers"]
    rows = data["rows"]
    ncols = len(headers)
    nrows = len(rows) + 1
    gf = slide.shapes.add_table(nrows, ncols, L, T, W, H)
    table = gf.table
    table.first_row = False        # стилевую шапку выключаем — красим вручную
    table.horz_banding = False     # зебру делаем вручную
    # ширины колонок: первая шире (под подписи строк), остальные равные
    weights = [1.5] + [1.0] * (ncols - 1)
    tw = sum(weights)
    for j, w in enumerate(weights):
        table.columns[j].width = int(W * w / tw)
    for i in range(nrows):
        table.rows[i].height = int(H / nrows)
    # шапка: фон угольный, текст меловой, bold
    for j, htext in enumerate(headers):
        _style_cell(table.cell(0, j), str(htext), fill=CLR_CHARCOAL, color=CLR_CHALK, bold=True)
    # тело: зебра белый / меловой, текст угольный, первый столбец bold
    for r, row in enumerate(rows, start=1):
        bg = CLR_WHITE if (r % 2 == 1) else CLR_CHALK
        for j in range(ncols):
            val = str(row[j]) if j < len(row) else ""
            _style_cell(table.cell(r, j), val, fill=bg, color=CLR_CHARCOAL, bold=(j == 0))
    return gf


def build_chart(slide, spec, bbox):
    """Нативная гистограмма (COLUMN_CLUSTERED) в bbox кластера, одна серия, бренд-цвета."""
    L, T, W, H = bbox
    data = spec["chart"]
    cats = [str(c) for c in data["categories"]]
    vals = [float(v) for v in data["values"]]
    cdata = CategoryChartData()
    cdata.categories = cats
    cdata.add_series("Серия", vals)
    gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, L, T, W, H, cdata)
    chart = gf.chart
    chart.has_title = False
    chart.has_legend = False
    chart.font.name = BRAND_FONT
    chart.font.size = Pt(11)
    chart.font.color.rgb = CLR_CHARCOAL

    plot = chart.plots[0]
    plot.gap_width = 70
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format = "General"
    dl.number_format_is_linked = False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.name = BRAND_FONT
    dl.font.size = Pt(12)
    dl.font.bold = True
    dl.font.color.rgb = CLR_CHARCOAL

    series = plot.series[0]
    series.format.fill.solid()
    series.format.fill.fore_color.rgb = CLR_GREEN
    if vals:                                   # последний столбец — салатовый акцент
        last = series.points[len(vals) - 1]
        last.format.fill.solid()
        last.format.fill.fore_color.rgb = CLR_SALAT

    cat_ax = chart.category_axis              # годы снизу, без сетки
    cat_ax.has_major_gridlines = False
    cat_ax.tick_labels.font.name = BRAND_FONT
    cat_ax.tick_labels.font.size = Pt(11)
    cat_ax.tick_labels.font.color.rgb = CLR_CHARCOAL
    val_ax = chart.value_axis                 # ось значений прячем (минимализм)
    val_ax.has_major_gridlines = False
    val_ax.visible = False
    return gf


def _resolve_photo(photo, base_dir):
    """Найти файл фото: абсолютный путь, либо относительно CWD, либо относительно спеки."""
    if not photo:
        return None
    cands = [photo] if os.path.isabs(photo) else [photo]
    if base_dir and not os.path.isabs(photo):
        cands.append(os.path.join(base_dir, photo))
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


def _process_photo(path, box_w, box_h):
    """Pillow: ориентация по EXIF -> ужать (длинная сторона <= 2000) ->
    cover-кроп по центру под пропорции зоны (без искажения). Возвращает поток JPEG."""
    from PIL import Image, ImageOps
    img = Image.open(path)
    img = ImageOps.exif_transpose(img)             # повернуть по EXIF
    img = img.convert("RGB")
    w, h = img.size
    if max(w, h) > PHOTO_MAXSIDE:                   # ужать
        if w >= h:
            nw, nh = PHOTO_MAXSIDE, round(h * PHOTO_MAXSIDE / w)
        else:
            nw, nh = round(w * PHOTO_MAXSIDE / h), PHOTO_MAXSIDE
        img = img.resize((nw, nh), Image.LANCZOS)
    target = box_w / box_h                          # cover-кроп под пропорции зоны
    w, h = img.size
    if w / h > target:                              # шире зоны -> режем ширину
        nw = round(h * target)
        x = (w - nw) // 2
        img = img.crop((x, 0, x + nw, h))
    else:                                           # выше зоны -> режем высоту
        nh = round(w / target)
        y = (h - nh) // 2
        img = img.crop((0, y, w, y + nh))
    buf = BytesIO()
    img.save(buf, "JPEG", quality=PHOTO_QUALITY, optimize=True)
    buf.seek(0)
    return buf


def build_image(slide, spec, base_dir):
    """Вставить фото пользователя в зону (рамку Shape 3). Если фото нет/не найдено —
    заглушка остаётся как есть. Возвращает имя ненайденного фото (для предупреждения)
    либо None, если фото вставлено или поле пустое."""
    zone = _by_name(slide, IMAGE_ZONE)
    if zone is None:
        return None
    wanted = spec.get("photo")
    src = _resolve_photo(wanted, base_dir)
    if src is None:
        if wanted:
            print(f"  [photo] не найден: {wanted!r} — оставляю заглушку")
            return wanted
        return None
    L, T, W, H = zone.left, zone.top, zone.width, zone.height
    stream = _process_photo(src, W, H)
    slide.shapes.add_picture(stream, L, T, width=W, height=H)   # фото поверх
    for nm in IMAGE_HINT:                                       # спрятать рамку + подсказку
        sh = _by_name(slide, nm)
        if sh is not None:
            hide_shape(sh)


def fill_slide(slide, spec, page_no, total, base_dir=None):
    layout = spec["layout"]
    mapping = FILL.get(layout, {})
    for sh in slide.shapes:
        if not sh.has_text_frame:
            continue
        # колонтитул с номером страницы — проставляем по факту
        if PAGENUM_RE.match(sh.text_frame.text):
            set_text_keep_format(sh, f"{page_no:02d} / {total:02d}")
            continue
        field = mapping.get(sh.name)
        if field:
            val = resolve(field, spec)
            if val is not None:
                # в колонках буллет несёт фирменный инлайн-маркер «·»
                if layout == "columns" and sh.name in COLUMN_BULLET_NAMES:
                    val = COLUMN_BULLET_PREFIX + val
                set_text_keep_format(sh, val)
                # авто-подгон кегля: длинный заголовок не наедет на соседний бокс
                enable_autofit(sh, slide)
                # снять протухшую авто-гиперссылку (напр. e-mail на финале)
                if (layout, sh.name) in HYPERLINK_FIX:
                    normalize_link_run(sh, HYPERLINK_FIX[(layout, sh.name)])
    # лишние слоты (меньше элементов, чем боксов) — очистить и спрятать
    prune_slots(slide, spec)
    # нарисованные таблица/график -> удаляем кластер и строим нативный объект в его bbox
    missing_photo = None
    if layout == "table" and spec.get("table"):
        bbox = cluster_bbox_and_remove(slide, TABLE_CLUSTER)
        build_table(slide, spec, bbox)
    elif layout == "chart" and spec.get("chart"):
        bbox = cluster_bbox_and_remove(slide, CHART_CLUSTER)
        build_chart(slide, spec, bbox)
    elif layout == "image" and spec.get("photo"):
        missing_photo = build_image(slide, spec, base_dir)
    # заметки докладчика (путь А: тезисы на слайде, полный текст — здесь)
    if spec.get("notes"):
        slide.notes_slide.notes_text_frame.text = spec["notes"]
    return missing_photo


def drop_slides(prs, sldId_elements):
    lst = prs.slides._sldIdLst
    for sldId in sldId_elements:
        rId = sldId.get(qn("r:id"))
        lst.remove(sldId)
        prs.part.drop_rel(rId)                  # часть-слайд становится недостижимой -> не сохранится


def generate(template_path, spec_path, out_path):
    spec = json.load(open(spec_path, encoding="utf-8"))
    slides_spec = spec["slides"]
    base_dir = os.path.dirname(os.path.abspath(spec_path))   # для путей к фото
    prs = Presentation(template_path)

    original = list(prs.slides._sldIdLst)        # 10 слайдов-примеров — удалим в конце
    total = len(slides_spec)

    missing_photos = []
    for i, s in enumerate(slides_spec, start=1):
        tmpl_idx = TEMPLATES[s["layout"]]
        new_slide = clone_slide(prs, tmpl_idx)
        missing = fill_slide(new_slide, s, i, total, base_dir)
        if missing:
            missing_photos.append(missing)

    drop_slides(prs, original)
    prs.save(out_path)
    print(f"OK: {out_path}  ({total} слайд(ов))")
    return {"slides": total, "missing_photos": missing_photos}


if __name__ == "__main__":
    generate(sys.argv[1], sys.argv[2], sys.argv[3])
