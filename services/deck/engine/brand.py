"""
ДИНАЛ · движок дизайн-кода для слайдов.

Это НЕ шаблоны. Здесь нет готовых макетов и нет слайдов-примеров.
Здесь есть только правила: сетка, типошкала, цвета, отступы, логотип.
Композицию каждого слайда собирает вызывающий код (в проде — LLM),
но собрать её он может ТОЛЬКО из этих примитивов и ТОЛЬКО этими значениями.

Дизайн-код соблюдается не потому, что кто-то старался,
а потому что других величин в распоряжении нет.

Дизайн-пространство: 1280x720 px (16:9). 1 px = 0.75 pt = 9525 EMU.

Портировано из прототипа `.scratch/prototype/brand_v2.py` (CC-04). Отличия от прототипа:
- пороги проверок (воздух / доминанта / акценты) вынесены в ИМЕНОВАННЫЕ КОНСТАНТЫ МОДУЛЯ
  (`MIN_AIR` / `MIN_DOMINANCE` / `MAX_ACCENTS`) — их придётся калибровать на плотных
  материалах (таблицы, финансы), это должно быть одной правкой, а не поиском по коду;
- `_check_bounds` ловит ВЕРХНЕЕ поле тоже (не только нижнее): `anchor:center` с высоким
  контентом уводит верхний блок выше `MARGIN`, и без этой проверки центрированный тяжёлый
  слайд молча срежется сверху;
- шрифты и ассеты едут рядом с движком: `engine/fonts/`, `engine/assets/`.
"""
from pathlib import Path

from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

# ---------------------------------------------------------------- геометрия
SLIDE_W, SLIDE_H = 1280, 720
MARGIN = 72
GUTTER = 20
COLUMNS = 12
CONTENT_W = SLIDE_W - 2 * MARGIN
COL_W = (CONTENT_W - (COLUMNS - 1) * GUTTER) / COLUMNS
EMU_PER_PX = 9525

# ---------------------------------------------------- пороги дизайн-кода (калибруемые)
# Вынесены сюда из Canvas сознательно: на плотных материалах (таблицы, финансовые
# слайды) их придётся подкрутить — и это должна быть ОДНА правка в одном месте,
# а не поиск class-атрибутов по коду. Значения — из прототипа, проверены рендером.
MIN_AIR = 0.45          # не меньше 45% слайда — воздух
                        # CC-10: порог ОСТАВЛЕН при переходе на светлую базу — тело выросло
                        # (20→22), но светлый язык требует не меньше воздуха; финальная
                        # ОСОЗНАННАЯ калибровка — Ф4 на новых фикстурах (правка Сани №1).
