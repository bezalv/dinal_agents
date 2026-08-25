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
import re
from collections import namedtuple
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
# Знак (CC-21 Ф1). Высота и пропорция — ОДНО описание для обоих путей рендера: и для
# отрисовки, и для служебного слоя, и для CSS-токена. Раньше высота 30 была вписана в двух
# местах руками, а ширина в служебном слое считалась как 3.4×высоту — втрое шире реального
# знака (837×741 = 1.13:1), из-за чего проверка воздуха «видела» логотип, которого нет.
#
# Высота 90: размер из колоды CC-20, принятой владельцем. Знак высотой 30 читался как
# сноска, а не как подпись бренда.
LOGO_H = 90.0
LOGO_AR = 837 / 741           # пропорции знака святы (брендбук)
LOGO_W = LOGO_H * LOGO_AR
# Защитное поле: вокруг знака не должно быть ничего ближе половины его высоты (брендбук).
LOGO_CLEAR = LOGO_H / 2

# Знак ГЛАЗАМИ CPU-ЗАМЕРА — не бренд, а поправка модели (CC-27 Ф1).
#
# В колоде знак высотой `LOGO_H` (90): её рисует HTML-путь, и место под знак там резервирует
# сама раскладка — зона слайда со знаком короче снизу (`--logo-reserve`), а блоки рядом с ним
# отодвигаются вправо (`--logo-notch`, `fit_logo_notch`).
#
# Замерное ядро (`engine/measure`) этого резерва не умеет: оно укладывает блоки по зонам
# `layout.ARCHETYPES` как есть. Поставь ему знак в 90 px — и первый/последний слайд получит
# «наезд на служебный слой» там, где в колоде наезда нет; подбор архетипов начнёт браковать
# здоровые варианты. Поэтому замер считает знак по старой высоте: это заведомая недооценка
# в осторожную сторону — замер не запретит того, что в колоде помещается.
#
# Долг: научить `resolve_zones` резервировать место под знак, тогда обе модели сойдутся и
# эта константа уйдёт (см. plans/handoffs).
MEASURE_LOGO_H = 30.0

# Служебный слой слайда (CC-12 Ф1): логотип и номер слайда. Рисует движок, композитор
# про них не знает и объявить не может. Вынесены из захардкоженных координат рендера,
# чтобы Фаза 2 могла проверять «контент не наехал на chrome» — ровно дефект «лого на
# кнопке», который в HTML-спайке никто не поймал.
CHROME_RECTS = {
    'logo': (MARGIN, SLIDE_H - MARGIN - MEASURE_LOGO_H, MEASURE_LOGO_H * LOGO_AR, MEASURE_LOGO_H),
    'slide_number': (SLIDE_W - MARGIN - 100, SLIDE_H - MARGIN - 6, 100.0, 24.0),
}


def chrome_rects(index=None, total=None):
    """Служебный слой КОНКРЕТНОГО слайда (CC-12 Ф3).

    Логотип рисуется только на первом и последнем слайде — а проверка «контент наехал на
    chrome» считала его на всех и штрафовала законно занятый низ середины колоды. Позиция
    слайда неизвестна -> считаем логотип на месте (осторожная сторона: лучше лишний вопрос,
    чем пропущенный наезд).
    """
    rects = {'slide_number': CHROME_RECTS['slide_number']}
    if index is None or index == 1 or index == total:
        rects['logo'] = CHROME_RECTS['logo']
    return rects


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
# Цвет ПАТТЕРНА (CC-12 Ф3): цифра-подложка слайда-раздела. Светлый салатовый, а НЕ
# «зелёный с прозрачностью»: салат, приглушённый до серого, на меловом фоне даёт грязный
# серо-зелёный. Взято из одобренного прототипа (--pattern) и держится как отдельный токен.
PATTERN = RGBColor(0xEC, 0xF6, 0xE4)
# Подложка на тёмном фоне: чуть светлее угольного — иначе на dark её просто нет.
PATTERN_ON_DARK = RGBColor(0x1B, 0x27, 0x31)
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
    # Ступени KPI-цифры (Ф5). Ряд из трёх длинных сумм («89,8 млн ₽» = 451 px каждая)
    # физически не помещается в 1136 px при кегле 88 — движок ронял слайд, и лечила это
    # ДОРОГАЯ пересборка у модели. Ступень вниз решает ту же задачу бесплатно и не трогая
    # ни одного слова автора; выбор ступени — по замеру, а не по вкусу (см. layout.kpi_role).
    'kpi-sm':  dict(size=72, weight='extrabold', lh=1.0, spc=-10, caps=False),
    'kpi-xs':  dict(size=58, weight='extrabold', lh=1.0, spc=-8, caps=False),
    'body':    dict(size=22, weight='regular', lh=1.45, spc=0, caps=False),
    'small':   dict(size=17, weight='regular', lh=1.4, spc=0, caps=False),
    'eyebrow': dict(size=14, weight='medium', lh=1.2, spc=160, caps=True),
}
FONT = 'Core Sans M'
WEIGHT_BOLD = {'bold', 'extrabold'}

