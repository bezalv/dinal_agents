#!/usr/bin/env python3
"""
ДИНАЛ · СКРИНШОТ С ВЫНОСКОЙ НА ЧИСЛО (CC-18 Ф1, замер стоимости элемента).

Зачем элемент. Треть колоды показывает доказательство скриншотом, который ужат до
нечитаемости (`plans/handoffs/DEBT_deck-media-zone-readability.md`). Геометрией это не
лечится: экран целиком в половину слайда читаться не будет никогда. Лечится ПРИЁМОМ —
показать увеличенный фрагмент с главной цифрой и указать, откуда он взят.

Состав элемента:
  - рамка со скриншотом целиком (контекст: видно, что это за интерфейс);
  - прямоугольник-указатель на области интереса прямо на скриншоте;
  - увеличенный фрагмент этой области рядом;
  - число и подпись к нему.

Контракт блока:
    {"type": "callout", "source": "shot.png",
     "focus": [0.06, 0.55, 0.30, 0.22],     # доля от скрина: x, y, w, h
     "value": "12 992 031 ₽",
     "caption": "длинная подпись, которая обязана уложиться и не наехать"}

Файл отдельный сознательно: это ЗАМЕР стоимости приёма в нынешнем движке, а не внедрение.
Подключение к рендеру — тремя строчками-хуками, они посчитаны в отчёте отдельно.
"""
from pathlib import Path

from .brand import (
    CHALK_LINE, GREEN_DARK, LINE_BASE, SALAT, TEXT_MUTED_ON_DARK, TEXT_MUTED_ON_LIGHT,
    TYPE, WHITE, image_contain, measure, px, rect, text_block, text_line_width,
)

# --- величины элемента. Каждая объявлена здесь, ни одной по месту использования.
PAD = 12.0              # поле рамки вокруг скриншота
GAP = 20.0              # зазор между рамкой и колонкой выноски
ZOOM_H = 150.0          # высота увеличенного фрагмента
FOCUS_LINE = 2.0        # толщина указателя на области интереса
VALUE_ROLE = "h2"       # число выноски — заголовочная ступень, не kpi: оно внутри блока
CAPTION_ROLE = "small"
VALUE_GAP = 10.0        # между числом и его подписью
MIN_SHOT_W = 320.0      # уже этого скриншот перестаёт быть контекстом
CALLOUT_MIN_W = 240.0   # уже этого колонка выноски не держит русскую строку
CALLOUT_MAX_SHARE = 0.42  # доля ширины блока под выноску: остальное — скриншоту
# Потолок высоты рамки. Широкий скрин (1.86:1) при полной ширине блока даёт рамку под
# 360 px — вместе с заголовком слайда это уже перелёт за нижнее поле, и движок такой
# слайд роняет (поймано на первом же прогоне). Рамка обязана знать свой потолок сама.
MAX_FRAME_H = 300.0


def _focus(block):
    """Область интереса в долях. Без неё выноска указывает на середину нижней трети —
    туда, где в интерфейсах чаще всего таблица с итогом."""
    focus = block.get("focus") or [0.05, 0.55, 0.35, 0.25]
    x, y, w, h = (float(v) for v in focus)
    return max(0.0, x), max(0.0, y), min(w, 1.0 - x), min(h, 1.0 - y)


# Ступени кегля числа выноски — от крупной к мелкой. Число обязано поместиться В ОДНУ
# СТРОКУ: «1 132 269 / ₽» с оторванным знаком рубля — не число, а мусор (та же болезнь,
# что лечит `kpi_role` у ряда цифр).
VALUE_ROLES = ("h2", "h3", "lead")
# Запас на расхождение замера с настоящим движком набора — тот же приём, что у кнопки
# (): число шириной ровно в колонку срывается на вторую строку, и знак рубля
# оказывается отдельной строкой поверх подписи.
VALUE_SAFETY = 8.0


def value_role(block, w):
    """Ступень кегля, при которой число выноски укладывается в колонку одной строкой."""
    value = block.get("value") or ""
    col_w = callout_width(block, w)
    for role in VALUE_ROLES:
        if text_line_width(value, role) + VALUE_SAFETY <= col_w:
            return role
    return VALUE_ROLES[-1]


def callout_width(block, w):
    """Ширина колонки выноски: по САМОЙ ДЛИННОЙ строке, но в границах доли блока.

    Это и есть подгонка под длину текста — работа, которая остаётся нашей в любом пути
    рендера: браузер посчитал бы перенос, но ширину колонки всё равно выбираем мы.
    """
    value = block.get("value") or ""
    want = text_line_width(value, VALUE_ROLE) if value else 0.0
    upper = max(CALLOUT_MIN_W, w * CALLOUT_MAX_SHARE)
    return max(CALLOUT_MIN_W, min(want, upper))


def contain_rect(x, y, w, h, ar):
    """Куда `image_contain` фактически кладёт картинку внутри рамки.

    Нужно, чтобы указатель и увеличенный фрагмент смотрели на ОДНО место: доли области
    интереса заданы относительно картинки, а не относительно рамки, и без этого пересчёта
    указатель показывает на поле рядом со скриншотом (поймано на первом же рендере).
    """
    if ar <= 0:
        return x, y, w, h
    if w / h > ar:                       # рамка шире картинки — поля по бокам
        iw = h * ar
        return x + (w - iw) / 2, y, iw, h
    ih = w / ar                          # рамка выше — поля сверху и снизу
    return x, y + (h - ih) / 2, w, ih