MIN_DOMINANCE = 2.0     # доминанта минимум вдвое крупнее следующего по величине
MAX_ACCENTS = 2         # акцент-МАСС максимум два на слайд (см. переосмысление ниже)
# CC-10, переосмысление акцента (правка Сани №2). На тёмной теме акцент = «салатовый
# элемент», и их было мало. На светлой зелёный — это ЯЗЫК (eyebrow, подписи, номера,
# hair-линии сами не зелёные, но мелкий зелёный текст — навигация): считать каждый
# зелёный элемент — проверка либо валит нормальный слайд, либо врёт. Новое определение:
# акцент = зелёная МАССА-фокус — зелёный ТЕКСТ кеглем ≥ ACCENT_MASS_MIN (h2 и крупнее:
# акцент-слово заголовка, зелёная KPI-цифра, display-число) ИЛИ салатовая полоса (rule).
# Мелкий зелёный (< ACCENT_MASS_MIN) — язык, в бюджет акцентов не входит.
ACCENT_MASS_MIN = 40
# Осколок: слайд БЕЗ заголовка, занятый меньше этой доли — почти пустой холст с одиноким
# хвостом (сирота от разбивки). Это дефект вёрстки, движок обязан его ловить (CC-05b).
ORPHAN_MAX_OCCUPANCY = 0.09
# Заголовком для проверки осколка считается уже h3 (28px): слайд с h3+телом — законный
# минимальный слайд, а не сирота. Сирота — это лишь body/small без всякого заголовка.
ORPHAN_NO_HEADING_BELOW = 28
# Допуск переполнения по полю (px). measure() — ОЦЕНКА ширины через Pillow, реальный рендер
# расходится на пару px на строку; плюс модель не мыслит в пикселях. Перелёт в пределах этого
# допуска (< ~1.5% высоты) визуально незаметен и не считается дефектом. Реальная «стена за
# полем» — это десятки px, она по-прежнему роняется. Калибровано на живом ТРАКТе (CC-05b).
OVERFLOW_TOLERANCE = 12
# Доминанта требуется, только если на слайде есть НАСТОЯЩИЙ заголовок (кегль ≥ этого).
# Слайды-читалки (карточки, метка+абзац, параллельные списки) без крупного заголовка —
# это не «слайд-заявление», навязывать им иерархию 2× нельзя.
#
# КАЛИБРОВКА: порог 40px (h2) откалиброван на живом прогоне метода ТРАКТ
# (docs/Методология_создания_агентов.docx, CC-04). Строгое «доминанта ≥2× на КАЖДОМ
# слайде» ложно роняло плотные слайды методички (3 равные карточки, метка+абзац —
# параллельные паттерны без крупной доминанты by design). Порог — одна правка: поднять,
# если нужно строже; связка с MIN_DOMINANCE. Плотный материал (таблицы, финансы) может
# потребовать доп. калибровки — здесь же.
DOMINANCE_REQUIRED_ABOVE = 40
# Коллизия картинка↔текст (CC-06): пересечение боксов меньше этого (px по каждой оси) —
# шум замера (measure — оценка Pillow), не наезд. Реальный наезд — десятки px.
COLLISION_TOLERANCE = 6


def px(value):
    return Emu(int(round(value * EMU_PER_PX)))


def pt(value):
    return Pt(value * 0.75)


def col(index, span=1):
    x = MARGIN + index * (COL_W + GUTTER)
    w = span * COL_W + (span - 1) * GUTTER
    return x, w


# ------------------------------------------------------------------- цвета
CHARCOAL = RGBColor(0x11, 0x1C, 0x24)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
CHALK = RGBColor(0xF9, 0xF4, 0xF4)
SALAT = RGBColor(0x72, 0xD3, 0x2C)
GREEN = RGBColor(0x1E, 0xB5, 0x19)
GREEN_DARK = RGBColor(0x02, 0x8E, 0x37)
CHALK_LINE = RGBColor(0xE8, 0xE1, 0xE1)
# Зелёная семья бренда — для счёта акцент-масс (см. ACCENT_MASS_MIN выше).
GREEN_FAMILY = (SALAT, GREEN, GREEN_DARK)

# CC-10: тело на светлом — мягче прежнего (0x41,0x4A,0x51 → 0x54,0x5C,0x63): светлая
# воздушная база читается «дороже» с приглушённым телом; угольный INK — заголовкам.
# Значение из одобренного прототипа .scratch/v3 (INK_SOFT).
TEXT_BODY_ON_LIGHT = RGBColor(0x54, 0x5C, 0x63)
TEXT_MUTED_ON_LIGHT = RGBColor(0x6B, 0x73, 0x79)
TEXT_BODY_ON_DARK = RGBColor(0xC9, 0xCE, 0xD2)
TEXT_MUTED_ON_DARK = RGBColor(0x8B, 0x93, 0x99)