# Точные имена семейств по весам. В OTF каждое начертание Core Sans M — ОТДЕЛЬНОЕ
# семейство, а не вариант одного: «CoreSansM35Light», «CoreSansM55Medium» и т.д. Имя
# `Core Sans M` с флагом bold покрывает только два состояния из наших четырёх весов,
# поэтому рендерер (LibreOffice в QA, а при неполном наборе шрифтов и PowerPoint)
# схлопывает light/regular/medium в Regular, а extrabold в Bold. Замер шириной этого
# почти не видит (метрики близки, расхождение <=1%), а НАЧЕРТАНИЕ видит: Light Italic —
# ядро фирменного акцента — в превью до сих пор рисовался обычным курсивом Regular.
_FONT_FACES = {
    'light': 'CoreSansM35Light',
    'regular': 'CoreSansM45Regular',
    'medium': 'CoreSansM55Medium',
    'bold': 'CoreSansM65Bold',
    'extrabold': 'CoreSansM75ExtraBold',
}
_ITALIC_FACES = {'light': 'CoreSansM35Light-Italic'}

# Продуктовый .pptx уезжает к клиенту, где установлен может быть любой набор: там имя
# `Core Sans M` — самое живучее. Точные имена включаются только для QA-рендера, где нам
# нужно увидеть НАСТОЯЩИЕ начертания, а не то, чем их подменили.
_EXACT_FACES = False


def set_exact_faces(flag):
    """Включить точные имена семейств (QA-рендер). Возвращает прежнее значение."""
    global _EXACT_FACES
    was, _EXACT_FACES = _EXACT_FACES, bool(flag)
    return was


def face_name(weight, italic=False):
    if not _EXACT_FACES:
        return FONT
    if italic and weight in _ITALIC_FACES:
        return _ITALIC_FACES[weight]
    return _FONT_FACES.get(weight, FONT)
# Акцент-слово заголовка (CC-10): тот же кегль, Light Italic, зелёным. Это НАЧЕРТАНИЕ
# внутри heading-блока, не отдельная роль типошкалы — собирается rich-run'ом в рендере.
ACCENT_FACE = dict(weight='light', italic=True)


def _set_run_style(run, style, color):
    f = run.font
    f.name = face_name(style['weight'], style.get('italic'))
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


# Символов НЕТ в Core Sans M (проверено по cmap шрифта: U+20BD и U+202F отсутствуют).
# Pillow меряет отсутствующий глиф шириной .notdef (26px на кегле 88), а PowerPoint и
# LibreOffice подставляют его из системного шрифта — рубль там шириной с цифру, вдвое
# шире. Из-за этого КАЖДАЯ сумма в рублях считалась ~25px уже реальной, и «89,8 млн ₽»
# рвалось на две строки уже в самом PowerPoint: движок был уверен, что строка влезла.
# Для ЗАМЕРА подставляем символ сопоставимой ширины; на отрисовку это не влияет.
_WIDTH_SUBSTITUTES = {'₽': '0', ' ': ' '}


def measurable(text):
    """Строка, пригодная для ЗАМЕРА: отсутствующие в шрифте глифы заменены на близкие
    по ширине. Возвращать её пользователю нельзя — это только для метрик."""
    for missing, stand_in in _WIDTH_SUBSTITUTES.items():
        if missing in text:
            text = text.replace(missing, stand_in)
    return text


def _pil_font(weight, size_px):
    key = (weight, int(size_px))
    if key not in _font_cache:
        from PIL import ImageFont
        _font_cache[key] = ImageFont.truetype(str(_FONT_DIR / _FONT_FILES[weight]), int(size_px))
    return _font_cache[key]