def callout_height(block, w, photos_dir=None):
    """Высота всего юнита при заданной ширине."""
    from .layout import image_aspect
    shot_w = max(MIN_SHOT_W, w - callout_width(block, w) - GAP)
    ar = image_aspect(block.get("source"), photos_dir) or 1.6
    frame_h = min(MAX_FRAME_H, (shot_w - 2 * PAD) / ar + 2 * PAD)

    col_w = callout_width(block, w)
    value_h = (TYPE[value_role(block, w)]["size"] * TYPE[value_role(block, w)]["lh"] * LINE_BASE
               if block.get("value") else 0.0)
    cap_h = measure(block.get("caption"), CAPTION_ROLE, col_w) if block.get("caption") else 0.0
    column_h = ZOOM_H + VALUE_GAP + value_h + (VALUE_GAP if cap_h else 0) + cap_h

    # Юнит высотой по большей из колонок: скриншот не обязан быть выше выноски и наоборот.
    return max(frame_h, column_h)


def draw_callout(c, block, x, y, w, h, bg, photos_dir, missing, dark):
    """Нарисовать элемент. Возвращает список отсутствующих файлов (как и рамка-пруф)."""
    line_color = TEXT_MUTED_ON_DARK if dark else CHALK_LINE
    muted = TEXT_MUTED_ON_DARK if dark else TEXT_MUTED_ON_LIGHT
    group = f"callout-{id(block)}"

    col_w = callout_width(block, w)
    shot_w = max(MIN_SHOT_W, w - col_w - GAP)
    from .layout import image_aspect
    ar = image_aspect(block.get("source"), photos_dir) or 1.6
    frame_h = min(h, MAX_FRAME_H, (shot_w - 2 * PAD) / ar + 2 * PAD)

    # 1) рамка со скриншотом целиком
    frame = rect(c.slide, x, y, shot_w, frame_h, fill=None if dark else WHITE,
                 line=line_color, line_w=1)
    c.ink(x, y, shot_w, frame_h, kind='image', group=group)

    path = Path(photos_dir) / Path(block["source"]).name if photos_dir else None
    if path is None or not path.is_file():
        if block["source"] not in missing:
            missing.append(block["source"])
        path = None

    inner_x, inner_y = x + PAD, y + PAD
    inner_w, inner_h = shot_w - 2 * PAD, frame_h - 2 * PAD
    if path is not None and inner_h > 0:
        image_contain(c.slide, path, inner_x, inner_y, inner_w, inner_h)

    # 2) указатель на области интереса — поверх САМОЙ картинки, а не поверх рамки
    fx, fy, fw, fh = _focus(block)
    ix, iy, iw, ih = contain_rect(inner_x, inner_y, inner_w, inner_h, ar)
    box = (ix + iw * fx, iy + ih * fy, iw * fw, ih * fh)
    rect(c.slide, box[0], box[1], box[2], box[3], fill=None,
         line=SALAT if dark else GREEN_DARK, line_w=FOCUS_LINE)
    c.ink(box[0], box[1], box[2], box[3], kind='decor', group=group, weight=0.3)

    # 3) увеличенный фрагмент: та же картинка, обрезанная по области интереса
    col_x = x + shot_w + GAP
    zoom_h = min(ZOOM_H, h)
    zoom = rect(c.slide, col_x, y, col_w, zoom_h, fill=None if dark else WHITE,
                line=line_color, line_w=1)
    c.ink(col_x, y, col_w, zoom_h, kind='image', group=group)
    if path is not None:
        pic = c.slide.shapes.add_picture(str(path), px(col_x), px(y), px(col_w), px(zoom_h))
        # Обрезка средствами самого pptx: файл не режем, картинка остаётся одна.
        pic.crop_left, pic.crop_right = fx, max(0.0, 1.0 - fx - fw)
        pic.crop_top, pic.crop_bottom = fy, max(0.0, 1.0 - fy - fh)

    # 4) число и подпись
    cursor = y + zoom_h + VALUE_GAP
    value = block.get("value")
    if value:
        role = value_role(block, w)
        value_h = TYPE[role]["size"] * TYPE[role]["lh"] * LINE_BASE
        text_block(c.slide, value, role, col_x, cursor, col_w, value_h + 4,
                   color=SALAT if dark else GREEN_DARK)
        c.ink(col_x, cursor, text_line_width(value, role), value_h,
              kind='text', group=group)
        c.sizes.append(TYPE[role]["size"])
        c.count_accent(SALAT if dark else GREEN_DARK, TYPE[role]["size"])
        cursor += value_h + VALUE_GAP

    caption = block.get("caption")
    if caption:
        cap_h = measure(caption, CAPTION_ROLE, col_w)
        text_block(c.slide, caption, CAPTION_ROLE, col_x, cursor, col_w, cap_h + 4,
                   color=muted)
        c.ink(col_x, cursor, col_w, cap_h, kind='text', group=group)
        c.sizes.append(TYPE[CAPTION_ROLE]["size"])