# --------------------------------------------------------------- типошкала
TYPE = {
    # Доминанта. Правило «размер = важность»: главная мысль должна быть
    # НЕ на пару пунктов крупнее, а в разы. Без этой ступени драмы не будет.
    #
    # hero 150px — ОСОЗНАННОЕ РАСШИРЕНИЕ брендбука вверх. Потолок брендбука — display 88px;
    # ступень hero добавлена сверх него сознательно (согласовано с продуктом) ради правила
    # «размер = важность»: доминанта должна быть крупнее следующего кегля В РАЗЫ, а не на
    # пару пунктов. Дальше дизайн-кода вверх без отдельного согласования не выходить.
    #
    # CC-10 (визуальный язык v3, светлая база): display 88→92, lead 24→26, body 20→22,
    # small 16→17 — светлая тема требует крупнее тело (одобренный прототип .scratch/v3).
    # + `kpi` — числа KPI-ряда (крупные, плотный трекинг). Италик задаёт ключ `italic`
    # (Light Italic — фирменный «курсивный» контраст, акцент-слово заголовка).
    'hero':    dict(size=150, weight='extrabold', lh=0.96, spc=-20, caps=False),
    'display': dict(size=92, weight='extrabold', lh=1.02, spc=0, caps=False),
    'h1':      dict(size=60, weight='bold', lh=1.06, spc=0, caps=False),
    # h2 40→44: тело выросло до 22, и пара «заголовок слайда + тело» обязана держать
    # доминанту ≥2× (44/22 = 2.0). Оставить 40 — каждый h2+body слайд валился бы на 1.8×.
    'h2':      dict(size=44, weight='bold', lh=1.14, spc=0, caps=False),
    'h3':      dict(size=28, weight='medium', lh=1.18, spc=0, caps=False),
    'lead':    dict(size=26, weight='light', lh=1.4, spc=0, caps=False),
    # kpi 76 (прототип) → 88: (а) единая шкала крупных цифр — KPI и display-число одного
    # кегля (методология CC-07); (б) канонический слайд «h2-заголовок + KPI-ряд» держит
    # доминанту ровно 2.0× (88/44). При 76 такой слайд валился на 1.7×.
    'kpi':     dict(size=88, weight='extrabold', lh=1.0, spc=-10, caps=False),
    'body':    dict(size=22, weight='regular', lh=1.45, spc=0, caps=False),
    'small':   dict(size=17, weight='regular', lh=1.4, spc=0, caps=False),
    'eyebrow': dict(size=14, weight='medium', lh=1.2, spc=160, caps=True),
}
FONT = 'Core Sans M'
WEIGHT_BOLD = {'bold', 'extrabold'}
# Акцент-слово заголовка (CC-10): тот же кегль, Light Italic, зелёным. Это НАЧЕРТАНИЕ
# внутри heading-блока, не отдельная роль типошкалы — собирается rich-run'ом в рендере.
ACCENT_FACE = dict(weight='light', italic=True)


def _set_run_style(run, style, color):
    f = run.font
    f.name = FONT
    f.size = pt(style['size'])
    f.bold = style['weight'] in WEIGHT_BOLD
    f.italic = bool(style.get('italic'))
    f.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    if style['spc']:
        rPr.set('spc', str(style['spc']))
    if style['caps']:
        rPr.set('cap', 'all')
    rPr.set('kern', '1200')


def _set_line_spacing(paragraph, style):
    pPr = paragraph._p.get_or_add_pPr()
    ln = pPr.makeelement(qn('a:lnSpc'), {})
    pct = pPr.makeelement(qn('a:spcPct'), {'val': str(int(style['lh'] * 100000))})
    ln.append(pct)
    pPr.insert(0, ln)


def text_block(slide, content, role, x, y, w, h=None, color=CHARCOAL,
               align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    style = TYPE[role]
    if h is None:
        h = style['size'] * style['lh'] * 1.6
    box = slide.shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    paragraphs = content if isinstance(content, (list, tuple)) else [content]
    for i, para in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        _set_line_spacing(p, style)
        run = p.add_run()
        run.text = para
        _set_run_style(run, style, color)
    return box


def rich_text_block(slide, segments, role, x, y, w, h=None):
    """Один параграф из разностилевых run'ов НА БАЗЕ роли (CC-10: акцент-слово заголовка).

    segments: [(text, style_overrides|None, color)] — overrides накладываются на TYPE[role]
    (кегль/межстрочный сохраняются: акцент-слово живёт в том же заголовке, меняется только
    начертание Light Italic и цвет)."""
    style = TYPE[role]
    if h is None:
        h = style['size'] * style['lh'] * 1.6
    box = slide.shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    _set_line_spacing(p, style)
    for text_part, overrides, color in segments:
        run = p.add_run()
        run.text = text_part
        _set_run_style(run, {**style, **(overrides or {})}, color)
    return box


def rect(slide, x, y, w, h, fill=None, line=None, line_w=1):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, px(x), px(y), px(w), px(h))
    shape.shadow.inherit = False
    if fill is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = pt(line_w)
    return shape