# Пробелы, по которым переносить НЕЛЬЗЯ (CC-12 Ф0): узкая неразрывная шпация U+202F
# (разряды и валюта — numfmt) и NBSP U+00A0. `str.split()` рвёт по ним, и «1 132 269 ₽»
# превращается в 4 «слова»: в узком слоте число разъезжается по строкам, а движок этого
# не видит. Единственное место, где раньше спасались обходом, — kpi_row (text_line_width).
NO_BREAK_SPACES = (' ', ' ')


_BREAKABLE_WS = re.compile('[^\\S' + ''.join(NO_BREAK_SPACES) + ']+')


def split_words(text):
    """Слова-кандидаты переноса: рвём по обычным пробелам, неразрывные держим."""
    return [w for w in _BREAKABLE_WS.split(text or '') if w]


def wrap_lines(text, role, width_px):
    style = TYPE[role]
    font = _pil_font(style['weight'], style['size'])
    tracking = style['spc'] / 100 / 0.75 if style['spc'] else 0

    def w(s):
        m = measurable(s)
        base = font.getlength(m.upper() if style['caps'] else m)
        return base + tracking * max(len(s) - 1, 0)

    lines, current = [], ''
    for word in split_words(text):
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


def _seg_width(style):
    """Замерщик ширины для КОНКРЕТНОГО начертания (учитывает caps и трекинг роли)."""
    weight = 'light-italic' if (style.get('italic') and style['weight'] == 'light') else style['weight']
    font = _pil_font(weight, style['size'])
    tracking = style['spc'] / 100 / 0.75 if style['spc'] else 0

    def w(s):
        m = measurable(s)
        base = font.getlength(m.upper() if style['caps'] else m)
        return base + tracking * max(len(s) - 1, 0)
    return w


def wrap_lines_rich(segments, role, width_px):
    """Перенос строк для текста из РАЗНЫХ начертаний (CC-12 Ф3).

    Зачем отдельно от `wrap_lines`: акцент-слово заголовка набирается Light Italic, а он
    ощутимо уже ExtraBold. Замер всего заголовка шрифтом роли давал «оценку сверху» —
    для проверки полей это безопасно, но для КОМПОЗИЦИИ это ложь: движок насчитывал три
    строки там, где рендер рисует две, и слайд ехал вниз или объявлялся непомещающимся.
    Ровно на этом ручной ряд B выигрывал у авто-раскладки на титуле.

    segments: [(text, style_overrides|None)] — как в `rich_text_block`.
    """
    base = TYPE[role]
    words = []  # (слово, замерщик)
    for text_part, overrides in segments:
        style = {**base, **(overrides or {})}
        measurer = _seg_width(style)
        for word in split_words(text_part):
            words.append((word, measurer))
        # Пробел на стыке сегментов: «теряет » + «миллионы» — два слова, не одно.
        if text_part[-1:].isspace() or text_part[:1].isspace():
            continue

    lines, current, current_w = [], [], 0.0
    space_w = _seg_width(base)(' ')
    for word, measurer in words:
        ww = measurer(word)
        add = ww if not current else ww + space_w
        if current and current_w + add > width_px:
            lines.append(' '.join(current))
            current, current_w = [word], ww
        else:
            current.append(word)
            current_w += add
    if current:
        lines.append(' '.join(current))
    return lines


def measure_rich(segments, role, width_px):
    style = TYPE[role]
    return len(wrap_lines_rich(segments, role, width_px)) * style['size'] * style['lh'] * LINE_BASE


def accent_segments(text, accent):
    """Разбить заголовок на сегменты (обычный / акцент-курсив). ЕДИНСТВЕННОЕ место, где
    заголовок делится на части: замер и отрисовка обязаны видеть одно и то же деление."""
    idx = text.find(accent) if accent else -1
    if idx < 0:
        return None
    segs = []
    if idx > 0:
        segs.append((text[:idx], None))
    segs.append((accent, dict(ACCENT_FACE)))
    if idx + len(accent) < len(text):
        segs.append((text[idx + len(accent):], None))
    return segs


def text_line_width(text, role):
    """Ширина текста ОДНОЙ строкой (без переносов), с трекингом. Для KPI-цифр:
    неразрывные шпации (U+202F) внутри числа не должны считаться точками переноса —
    поэтому меряем строку целиком, а не через wrap_lines."""
    style = TYPE[role]
    font = _pil_font(style['weight'], style['size'])
    tracking = style['spc'] / 100 / 0.75 if style['spc'] else 0
    m = measurable(text)
    base = font.getlength(m.upper() if style['caps'] else m)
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
        m = measurable(s)
        base = font.getlength(m.upper() if style['caps'] else m)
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