def background(slide, prs, color):
    from lxml import etree
    cSld = slide._element.find(qn('p:cSld'))
    bg = etree.Element(qn('p:bg'))
    bgPr = etree.SubElement(bg, qn('p:bgPr'))
    solid = etree.SubElement(bgPr, qn('a:solidFill'))
    clr = etree.SubElement(solid, qn('a:srgbClr'))
    clr.set('val', str(color))
    etree.SubElement(bgPr, qn('a:effectLst'))
    cSld.insert(0, bg)


# ------------------------------------------------------------------ замер текста
# Композиция без замера — гадание. Блоки ложатся потоком: следующий начинается
# там, где кончился предыдущий, а не по угаданной координате.
_FONT_FILES = {
    'light': 'CoreSansM-35Light.otf',
    # CC-10: фирменный «курсивный» контраст — Light Italic (акцент-слово в заголовке).
    'light-italic': 'CoreSansM-35LightItalic.otf',
    'regular': 'CoreSansM-45Regular.otf',
    'medium': 'CoreSansM-55Medium.otf',
    'bold': 'CoreSansM-65Bold.otf',
    'extrabold': 'CoreSansM-75ExtraBold.otf',
}
_FONT_DIR = Path(__file__).parent / 'fonts'
_font_cache = {}


def _pil_font(weight, size_px):
    key = (weight, int(size_px))
    if key not in _font_cache:
        from PIL import ImageFont
        _font_cache[key] = ImageFont.truetype(str(_FONT_DIR / _FONT_FILES[weight]), int(size_px))
    return _font_cache[key]


def wrap_lines(text, role, width_px):
    style = TYPE[role]
    font = _pil_font(style['weight'], style['size'])
    tracking = style['spc'] / 100 / 0.75 if style['spc'] else 0

    def w(s):
        base = font.getlength(s.upper() if style['caps'] else s)
        return base + tracking * max(len(s) - 1, 0)

    lines, current = [], ''
    for word in text.split():
        cand = (current + ' ' + word).strip()
        if w(cand) <= width_px or not current:
            current = cand
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


# ГРАБЛЯ OOXML: lnSpc в процентах считается от ОДИНАРНОГО интервала шрифта
# (примерно 1.2 кегля), а не от самого кегля. Замер без этого множителя
# занижает высоту блока на ~20% — и следующий блок наезжает на предыдущий.
LINE_BASE = 1.2


def measure(text, role, width_px):
    style = TYPE[role]
    lines = len(wrap_lines(text, role, width_px))
    return lines * style['size'] * style['lh'] * LINE_BASE


def text_line_width(text, role):
    """Ширина текста ОДНОЙ строкой (без переносов), с трекингом. Для KPI-цифр:
    неразрывные шпации (U+202F) внутри числа не должны считаться точками переноса —
    поэтому меряем строку целиком, а не через wrap_lines."""
    style = TYPE[role]
    font = _pil_font(style['weight'], style['size'])
    tracking = style['spc'] / 100 / 0.75 if style['spc'] else 0
    base = font.getlength(text.upper() if style['caps'] else text)
    return base + tracking * max(len(text) - 1, 0)


def text_width(text, role, width_px):
    """Реальная ширина текста в px — максимум по перенесённым строкам, не шире бокса.

    Нужна честному замеру воздуха: короткий заголовок в широкой колонке занимает
    массу своих букв, а не всю колонку. Инк по ширине бокса завышал бы плотность.
    """
    style = TYPE[role]
    font = _pil_font(style['weight'], style['size'])
    tracking = style['spc'] / 100 / 0.75 if style['spc'] else 0

    def w(s):
        base = font.getlength(s.upper() if style['caps'] else s)
        return base + tracking * max(len(s) - 1, 0)

    lines = wrap_lines(text, role, width_px)
    return min(width_px, max((w(line) for line in lines), default=0.0))


class Flow:
    """Вертикальный поток: каждый блок знает свою реальную высоту."""

    def __init__(self, slide, x, y, w):
        self.slide, self.x, self.y, self.w = slide, x, y, w

    def text(self, content, role, color=CHARCOAL, gap=0, align=PP_ALIGN.LEFT):
        h = measure(content, role, self.w)
        text_block(self.slide, content, role, self.x, self.y, self.w, h + 4,
                   color=color, align=align)
        self.y += h + gap
        return self

    def rule(self, w=48, h=4, color=SALAT, gap=0):
        rect(self.slide, self.x, self.y, w, h, fill=color)
        self.y += h + gap
        return self

    def space(self, gap):
        self.y += gap
        return self

    @property
    def bottom(self):
        return self.y


SAFE_BOTTOM = SLIDE_H - MARGIN


def assert_fits(name, bottom, limit=None):
    """Переполнение — это дефект, а не мелочь. Движок обязан о нём кричать."""
    limit = limit or SAFE_BOTTOM
    if bottom > limit:
        raise LayoutOverflow(
            f'{name}: содержимое уходит за нижнее поле на {bottom - limit:.0f} px. '
            f'Композиция должна ужаться (меньше блоков на слайде) или текст — переехать на следующий слайд.'
        )


class LayoutOverflow(Exception):
    pass


# ------------------------------------------------------------------ примитивы бренда
ASSETS = Path(__file__).parent / 'assets'


def logo(slide, x, y, height=28, variant='color'):
    """Логотип: задаём только высоту — пропорции сохраняются всегда."""
    slide.shapes.add_picture(str(ASSETS / f'logo_{variant}.png'), px(x), px(y), height=px(height))


def accent_rule(slide, x, y, w=64, h=4, color=SALAT):
    rect(slide, x, y, w, h, fill=color)


def eyebrow(slide, text, x, y, w, color=SALAT):
    return text_block(slide, text, 'eyebrow', x, y, w, color=color)


def image_contain(slide, image_path, x, y, w, h):
    """Вписать без искажения пропорций, по центру зоны."""
    from PIL import Image
    with Image.open(image_path) as im:
        iw, ih = im.size
    scale = min(w / iw, h / ih)
    dw, dh = iw * scale, ih * scale
    slide.shapes.add_picture(str(image_path), px(x + (w - dw) / 2), px(y + (h - dh) / 2),
                             px(dw), px(dh))


def image_cover(slide, image_path, x, y, w, h, focus=(0.5, 0.5)):
    """Заполнить зону с обрезкой по смысловому центру. Пропорции не искажаются."""
    from PIL import Image
    with Image.open(image_path) as im:
        iw, ih = im.size
    zone_ar, img_ar = w / h, iw / ih
    pic = slide.shapes.add_picture(str(image_path), px(x), px(y), px(w), px(h))
    if img_ar > zone_ar:
        cut = 1 - zone_ar / img_ar
        pic.crop_left = cut * focus[0]
        pic.crop_right = cut * (1 - focus[0])
    else:
        cut = 1 - img_ar / zone_ar
        pic.crop_top = cut * focus[1]
        pic.crop_bottom = cut * (1 - focus[1])
    return pic


def slide_number(slide, n, total, dark=False):
    color = TEXT_MUTED_ON_DARK if dark else TEXT_MUTED_ON_LIGHT
    text_block(slide, f'{n:02d} / {total:02d}', 'small',
               SLIDE_W - MARGIN - 100, SLIDE_H - MARGIN - 6, 100,
               color=color, align=PP_ALIGN.RIGHT)


# =====================================================================
# ПРАВИЛА КОМПОЗИЦИИ КАК ПРОВЕРКИ, А НЕ КАК ПОЖЕЛАНИЯ
#
# Модель, которая компонует слайд, обойдёт любое правило из промпта.
# Проверку — не обойдёт. Поэтому «размер = важность», «воздух»,
# «один акцент» и «одна мысль» живут здесь, в коде, а не в тексте промпта.
# =====================================================================

class CompositionError(Exception):
    pass