# Единица «нарисованного» (CC-12 Ф0). Раньше — голый кортеж (x, y, w, h, bleed);
# именованная запись нужна, чтобы слой/вес/группа/объявленная геометрия не разъезжались
# по позициям при каждом расширении.
Box = namedtuple('Box', 'x y w h bleed kind layer weight group declared')


def relative_luminance(color):
    """Относительная яркость (WCAG) 0..1."""
    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(color[0]) + 0.7152 * ch(color[1]) + 0.0722 * ch(color[2])


def contrast_weight(fill, bg):
    """Сколько «чернил» весит заливка на этом фоне: 0 (не видно) .. 1 (полная масса).

    Декор нельзя считать ни как контент, ни как пустоту. Плита цвета мела на белом —
    это почти воздух (её и глазом-то видно на просвет), а та же плита угольным цветом
    съедает пол-слайда и обязана считаться массой. Единая мера для обоих случаев —
    контраст к фону, а не тип фигуры: тогда порог воздуха не приходится чинить под
    каждый новый вид декора.
    """
    return min(1.0, abs(relative_luminance(fill) - relative_luminance(bg)))


def glyph_text(slide, text, size_px, x, y, w, h, color, weight='extrabold'):
    """Декоративный глиф ПРОИЗВОЛЬНОГО кегля (цифра-подложка). Вне типошкалы сознательно:
    это не текст со своей ролью, а графика — размер ей задаёт зона, не композитор."""
    box = slide.shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = box.text_frame
    tf.word_wrap = False
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    pPr = p._p.get_or_add_pPr()
    ln = pPr.makeelement(qn('a:lnSpc'), {})
    ln.append(pPr.makeelement(qn('a:spcPct'), {'val': '100000'}))
    pPr.insert(0, ln)
    run = p.add_run()
    run.text = text
    f = run.font
    f.name = face_name(weight)
    f.size = pt(size_px)
    f.bold = weight in WEIGHT_BOLD
    f.color.rgb = color
    return box


def shadow(shape, blur=60, dist=24, alpha=0.08):
    """Мягкая тень под рамкой-пруфом. Скриншот — чужой объект на нашем слайде: тень
    отделяет его от фона, иначе белый интерфейс сливается с белым слайдом."""
    from lxml import etree
    spPr = shape._element.spPr
    for old in spPr.findall(qn('a:effectLst')):
        spPr.remove(old)
    lst = etree.SubElement(spPr, qn('a:effectLst'))
    outer = etree.SubElement(lst, qn('a:outerShdw'))
    outer.set('blurRad', str(int(blur * EMU_PER_PX)))
    outer.set('dist', str(int(dist * EMU_PER_PX)))
    outer.set('dir', '5400000')  # строго вниз
    outer.set('rotWithShape', '0')
    clr = etree.SubElement(outer, qn('a:srgbClr'))
    clr.set('val', '111C24')
    etree.SubElement(clr, qn('a:alpha')).set('val', str(int(alpha * 100000)))