class Canvas:
    """Слайд, который знает, что на нём нарисовано, и может себя проверить.

    Пороги проверок — модульные константы MIN_AIR / MIN_DOMINANCE / MAX_ACCENTS
    (см. верх файла). Класс на них ссылается, но НЕ владеет ими: калибровка идёт
    в одном месте модуля, а не по class-атрибутам.
    """

    MIN_AIR = MIN_AIR
    MIN_DOMINANCE = MIN_DOMINANCE
    MAX_ACCENTS = MAX_ACCENTS

    def __init__(self, slide, name):
        self.slide = slide
        self.name = name
        self.boxes = []      # площадь контента (текст, фото, карточки) — но не фоновые плашки
        self.sizes = []      # кегли текста на слайде
        self.accents = 0
        # Боксы по РОДУ контента — для проверки коллизий картинка↔текст (CC-06).
        # Текст на bleed-фоне легален (фото на вылет — фон), поэтому bleed сюда не попадает.
        self.text_boxes = []
        self.image_boxes = []

    def ink(self, x, y, w, h, bleed=False, kind=None):
        # bleed=True — элемент СОЗНАТЕЛЬНО уходит в обрез (фото на вылет).
        # Всё остальное обязано жить внутри полей.
        # kind: 'text' | 'image' | None — участие в проверке коллизий картинка↔текст.
        # None — нейтрально (карточки, акцент-полосы, подпись внутри shot-рамки).
        self.boxes.append((x, y, w, h, bleed))
        if not bleed:
            if kind == 'text':
                self.text_boxes.append((x, y, w, h))
            elif kind == 'image':
                self.image_boxes.append((x, y, w, h))

    def count_accent(self, color, size=None):
        """Учесть акцент-МАССУ (CC-10): зелёный текст кеглем ≥ ACCENT_MASS_MIN или
        полоса (size=None). Мелкий зелёный — язык светлой темы, не акцент."""
        if color in GREEN_FAMILY and (size is None or size >= ACCENT_MASS_MIN):
            self.accents += 1

    def text(self, content, role, x, y, w, color=CHARCOAL, align=PP_ALIGN.LEFT):
        h = measure(content, role, w)
        text_block(self.slide, content, role, x, y, w, h + 4, color=color, align=align)
        self.ink(x, y, w, h, kind='text')
        self.sizes.append(TYPE[role]['size'])
        self.count_accent(color, TYPE[role]['size'])
        return h

    def accent(self, x, y, w=96, h=6, color=SALAT):
        rect(self.slide, x, y, w, h, fill=color)
        self.ink(x, y, w, h)
        self.count_accent(color)

    def panel(self, x, y, w, h, fill):
        """Фоновая плашка — это не контент. В воздух не засчитывается."""
        rect(self.slide, x, y, w, h, fill=fill)

    def card(self, x, y, w, h, fill=WHITE, line=CHALK_LINE):
        rect(self.slide, x, y, w, h, fill=fill, line=line)
        self.ink(x, y, w, h)

    def picture(self, path, x, y, w, h, focus=(0.5, 0.5), bleed=False):
        image_cover(self.slide, path, x, y, w, h, focus=focus)
        self.ink(x, y, w, h, bleed=bleed, kind='image')

    def logo(self, x, y, height=30, variant='color'):
        logo(self.slide, x, y, height=height, variant=variant)
        self.ink(x, y, height * 3.4, height)

    # ------------------------------------------------------------ проверки

    def check(self):
        self._check_bounds()
        self._check_air()
        self._check_dominance()
        self._check_accents()
        self._check_orphan()
        self._check_collision()

    def _check_bounds(self):
        # Оба поля — не рекомендация. Низ ловил прототип; верх добавлен в CC-04:
        # anchor:center с высоким контентом уводит первый блок выше MARGIN, и без
        # этой проверки центрированный тяжёлый слайд молча срезался бы сверху.
        top = MARGIN
        bottom = SLIDE_H - MARGIN
        for x, y, w, h, bleed in self.boxes:
            if bleed:
                continue
            if y + h > bottom + OVERFLOW_TOLERANCE:
                raise CompositionError(
                    f'{self.name}: блок уходит за нижнее поле на {y + h - bottom:.0f} px. '
                    f'Поле слайда — не рекомендация: понизь роль крупного заголовка '
                    f'(hero→display→h1) ИЛИ перенеси часть мыслей на следующий слайд.'
                )
            if y < top - OVERFLOW_TOLERANCE:
                raise CompositionError(
                    f'{self.name}: блок уходит за верхнее поле на {top - y:.0f} px '
                    f'(вероятно, центрированный контент слишком высок). '
                    f'Поле слайда — не рекомендация: часть мыслей должна уехать на следующий слайд.'
                )

    def _check_air(self):
        occupied = sum(w * h for _, _, w, h, _ in self.boxes)
        air = 1 - occupied / (SLIDE_W * SLIDE_H)
        if air < self.MIN_AIR:
            raise CompositionError(
                f'{self.name}: воздуха {air:.0%}, нужно ≥{self.MIN_AIR:.0%}. '
                f'Слайд перегружен — часть мыслей должна уехать на следующий.'
            )

    def _check_dominance(self):
        if len(self.sizes) < 2:
            return
        uniq = sorted(set(self.sizes), reverse=True)
        # Слайд-читалка (нет заголовка ≥ DOMINANCE_REQUIRED_ABOVE) — иерархию не навязываем.
        # Параллельные карточки/списки и метка+абзац живут без крупной доминанты законно.
        if uniq[0] < DOMINANCE_REQUIRED_ABOVE:
            return
        if len(uniq) < 2:
            raise CompositionError(f'{self.name}: всё одного кегля — на слайде нет главного.')
        if uniq[0] / uniq[1] < self.MIN_DOMINANCE:
            raise CompositionError(
                f'{self.name}: доминанта {uniq[0]}px против {uniq[1]}px — разница всего '
                f'{uniq[0]/uniq[1]:.1f}x, нужно ≥{self.MIN_DOMINANCE}x. '
                f'Глазу не за что зацепиться: главное должно быть крупнее В РАЗЫ, а не на пару пунктов.'
            )

    def _check_accents(self):
        if self.accents > self.MAX_ACCENTS:
            raise CompositionError(
                f'{self.name}: акцент использован {self.accents} раз. '
                f'Пять акцентов — это ноль акцентов; выделять можно одно.'
            )

    def _check_collision(self):
        # Картинка НЕ налезает на текст (CC-06). ТОЛЬКО картинка↔текст — это то, на что
        # наступили в demo (.scratch/sell слайд 01); полные коллизии всех блоков и
        # авто-размер контейнеров — отдельный долг ВНЕ CC-06, сюда не расползаемся.
        # bleed-картинки исключены при ink (фон на вылет — текст поверх легален).
        for ix, iy, iw, ih in self.image_boxes:
            for tx, ty, tw, th in self.text_boxes:
                over_x = min(ix + iw, tx + tw) - max(ix, tx)
                over_y = min(iy + ih, ty + th) - max(iy, ty)
                if over_x > COLLISION_TOLERANCE and over_y > COLLISION_TOLERANCE:
                    raise CompositionError(
                        f'{self.name}: картинка налезает на текст '
                        f'(пересечение {over_x:.0f}×{over_y:.0f} px). Картинка живёт в СВОЕЙ '
                        f'зоне: уведи её в правую зону/рамку или сузь текстовую колонку — '
                        f'текст и скрин не делят одну область.'
                    )

    def _check_orphan(self):
        # Осколок — одинокий мелкий хвост на пустом холсте (сирота от разбивки).
        # Ловим ТОЛЬКО когда нет настоящего заголовка (иначе это законное слайд-заявление
        # вроде «Проверки бинарны») и слайд почти пуст. Картинки без текста — не наш случай.
        if not self.sizes or max(self.sizes) >= ORPHAN_NO_HEADING_BELOW:
            return
        occupied = sum(w * h for _, _, w, h, _ in self.boxes)
        occ = occupied / (SLIDE_W * SLIDE_H)
        if occ < ORPHAN_MAX_OCCUPANCY:
            raise CompositionError(
                f'{self.name}: слайд-осколок — одинокий мелкий блок ({occ:.0%} занятости, '
                f'без заголовка) на пустом холсте. Хвост верни на слайд-источник или раздели '
                f'осмысленно 50/50 (обе половины самодостаточны), но НЕ оставляй сироту.'
            )