def weighted_union_area(boxes):
    """Площадь ОБЪЕДИНЕНИЯ боксов с весами — точно, через сжатие координат (CC-12 Ф0).

    Зачем: `sum(w*h)` считает перекрытие ДВАЖДЫ. Пока блоки укладывались одним потоком,
    они были дизъюнктны и разницы не было; с зонами и намеренным оверлапом (цифра-подложка
    под текстом) сумма начала бы врать в сторону «слайд переполнен».

    Точность важна для гейта: на дизъюнктных боксах результат ТОЖДЕСТВЕНЕН сумме, поэтому
    MIN_AIR не требует перекалибровки — это доказуемо, а не «в пределах погрешности».
    Растровая маска такого свойства не даёт (квантование двигало бы площадь).

    Вес — доля площади, идущая в чернила (декор весит по контрасту к фону). В ячейке
    берётся МАКСИМУМ веса: текст поверх бледной подложки не удваивает плотность.
    """
    if not boxes:
        return 0.0
    xs = sorted({c for b in boxes for c in (b.x, b.x + b.w)})
    ys = sorted({c for b in boxes for c in (b.y, b.y + b.h)})
    total = 0.0
    for i in range(len(xs) - 1):
        x0, x1 = xs[i], xs[i + 1]
        cw = x1 - x0
        if cw <= 0:
            continue
        for j in range(len(ys) - 1):
            y0, y1 = ys[j], ys[j + 1]
            ch = y1 - y0
            if ch <= 0:
                continue
            weight = 0.0
            for b in boxes:
                if b.x <= x0 and x1 <= b.x + b.w and b.y <= y0 and y1 <= b.y + b.h:
                    if b.weight > weight:
                        weight = b.weight
            if weight:
                total += cw * ch * weight
    return total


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

    def ink(self, x, y, w, h, bleed=False, kind=None,
            layer='content', weight=1.0, group=None, declared=None):
        """Учесть нарисованное. Поля CC-12 (пока все значения дефолтные — поведение
        не меняется, см. гейт «воздух побитно»):
        - `layer`  — 'surface' | 'backdrop' | 'content' | 'chrome'. Блок спеки всегда
                     'content': модель не может объявить свой текст подложкой.
        - `weight` — доля площади, засчитываемая в чернила (декор весит по контрасту).
        - `group`  — id составного юнита: карточка и её текст, рамка `shot` и её подпись.
                     Пары с одинаковым group не проверяются на пересечение — без этого
                     расширение коллизий немедленно даёт ложные падения.
        - `declared` — (x, y, w, h) ОБЪЯВЛЕННОЙ геометрии рядом с инком по реальной
                     ширине строки. Текстбокс шире своей строки: containment обязан
                     считаться по объявленному, иначе вылет короткой строки не виден.
        """
        self.boxes.append(Box(x, y, w, h, bleed, kind, layer, weight, group,
                              declared if declared is not None else (x, y, w, h)))
        if not bleed:
            if kind == 'text':
                self.text_boxes.append((x, y, w, h, group))
            elif kind == 'image':
                self.image_boxes.append((x, y, w, h, group))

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

    def logo(self, x, y, height=MEASURE_LOGO_H, variant='color'):
        logo(self.slide, x, y, height=height, variant=variant)
        # Инк — по РЕАЛЬНОЙ ширине знака. Прежний множитель 3.4 описывал горизонтальный
        # логотип, которого в ассетах нет: проверка воздуха считала занятыми 200 px пустоты.
        self.ink(x, y, height * LOGO_AR, height)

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
        left = MARGIN
        right = SLIDE_W - MARGIN
        for box in self.boxes:
            if box.bleed:
                continue
            # Containment по ОБЪЯВЛЕННОЙ геометрии (CC-12 Ф0): текстбокс шире своей
            # строки, и инк по реальной ширине молча пропускал бы вылет короткой строки
            # за поле — ровно ту ошибку композитора, ради которой проверка и существует.
            x, y, w, h = box.declared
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
            # Ось X (CC-12 Ф0): раньше не проверялась ВООБЩЕ — `col:8 + span:12` даёт
            # правый край 1978 px при холсте 1280, и это не ловил никто.
            if x + w > right + OVERFLOW_TOLERANCE:
                raise CompositionError(
                    f'{self.name}: блок уходит за правое поле на {x + w - right:.0f} px. '
                    f'Ширина в колонках: col + span не может выходить за 12-ю колонку.'
                )
            if x < left - OVERFLOW_TOLERANCE:
                raise CompositionError(
                    f'{self.name}: блок уходит за левое поле на {left - x:.0f} px.'
                )

    def _check_air(self):
        occupied = weighted_union_area(self.boxes)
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
        for ix, iy, iw, ih, igroup in self.image_boxes:
            for tx, ty, tw, th, tgroup in self.text_boxes:
                # Части одного составного юнита (рамка-пруф и её подпись) — не коллизия
                # по определению: они нарисованы вместе и знают друг о друге.
                if igroup is not None and igroup == tgroup:
                    continue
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
        occupied = weighted_union_area(self.boxes)
        occ = occupied / (SLIDE_W * SLIDE_H)
        if occ < ORPHAN_MAX_OCCUPANCY:
            raise CompositionError(
                f'{self.name}: слайд-осколок — одинокий мелкий блок ({occ:.0%} занятости, '
                f'без заголовка) на пустом холсте. Хвост верни на слайд-источник или раздели '
                f'осмысленно 50/50 (обе половины самодостаточны), но НЕ оставляй сироту.'
            )
