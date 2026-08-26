"""
ДИНАЛ · геометрия слайда — ЕДИНСТВЕННЫЙ источник координат (CC-12 Ф1).

Зачем отдельный модуль. Раньше геометрия была ПОБОЧНЫМ ЭФФЕКТОМ рисования: `render`
считал y на ходу, а проверки смотрели на то, что успело осесть в `Canvas.boxes`. Пока
раскладка была одним вертикальным потоком, это сходилось. Со свободными зонами так жить
нельзя: рисование и проверки начали бы считать координаты каждый по-своему, и в момент
расхождения было бы не понять, кто прав.

Поэтому: здесь считается ВСЯ геометрия (зоны + прямоугольник каждого блока), а рисование
(`render.py`), проверки (`Canvas`), дек-предупреждения и ремонт читают ОДИН и тот же
результат `resolve_layout()`. Модуль намеренно не знает про python-pptx — только числа и
замер шрифтом (Pillow через `brand.measure`).

Фаза 1: единственный архетип — `flow` (сегодняшний одноколоночный поток), поэтому числа
обязаны совпадать с прежними ПОБИТНО (гейт: geometry-дамп trakt/sampler, diff = 0).
Архетипы и слоты приходят в Фазе 2 — здесь для них уже готова форма (`Zone.slot/layer`).
"""
from collections import namedtuple

from .brand import (
    COLUMNS, CompositionError, GUTTER, MARGIN, SLIDE_H, SLIDE_W, TYPE, LINE_BASE,
    accent_segments, chrome_rects, measure, measure_rich, split_words, text_line_width,
)

# --------------------------------------------------------------- ритм и отступы
# Межпараграфный и пошаговый ритм (px). Живут здесь, потому что участвуют в ЗАМЕРЕ,
# а не в рисовании: высота блока обязана считаться одинаково для рендера и проверок.
PARA_GAP = 10
STEP_ROW_GAP = 32
CARD_PAD = 24

# shot (CC-06) — рамка-пруф под приложенный скриншот.
SHOT_PAD = 16
# Скругление подложки скриншота: чужой интерфейс лежит НА карточке, а не вклеен встык
# (замечание владельца по CC-20). Величина живёт здесь, потому что её берёт и CSS-токен.
SHOT_RADIUS = 10
SHOT_DEFAULT_H = 320
SHOT_CAPTION_GAP = 8
# Right-зона: рамка НЕ во всю рабочую высоту (стена 35% чернил валит воздух на любом
# живом слайде), а ~60% по центру — как в эталоне sell-04. Калибровано на primary CC-06.
SHOT_RIGHT_DEFAULT_H = 360
# Ниже этого рамка перестаёт читаться как пруф и превращается в полоску.
SHOT_MIN_H = 150
# УЛИКА (CC-22). Скриншот на слайде доказывает, что цифры настоящие, — читать его не нужно
# и не предполагается: важное уже вынесено в типографику слайда. Поэтому у рамки не «как
# можно больше высоты», а умеренная ДОЛЯ ШИРИНЫ холста. Значение снято с эталона Claude
# Design (44% ширины страницы); мы держим 42% — у нас поля уже.
#
# Старый рендер эту величину не использует: он живёт на SHOT_DEFAULT_H и уйдёт вместе с ним.
SHOT_EVIDENCE_W = round(SLIDE_W * 0.42)

# KPI-ряд (CC-10): колонка = ширина СВОЕЙ цифры одной строкой (мин. KPI_MIN_COL).
KPI_LABEL_GAP = 10
KPI_COL_GUTTER = 48
# Ф3: остаток ряда уходит в ЗАЗОРЫ (до этого потолка). Две цифры с фиксированным зазором
# 48px слипались в левой трети слайда, оставляя треть холста пустой, — в ручном ряду B
# цифры разнесены. Потолок нужен, чтобы пара коротких чисел не разъехалась по углам.
KPI_COL_GUTTER_MAX = 96
KPI_MIN_COL = 150
# Ф3: подпись тоже имеет право на ширину. Цель — уместить метку в ДВЕ строки
# (`/2` + запас на неровный разрыв): в ручном ряду B колонка «95 / сделок закрыты
# преждевременно» шире своей цифры втрое — ширину там держит подпись, а не число.
KPI_LABEL_LINES = 2
KPI_LABEL_SLACK = 1.15

# Волосяная линия-разделитель (Ф3): толщина строго 1px — это отбивка, не полоса-акцент
# (`rule`). Salat-полоса кричит, волосяная линия молчит и просто делит смысл.
HAIRLINE_H = 1.0

# Кнопка-плашка (Ф3). Паддинги из ручного ряда B (30x72 в 1920 -> 20x48 в нашем холсте).
CTA_ROLE = "lead"
CTA_PAD_X = 48
CTA_PAD_Y = 20
# Запас на расхождение замера с реальным движком набора: без него надпись, ровно равная
# внутренней ширине плашки, срывается на вторую строку и обрезается по высоте кнопки.
CTA_SAFETY = 6

# Знак-паттерн (CC-10): бледный фирменный знак в правом-нижнем углу, частично на вылет.
MARK_WIDTH = 430
MARK_AR = 451 / 589  # пропорции знака святы (брендбук)
# Ф3: у знака ДВА режима. `bleed` — крупный, в обрез (титул: знак работает фоном-текстурой).
# `corner` — небольшой, целиком в поле (слайд-раздел: знак ставит точку, а не заливает угол).
MARK_CORNER_WIDTH = 140
MARK_CORNER_INSET = 80

# labeled-строки (fields) — закон близости: метка липнет к своему тексту, разные поля
# разведены крупным воздухом; остаток высоты зоны растягивает межполевые интервалы.
FIELD_LABEL_GAP = 6
FIELD_ROW_GAP = 28
FIELD_TEXT_ROLE = "body"
FIELD_STRETCH_CAP = 72

# --------------------------------------------------------------------- структуры

# Зона — прямоугольник со своим якорем и слоем. Фаза 1: у слайда ровно одна зона `main`.
Zone = namedtuple("Zone", "slot x y w h layer anchor")

# Item — блок спеки с посчитанной геометрией. `declared` = объявленный бокс (по нему
# считается containment), `extra` — параметры укладки, зависящие от зоны (растяжка fields).
Item = namedtuple("Item", "block x y w h zone kind extra")


def work_rect():
    """Рабочая зона слайда — внутри полей."""
    return MARGIN, MARGIN, SLIDE_W - 2 * MARGIN, SLIDE_H - 2 * MARGIN


def nav_number_of(text, max_len=3):
    """Навигационный номер раздела: «01», «02 Отказы», «03 Тонус» -> «01»/«02»/«03».

    Отличать номер от денежной суммы («12 992 031 ₽») нужно по остатку строки: у раздела
    за номером идёт НАЗВАНИЕ, у суммы — продолжение числа. Без этого слайд-доказательство
    притворяется отбивкой и получает меловой фон (поймано живым прогоном CC-23в).

    Живёт здесь, а не в пайплайне: это распознавание ФОРМЫ слайда, и оно нужно и выбору
    архетипа, и ритму фонов — одно понятие на оба.
    """
    text = (text or "").strip()
    parts = text.split()
    if not parts:
        return None
    lead = parts[0].rstrip(".")
    if not lead.isdigit() or len(lead) > max_len:
        return None
    if any(ch.isdigit() for ch in " ".join(parts[1:])):
        return None
    return lead


def zone_grid(zone_w):
    """Локальная 12-колоночная сетка ВНУТРИ зоны. Для зоны шириной с рабочую область
    числа тождественны глобальной сетке `brand.col()` — это и держит гейт побитности."""
    return (zone_w - (COLUMNS - 1) * GUTTER) / COLUMNS


def block_xw(block, zone):
    """Прямоугольник блока по горизонтали: col/span ЛОКАЛЬНЫ к зоне."""
    col_i = block.get("col", 0)
    span = block.get("span", COLUMNS - col_i)
    local_col_w = zone_grid(zone.w)
    x = zone.x + col_i * (local_col_w + GUTTER)
    w = span * local_col_w + (span - 1) * GUTTER
    return x, w


def as_paras(content):
    return content if isinstance(content, (list, tuple)) else [content]


def measure_paras(paras, role, w):
    """Высота блока из нескольких абзацев: сумма замеров + межпараграфный ритм."""
    if not paras:
        return 0.0
    return sum(measure(p, role, w) for p in paras) + PARA_GAP * (len(paras) - 1)


def steps_geometry(x, w):
    """Геометрия шага ОТНОСИТЕЛЬНО бокса блока: узкая колонка номера слева, текст с
    отступом в 2 локальные колонки. Раньше считалось от абсолютных полей слайда — в
    зоне уже 487px такой шаг ломался и в замере, и в отрисовке."""
    local_col_w = zone_grid(w)
    text_x = x + 2 * (local_col_w + GUTTER)
    text_w = (COLUMNS - 4) * local_col_w + (COLUMNS - 5) * GUTTER
    num_w = min(150, 2 * local_col_w + GUTTER)
    return text_x, text_w, num_w


# Полосы (CC-30). Строка: подпись слева, дорожка полосы, величина справа. Величины
# живут здесь, потому что участвуют в ЗАМЕРЕ: высота блока обязана считаться одинаково
# для проверок и для вёрстки.
BARS_ROW_H = 46            # высота дорожки: полоса читается как объект, а не как линия
BARS_ROW_GAP = 24          # воздух между строками
BARS_LABEL_W = 260         # колонка подписи слева
BARS_VALUE_W = 120         # колонка величины справа — она всегда у своей полосы
BARS_GAP = 24              # зазор между колонками
BARS_RADIUS = 6
BARS_LABEL_ROLE = "small"
BARS_VALUE_ROLE = "body"
# Больше семи строк не читают, а пересчитывают: это уже таблица.
BARS_MAX_ROWS = 7


def bars_geometry(w):
    """Ширины трёх колонок строки: подпись, дорожка, величина.

    Узкая зона сжимает подпись и величину пропорционально, но не бесконечно: ниже
    минимума текст в них перестаёт помещаться в строку, и блок обязан честно не влезть.
    """
    label_w = min(BARS_LABEL_W, max(120.0, w * 0.28))
    value_w = min(BARS_VALUE_W, max(70.0, w * 0.12))
    track_w = w - label_w - value_w - 2 * BARS_GAP
    return label_w, track_w, value_w


def bars_shares(block):
    """Доли полос по числам АВТОРА: (item, доля 0..1) для каждой строки.

    Долю считает движок, а не композитор: объявленная доля — это способ нарисовать
    картинку мимо чисел, и проверить её нечем. Числа берутся из `value` как они
    написаны, разряды и валюта отбрасываются.
    """
    values = [_bars_value(item.get("value", "")) for item in block.get("items", [])]
    top = max([v for v in values if v is not None], default=None)
    if not top:
        return [(item, 0.0) for item in block.get("items", [])]
    return [(item, (v / top) if v else 0.0)
            for item, v in zip(block.get("items", []), values)]


def _bars_value(text):
    """Величина строки в её АВТОРСКОМ написании.

    Просто «первое число» не годится: сотрудник пишет «70%=2 810 945 руб», и первым там
    стоит доля, а величина — то, что после равенства. Поэтому порядок такой:

      1) есть «=» — берём число справа от него («70%=2 810 945 руб» -> 2 810 945);
      2) иначе — первое число, за которым НЕ стоит процент («−9 доверия» -> 9);
      3) иначе — первое число вообще («40%» -> 40, ряд из одних процентов законен).

    Разряды пишут и пробелом, и узкой шпацией — снимаем оба.
    """
    import re
    cleaned = re.sub(r"[\s  ]", "", str(text))
    NUMBER = r"-?\d+(?:[.,]\d+)?"

    # Числа берём ЦЕЛИКОМ: без границы справа «40%» распадается на «4» и остаток,
    # и доля полосы считается по числу, которого в тексте нет.
    found = [(m.group(), cleaned[m.end():m.end() + 1])
             for m in re.finditer(NUMBER + r"(?![\d.,])", cleaned)]
    right_of_equals = re.search(r"=\s*(" + NUMBER + r")(?![\d.,])", cleaned)
    candidates = ([right_of_equals.group(1)] if right_of_equals
                  else [value for value, tail in found if tail != "%"]
                  or [value for value, _tail in found])
    if not candidates:
        return None
    try:
        return abs(float(candidates[0].replace(",", ".")))
    except ValueError:
        return None


def bars_accent_index(block):
    """Какая строка выделяется акцентом.

    Композитор вправе назвать её сам (`accent`) — это смысловое решение. Не назвал —
    выделяется наибольшая величина: у слайда одна мысль, и «выделить всё» равносильно
    «не выделить ничего».
    """
    items = block.get("items", [])
    for i, item in enumerate(items):
        if item.get("accent"):
            return i
    shares = [share for _item, share in bars_shares(block)]
    return shares.index(max(shares)) if shares and max(shares) > 0 else None


# Подпись презентации в подвале (CC-36): сколько места оставить под номер страницы
# справа от неё. Номер занимает «01 / 25» — пять знаков `small` плюс воздух.
DECK_TITLE_GAP = 90

# Таблица (CC-30). Величины участвуют в ЗАМЕРЕ, поэтому живут здесь.
TABLE_ROW_PAD = 14         # воздух над и под строкой: строки читаются, а не слипаются
TABLE_COL_GAP = 32
TABLE_RULE_H = 1.0         # волосяная черта между строками
TABLE_HEAD_ROLE = "eyebrow"
TABLE_CELL_ROLE = "body"
TABLE_TOTAL_ROLE = "lead"  # итог набирается крупнее: ради него таблицу и читают
# Последняя колонка — величина: пятая часть строки. Столбик сумм читают сверху вниз,
# и одинаковая доля держит его выровненным на любой ширине.
TABLE_VALUE_SHARE = 0.2


def table_shares(block):
    """ДОЛИ колонок: последняя — под величину, остальные делят остаток поровну.

    Доли, а не пиксели: ширина строки меняется не только зоной, но и выемкой под знак
    (`fit_logo_notch` двигает блок вправо). Колонки в пикселях этого сдвига не знали, и
    таблица честно вылезала за поле — поймано на смете КП. Браузер считает от реальной
    ширины строки, замер — от ширины зоны; расхождение остаётся тем же, что у прочих
    блоков, а не превращается в переполнение.
    """
    count = max((len(row.get("cells", [])) for row in block.get("rows", [])), default=2)
    if count <= 1:
        return [1.0]
    value_share = TABLE_VALUE_SHARE
    return [(1.0 - value_share) / (count - 1)] * (count - 1) + [value_share]


def table_columns(block, w):
    """Ширины колонок в px для ЗАМЕРА: доли, умноженные на ширину за вычетом зазоров."""
    shares = table_shares(block)
    inner = max(0.0, w - TABLE_COL_GAP * (len(shares) - 1))
    return [inner * share for share in shares]


def table_row_role(row):
    """Ступень строки: итог крупнее обычной позиции."""
    return TABLE_TOTAL_ROLE if row.get("total") else TABLE_CELL_ROLE


# Расход из потолка (CC-30).
PROGRESS_BAR_H = 28
PROGRESS_GAP = 16          # воздух между строкой чисел, полосой и пояснением
PROGRESS_RADIUS = 6
PROGRESS_LABEL_ROLE = "small"
# Израсходованное — то, ради чего блок: это цифра-герой слайда, а не ещё один
# подзаголовок. На одном кегле с заголовком слайд получал две точки входа и честно
# падал на проверке иерархии.
PROGRESS_VALUE_ROLE = "display"
PROGRESS_CAP_ROLE = "lead"     # потолок тише: он рамка, а не событие
PROGRESS_NOTE_ROLE = "small"


def progress_share(block):
    """Доля израсходованного от потолка (0..1) по числам автора.

    Считает движок: объявленный процент — это способ нарисовать полосу мимо чисел.
    Больше потолка не бывает — перерасход показывается полной полосой, а разницу
    читатель видит в самих числах.
    """
    value = _bars_value(block.get("value", ""))
    cap = _bars_value(block.get("cap", ""))
    if not value or not cap:
        return 0.0
    return max(0.0, min(1.0, value / cap))


# Ступени кегля KPI-ряда от крупной к мелкой. Ряд обязан поместиться целиком: цифра,
# у которой «млн ₽» уехало на вторую строку, — не цифра, а мусор.
KPI_ROLES = ("kpi", "kpi-sm", "kpi-xs")


def kpi_role(block, w=None):
    """Ступень кегля, при которой ряд помещается в отведённую ширину.

    Крупная ступень — всегда предпочтительна: цифры и должны быть героями слайда.
    Мельче спускаемся, только если иначе ряд не влезает, и никогда не режем содержимое —
    решение целиком в типографике движка, слова автора неприкосновенны.
    """
    if w is None:
        return KPI_ROLES[0]
    for role in KPI_ROLES:
        cols = kpi_columns(block, w, role=role)
        if sum(cols) + KPI_COL_GUTTER * (len(cols) - 1) <= w:
            return role
    return KPI_ROLES[-1]


def kpi_gutter(block, w=None):
    """Зазор между колонками KPI: базовый + свободный остаток ряда, но не больше потолка."""
    if w is None:
        return KPI_COL_GUTTER
    cols = kpi_columns(block, w)
    if len(cols) < 2:
        return KPI_COL_GUTTER
    free = w - sum(cols) - KPI_COL_GUTTER * (len(cols) - 1)
    if free <= 0:
        return KPI_COL_GUTTER
    return min(KPI_COL_GUTTER_MAX, KPI_COL_GUTTER + free / (len(cols) - 1))


def kpi_columns(block, w=None, role=None):
    """Ширины колонок KPI-ряда.

    База — своя цифра одной строкой (не уже KPI_MIN_COL). Ф3: СВОБОДНЫЙ ОСТАТОК ряда
    раздаётся колонкам, чьим подписям тесно, — пропорционально нехватке. Раньше ширину
    диктовала только цифра, и короткое число с длинной подписью («95 / сделок закрыты
    преждевременно») дробило метку на четыре строки рядом с полупустым рядом.

    Раздача идёт ТОЛЬКО из остатка, поэтому ряд не может стать шире блока — расширение
    подписей физически не способно превратиться в переполнение.
    """
    role = role or kpi_role(block, w)
    base = [max(text_line_width(item["value"], role), KPI_MIN_COL) for item in block["items"]]
    if w is None:
        return base
    free = w - sum(base) - KPI_COL_GUTTER * (len(base) - 1)
    if free <= 0:
        return base
    want = [min(text_line_width(item["label"], "small") / KPI_LABEL_LINES * KPI_LABEL_SLACK, w)
            for item in block["items"]]
    need = [max(0.0, want_i - base_i) for want_i, base_i in zip(want, base)]
    total_need = sum(need)
    if total_need <= 0:
        return base
    share = min(1.0, free / total_need)
    return [b + n * share for b, n in zip(base, need)]


def image_aspect(source, photos_dir=None):
    """Пропорция картинки (ширина/высота) или None, если файл недоступен.

    Геометрия рамки-пруфа обязана знать форму того, что в неё кладут: реальные скриншоты
    ДИНАЛа широкие (медиана 1.86, встречаются и 3:1), а зоны спроектированы почти
    квадратными. Вписывание `contain` в такую зону оставляло до 60% рамки белым полем —
    картинка выглядела крошечной не из-за размера зоны, а из-за её формы.
    """
    if not source:
        return None
    from pathlib import Path as _Path
    path = _Path(photos_dir or _PHOTOS_DIR[0]) / _Path(source).name
    if not path.is_file():
        return None
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
        return w / h if h else None
    except Exception:  # noqa: BLE001 — битый файл не должен ронять раскладку
        return None


# Каталог фото для замера пропорций. Задаётся рендером на время сборки: геометрия
# считается до отрисовки, а путь к скринам знает только вызывающий.
_PHOTOS_DIR = ["."]


def set_photos_dir(path):
    _PHOTOS_DIR[0] = path or "."


def shot_frame_h(block, w, zone_h=None, photos_dir=None):
    """Высота РАМКИ под скриншот: по пропорции самого скриншота, но не выше зоны.

    Рамка перестаёт быть коробкой фиксированной формы и становится оправой по размеру
    картины. Скриншота нет (или он ещё не скачан) — работает прежняя явная высота.
    """
    explicit = block.get("height")
    ar = image_aspect(block.get("source"), photos_dir)
    if ar is None:
        return float(explicit if explicit is not None else SHOT_DEFAULT_H)
    inner = w - 2 * SHOT_PAD
    h = inner / ar + 2 * SHOT_PAD
    cap = zone_h if zone_h is not None else float(explicit or SHOT_DEFAULT_H) * 2
    return max(SHOT_MIN_H, min(h, cap))


def shot_caption_h(block, w):
    """Высота подписи ПОД рамкой-пруфом (0, если подписи нет)."""
    caption = block.get("caption")
    return measure(caption, "small", w) + SHOT_CAPTION_GAP if caption else 0.0


def cta_width(block, w):
    """Ширина плашки-кнопки: по своему тексту, но не шире отведённого места. Кнопка —
    это объект, а не абзац: она обязана обнимать надпись, а не тянуться на всю колонку."""
    return min(w, text_line_width(block["text"], CTA_ROLE) + 2 * CTA_PAD_X + CTA_SAFETY)


def role_of(block):
    """Ступень типошкалы блока. Роли назначает ФОРМА (`pipeline/form.assign_roles`) —
    ни композитор, ни пересборка их не присылают.

    Отсутствие роли значит одно: спека дошла до замера, минуя форму. Раньше это был голый
    `KeyError` из середины замера — на живой колоде он рушил всю сборку после оплаченного
    планирования (CC-26). Ошибка дизайн-кода — это `CompositionError`: слайд уходит на
    ретрай, колода живёт.
    """
    role = block.get("role")
    if role is None:
        raise CompositionError(
            f'блок «{block.get("type")}» без ступени кегля (role): спека не прошла форму движка'
        )
    if role not in TYPE:
        raise CompositionError(
            f'блок «{block.get("type")}»: неизвестная ступень кегля «{role}»'
        )
    return role


def measure_block(block, w):
    """Высота блока при ЗАДАННОЙ ширине (px). Ширину даёт зона — блок её не выдумывает."""
    t = block["type"]
    if t == "callout":                      # CC-18: скриншот с выноской на число
        from .callout import callout_height
        return callout_height(block, w, _PHOTOS_DIR[0])

    if t == "eyebrow":
        return measure(block["text"], "eyebrow", w)
    if t == "heading":
        segments = accent_segments(block["text"], block.get("accent"))
        if segments is not None:
            return measure_rich(segments, role_of(block), w)
        return measure(block["text"], role_of(block), w)
    if t == "number":
        return measure(block["text"], role_of(block), w)
    if t == "text":
        return measure_paras(as_paras(block["content"]), role_of(block), w)
    if t == "list":
        lines = [f"—  {it}" for it in block["items"]]
        return measure_paras(lines, role_of(block), w)
    if t == "card":
        role = block.get("role", "small")
        inner = measure_paras(block["paras"], role, w - 2 * CARD_PAD)
        return inner + 2 * CARD_PAD
    if t == "rule":
        return 6.0
    if t == "steps":
        _text_x, text_w, num_w = steps_geometry(0, w)
        total = 0.0
        for item in block["items"]:
            th = measure(item["text"], "h3", text_w)
            nh = measure(item["num"], "h1", num_w)
            total += max(th, nh, 56) + STEP_ROW_GAP
        return total
    if t == "bars":
        label_w, _track_w, value_w = bars_geometry(w)
        total = 0.0
        for item in block["items"]:
            label_h = measure(item["label"], BARS_LABEL_ROLE, label_w)
            value_h = measure(item["value"], BARS_VALUE_ROLE, value_w)
            total += max(BARS_ROW_H, label_h, value_h) + BARS_ROW_GAP
        return total - BARS_ROW_GAP if block["items"] else 0.0
    if t == "table":
        widths = table_columns(block, w)
        total = 0.0
        if block.get("head"):
            total += max(measure(h, TABLE_HEAD_ROLE, cw)
                         for h, cw in zip(block["head"], widths)) + TABLE_ROW_PAD + TABLE_RULE_H
        for row in block.get("rows", []):
            role = table_row_role(row)
            cells = row.get("cells", [])
            total += max([measure(c, role, cw) for c, cw in zip(cells, widths)] or [0.0])
            total += 2 * TABLE_ROW_PAD + TABLE_RULE_H
        return total
    if t == "progress":
        total = 0.0
        if block.get("label"):
            total += measure(block["label"], PROGRESS_LABEL_ROLE, w) + PROGRESS_GAP
        numbers = f'{block.get("value", "")} / {block.get("cap", "")}'
        total += measure(numbers, PROGRESS_VALUE_ROLE, w) + PROGRESS_GAP
        total += PROGRESS_BAR_H
        if block.get("note"):
            total += PROGRESS_GAP + measure(block["note"], PROGRESS_NOTE_ROLE, w)
        return total
    if t == "fields":
        total = 0.0
        for item in block["items"]:
            total += (measure(item["label"], "eyebrow", w) + FIELD_LABEL_GAP
                      + measure(item["text"], FIELD_TEXT_ROLE, w) + FIELD_ROW_GAP)
        return total - FIELD_ROW_GAP if block["items"] else 0.0
    if t == "image":
        # image в потоке (region flow / отсутствует, без bleed) — высота задаётся явно.
        return float(block.get("height", 240))
    if t == "shot":
        # Рамка-пруф: высота по ПРОПОРЦИИ скриншота (Ф5) — оправа по размеру картины,
        # а не коробка постоянной формы. Ф3: подпись переехала НАРУЖУ (под рамку) и
        # добавляет высоту — внутри рамки она отъедала место у самого скриншота.
        return shot_frame_h(block, w) + shot_caption_h(block, w)
    if t == "hairline":
        return HAIRLINE_H
    if t == "cta":
        # Высота меряется по ВНУТРЕННЕЙ ширине САМОЙ плашки, а не по ширине блока: иначе
        # надпись считается однострочной по всей колонке, а рисуется в узкой кнопке.
        return measure(block["text"], CTA_ROLE, cta_width(block, w) - 2 * CTA_PAD_X) \
            + 2 * CTA_PAD_Y
    if t == "kpi_row":
        role = kpi_role(block, w)
        widths = kpi_columns(block, w, role=role)
        kpi_h = TYPE[role]["size"] * TYPE[role]["lh"] * LINE_BASE
        label_h = max(measure(item["label"], "small", cw)
                      for item, cw in zip(block["items"], widths))
        return kpi_h + KPI_LABEL_GAP + label_h
    raise ValueError(f"неизвестный тип блока: {t!r}")


# ------------------------------------------------------------- вне потока (легаси)

def is_out_of_flow(block):
    """Блоки, которые НЕ участвуют в вертикальном стеке: фото на вылет и рамка-пруф
    в правой зоне. Это готовый прецедент absolute — в Фазе 2 они станут слотами
    архетипов, здесь их геометрия просто переезжает в один источник."""
    if block["type"] == "image":
        return bool(block.get("bleed")) or block.get("region") in ("right", "full")
    return block["type"] == "shot" and block.get("region") == "right"


def out_of_flow_rect(block):
    """Прямоугольник вне-потокового блока (те же числа, что рисовал render до Ф1)."""
    if block["type"] == "shot":
        # Рамка-пруф в правой зоне ВНУТРИ полей: слева остаётся текстовая колонка.
        local_col_w = zone_grid(SLIDE_W - 2 * MARGIN)
        ci = block.get("col", 6)
        x = MARGIN + ci * (local_col_w + GUTTER)
        w = SLIDE_W - MARGIN - x
        # h — высота ВСЕГО юнита (рамка + подпись под ней): по нему центрируется зона,
        # иначе подпись, выехавшая наружу в Ф3, сдвигала бы оптический центр вниз.
        # Ф5: высота рамки — по пропорции скриншота и здесь тоже. Прежние фиксированные
        # 360 px делали из широкого дашборда полоску в белом поле. Потолок считается ЗА
        # ВЫЧЕТОМ подписи: иначе вертикальная картинка (бывают и такие) распирает юнит
        # выше рабочей области и слайд вылетает за верхнее поле.
        cap_h = shot_caption_h(block, w)
        h = shot_frame_h(block, w, zone_h=SLIDE_H - 2 * MARGIN - cap_h) + cap_h
        y = MARGIN + (SLIDE_H - 2 * MARGIN - h) / 2
        return x, y, w, h
    # image: full — весь холст, right (или bleed без региона) — правая зона до края.
    region = block.get("region")
    if region == "full":
        return 0.0, 0.0, float(SLIDE_W), float(SLIDE_H)
    col_i = block.get("col", 7)
    local_col_w = zone_grid(SLIDE_W - 2 * MARGIN)
    x = MARGIN + col_i * (local_col_w + GUTTER)
    return x, 0.0, float(SLIDE_W - x), float(SLIDE_H)


# ------------------------------------------------------------------ зоны и раскладка

# ===================================================================== архетипы
# Геометрия зон в АБСОЛЮТНЫХ px пространства 1280x720. Реестр — источник поведения;
# композитор ни одной координаты не видит и выразить не может: в контракте только имя
# архетипа и имя слота. Числа взяты из ручного ряда B (.scratch/html-spike) — того
# самого, до уровня которого мы обязаны дотянуться авто-раскладкой.
#
# Слои: surface (плита) < backdrop (глиф-подложка) < content (блоки спеки) < chrome
# (лого/номер/знак). Блок спеки ВСЕГДА content — пометить свой текст подложкой нельзя.
_W, _H = SLIDE_W, SLIDE_H

ARCHETYPES = {
    # сегодняшний одноколоночный поток — дно любой деградации
    "flow": {
        "slots": [("main", (MARGIN, MARGIN, _W - 2 * MARGIN, _H - 2 * MARGIN), "content")],
        "anchor": None,  # берётся из slide.anchor
    },
    # асимметричный герой: широкий заголовок, узкое тело, знак в обрез (S1 спайка).
    # Ф3-калибровка на ручном ряду B: ширина 900 -> 1000 (в 900 титульный display уходил
    # в ТРИ строки вместо двух и стек не влезал), низ зоны опущен до верха служебного слоя
    # (144+474 = 618 = CHROME logo.y): «узкое тело» задаёт композитор через span, а не
    # обрезанная зона.
    "hero": {
        "slots": [("main", (MARGIN, 144, 1000, 474), "content")],
        "anchor": "top",
    },
    # текст / медиа напротив (S3 спайка без плиты)
    "split": {
        "slots": [("main", (MARGIN, MARGIN, 487, _H - 2 * MARGIN), "content"),
                  ("aside", (655, 120, 553, 480), "content")],
        "anchor": "center",
    },
    # split + плита в обрез под одной половиной (S3 спайка)
    "panel": {
        "slots": [("plate", (0, 0, 548, _H), "surface"),
                  ("main", (MARGIN, MARGIN, 404, _H - 2 * MARGIN), "content"),
                  ("aside", (600, 120, 608, 480), "content")],
        "anchor": "center",
    },
    # три полосы: заголовок / ряд цифр / подвал с волосяной линией (S2/S4 спайка).
    # Ф3: подвал 595/53 -> 544/104. В ручном ряду B его отбивает ВОЛОСЯНАЯ ЛИНИЯ, а в
    # 53px помещался только сам текст вывода: ни линии, ни второй строки вывода (реальный
    # вывод на 100+ знаков в две строки не влезал и упирался в нижнее поле).
    "kpi-band": {
        "slots": [("head", (MARGIN, 113, _W - 2 * MARGIN, 155), "content"),
                  ("kpi", (MARGIN, 313, _W - 2 * MARGIN, 180), "content"),
                  ("foot", (MARGIN, 544, _W - 2 * MARGIN, 104), "content")],
        "anchor": "top",
    },
    # гигантский бледный глиф-подложка + контент, прижатый к низу (S5 спайка).
    # Ф3: 250/330 -> 200/380 (низ 580 сохранён — это он держит воздух под контентом).
    # Стек «число + полоса + заголовок + лид» занимает 363px: в 330 он не помещался,
    # и якорь `bottom` выдавливал бы его за верх слота.
    "backdrop-number": {
        "slots": [("glyph", (726, -27, 634, 546), "backdrop"),
                  ("main", (MARGIN, 200, 640, 380), "content"),
                  # ПЕРЕЧЕНЬ ТЕМ ГЛАВЫ (CC-36): у раздела появляется правая колонка, в
                  # которой видно, что внутри. Приём подсмотрен в чужой системе, где
                  # раздел несёт номер, мысль и список тем — зритель понимает структуру
                  # главы сразу, а не через три слайда. Колонка лежит ПОВЕРХ бледного
                  # глифа: он подложка и читать текст на нём не мешает.
                  ("agenda", (760, 200, 448, 380), "content")],
        "anchor": "bottom",
    },
    # ДОСКА: заголовок узкой полосой сверху, широкий скриншот во всю ширину под ним.
    # Медиана пропорций реальных скринов — 1.86, то есть почти все они широкие: в боковой
    # зоне (1.20) такая картинка вырождается в полоску среди белого поля, а во всю ширину
    # читается целиком. Это не «ещё один макет», а единственная форма, в которой широкий
    # пруф вообще виден.
    "board": {
        "slots": [("head", (MARGIN, 88, _W - 2 * MARGIN, 150), "content"),
                  ("media", (MARGIN, 268, _W - 2 * MARGIN, 380), "content")],
        "anchor": "top",
    },
    # цифра-герой во весь слайд + подпись
    "full-number": {
        "slots": [("main", (MARGIN, 200, 700, 320), "content"),
                  ("agenda", (820, 200, 388, 320), "content")],
        "anchor": "center",
    },
}

# Слоты, доступные композитору (декоративные зоны сюда НЕ входят — блок в них не кладут).
ARCHETYPE_SLOTS = {
    name: [s[0] for s in cfg["slots"] if s[2] == "content"]
    for name, cfg in ARCHETYPES.items()
}

# НАМЕРЕННОЕ перекрытие. Пары слотов, которым разрешено пересекаться, перечислены ЗДЕСЬ,
# в коде. В спеке нет ни координат, ни поля «это задумано» — значит ключа обхода не
# существует (в отличие от `bleed`, который снимает проверки по декларации из спеки).
# Разрешённая пара обязана быть РАЗНОСЛОЙНОЙ: content x content — всегда дефект.
ALLOWED_OVERLAP = {
    "panel": {("plate", "main"), ("plate", "aside")},
    "backdrop-number": {("glyph", "main"), ("glyph", "agenda")},
}

# Деградация архетипа при переполнении (ремонт, Фаза 4). Дно — всегда `flow`:
# худший исход свободных композиций обязан быть равен сегодняшнему качеству.
ARCHETYPE_FALLBACK = {
    "board": "split",
    "backdrop-number": "full-number",
    "full-number": "flow",
    "panel": "split",
    "split": "flow",
    "kpi-band": "flow",
    "hero": "flow",
    "flow": None,
}

# Закрытый набор долей разделителя split/panel — это дизайн-решение, не ручка.
SPLIT_RATIOS = (40, 45, 50)
SPLIT_GUTTER = 48


def archetype_of(slide):
    """Имя архетипа слайда. Нет поля — сегодняшний поток."""
    name = slide.get("layout") or "flow"
    return name if name in ARCHETYPES else "flow"


def default_slot(archetype):
    """Слот по умолчанию для блока без `slot`."""
    slots = ARCHETYPE_SLOTS[archetype]
    return "main" if "main" in slots else slots[0]


def _apply_ratio(archetype, rect_by_slot, params):
    """Доля разделителя: двигает границу между main и aside (split/panel)."""
    ratio = params.get("ratio")
    if ratio not in SPLIT_RATIOS or archetype not in ("split", "panel"):
        return rect_by_slot
    left_w = (_W - 2 * MARGIN) * ratio / 100.0
    main = rect_by_slot["main"]
    aside = rect_by_slot["aside"]
    rect_by_slot["main"] = (main[0], main[1], left_w, main[3])
    aside_x = MARGIN + left_w + SPLIT_GUTTER
    rect_by_slot["aside"] = (aside_x, aside[1], _W - MARGIN - aside_x, aside[3])
    return rect_by_slot


def _fit_plate(archetype, rect_by_slot):
    """Плита-подложка следует за долей разделителя (Ф3).

    Была константой 548px — и при `ratio: 45` контент вылезал за собственную плиту:
    зона двигалась, декор стоял. Один источник геометрии значит и это тоже — плита
    выводится из положения медиа-зоны, а не живёт отдельным числом."""
    if "plate" not in rect_by_slot:
        return rect_by_slot
    _px, _py, _pw, ph = rect_by_slot["plate"]
    rect_by_slot["plate"] = (0.0, 0.0, rect_by_slot["aside"][0] - SPLIT_GUTTER, ph)
    return rect_by_slot


def _mirror(rect_by_slot):
    """Зеркалит зоны по горизонтали (`params.side: 'left'` меняет стороны местами)."""
    return {slot: (_W - (x + w), y, w, h) for slot, (x, y, w, h) in rect_by_slot.items()}


# Насколько шире становится основная колонка раздела, когда перечня тем нет.
# Правая колонка (CC-36) существует ради перечня; без него сужать раздел незачем —
# крупная цифра в узкой колонке переносится и стек вылезает за слот.
_AGENDA_ARCHETYPES = {"backdrop-number": 736, "full-number": SLIDE_W - 2 * MARGIN}


def _widen_without_agenda(archetype, rect_by_slot, slide):
    """Раздел без перечня тем отдаёт правую колонку основной — как было до CC-36."""
    full = _AGENDA_ARCHETYPES.get(archetype)
    if full is None:
        return rect_by_slot
    has_agenda = any(b.get("slot") == "agenda" for b in slide.get("blocks", []))
    if has_agenda:
        return rect_by_slot
    out = dict(rect_by_slot)
    x, y, _w, h = out["main"]
    out["main"] = (x, y, full, h)
    out.pop("agenda", None)
    return out


def resolve_zones(slide):
    """Зоны слайда: имя архетипа -> прямоугольники слотов. Геометрию разворачивает
    ДВИЖОК из закрытого реестра — композитор координат не касается."""
    archetype = archetype_of(slide)
    cfg = ARCHETYPES[archetype]
    params = slide.get("params") or {}

    rect_by_slot = {slot: rect for slot, rect, _layer in cfg["slots"]}
    rect_by_slot = _widen_without_agenda(archetype, rect_by_slot, slide)
    rect_by_slot = _apply_ratio(archetype, rect_by_slot, params)
    rect_by_slot = _fit_plate(archetype, rect_by_slot)
    if params.get("side") == "left" and archetype in ("split", "panel"):
        rect_by_slot = _mirror(rect_by_slot)

    anchor = cfg["anchor"] or slide.get("anchor", "top")
    zones = {}
    for slot, _rect, layer in cfg["slots"]:
        if slot not in rect_by_slot:
            continue                      # раздел без перечня: правой колонки нет вовсе
        x, y, w, h = rect_by_slot[slot]
        # Якорь слайда управляет только контентными слотами; декор живёт по своим правилам.
        zones[slot] = Zone(slot, x, y, w, h, layer,
                           anchor if layer == "content" else "top")
    return zones


def _stack_items(blocks, zone):
    """Двухпроходная укладка потока ВНУТРИ зоны: меряем, потом ставим стартовый y."""
    if not blocks:
        return []
    # Ширина блока = его место на сетке; исключение — плашка-кнопка: она обнимает свою
    # надпись, и проверки обязаны видеть РЕАЛЬНУЮ плашку, а не колонку во всю зону.
    widths = [cta_width(b, block_xw(b, zone)[1]) if b["type"] == "cta"
              else block_xw(b, zone)[1] for b in blocks]
    heights = [measure_block(b, w) for b, w in zip(blocks, widths)]

    # Ф3: рамка-пруф, положенная в МЕДИА-СЛОТ, занимает его целиком. Дефолтная высота
    # (320px) рассчитана на поток, и в зоне 480px скриншот висел маленьким прямоугольником
    # посреди пустоты — ручной ряд B на том же слайде отдаёт скрину всю зону. В `main`
    # это правило НЕ действует: там рамка во всю высоту превращается в стену чернил.
    if len(blocks) == 1 and zone.slot in ("aside", "media") and blocks[0]["type"] == "shot" \
            and "height" not in blocks[0]:
        # Заполняем зону, но НЕ выше собственной пропорции скриншота: растянутая рамка
        # снова превращается в белое поле вокруг узкой картинки.
        cap = shot_frame_h(blocks[0], widths[0], zone_h=zone.h) \
            + shot_caption_h(blocks[0], widths[0])
        heights[0] = min(zone.h, cap)
    gaps = [b.get("gap", 0) for b in blocks]
    stack_h = sum(heights) + sum(gaps[:-1])

    # Вертикальное распределение (CC-09): свободный остаток зоны уходит в интервалы
    # МЕЖДУ полями последнего fields-блока — служебные поля растягиваются вниз, а не
    # висят под заголовком плотной колонной.
    extra_field_gap = 0.0
    fields_i = next((i for i in range(len(blocks) - 1, -1, -1)
                     if blocks[i]["type"] == "fields"), None)
    if fields_i is not None:
        n_stretch = len(blocks[fields_i]["items"]) - 1
        leftover = zone.h - stack_h
        if n_stretch > 0 and leftover > 0:
            extra_field_gap = min(FIELD_STRETCH_CAP, leftover / n_stretch)
            heights[fields_i] += extra_field_gap * n_stretch
            stack_h += extra_field_gap * n_stretch

    if zone.anchor == "center":
        # НЕ клампим к границе зоны: перегруженный центр обязан вылезти и упасть на
        # проверке границ, а не молча срезаться сверху.
        y = zone.y + (zone.h - stack_h) / 2
    elif zone.anchor == "bottom":
        # Прижать к низу зоны (слайд-раздел: контент стоит на «полу», а не висит).
        # Ф2 объявил `bottom` в контракте и в реестре, но укладка о нём не знала и молча
        # клала контент от верха — архетип backdrop-number держался на совпадении.
        y = zone.y + zone.h - stack_h
    else:
        y = zone.y

    items = []
    for i, (block, w, h, gap) in enumerate(zip(blocks, widths, heights, gaps)):
        x = block_xw(block, zone)[0]
        extra = extra_field_gap if i == fields_i else 0.0
        items.append(Item(block, x, y, w, h, zone, "flow", extra))
        y += h + gap
    return items


def _rects_overlap(a, b, tolerance=0.0):
    """Пересекаются ли прямоугольники больше, чем на допуск (по обеим осям)."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return (min(ax + aw, bx + bw) - max(ax, bx) > tolerance
            and min(ay + ah, by + bh) - max(ay, by) > tolerance)


def overlap_allowed(archetype, slot_a, slot_b):
    """Разрешено ли ЭТИМ двум слотам пересекаться. Источник истины — таблица в коде;
    в спеке нет ни координат, ни признака «намеренно», поэтому подделать нельзя."""
    allowed = ALLOWED_OVERLAP.get(archetype, set())
    return (slot_a, slot_b) in allowed or (slot_b, slot_a) in allowed


_TEXT_ROLE_OF = {"eyebrow": "eyebrow", "heading": None, "number": None,
                 "text": None, "list": None}


def _text_role(block):
    """Роль типошкалы, которой набран блок (None — блок не текстовый)."""
    t = block.get("type")
    if t == "eyebrow":
        return "eyebrow"
    if t in ("heading", "number", "text", "list"):
        return block.get("role")
    return None


def _longest_words(block):
    """Самые длинные слова блока — кандидаты не влезть в колонку."""
    texts = []
    t = block.get("type")
    if t in ("eyebrow", "heading", "number"):
        texts = [block.get("text", "")]
    elif t == "text":
        texts = as_paras(block.get("content", ""))
    elif t == "list":
        texts = list(block.get("items", []))
    words = [w for text in texts for w in split_words(text or "")]
    return sorted(words, key=len, reverse=True)[:3]


def broken_words(slide, tolerance=6.0, items=None):
    """Слова, которые шире своей колонки, — движок набора разорвёт их посередине.

    Наш перенос работает по словам и молча считает, что слово влезет; настоящий движок
    набора рвёт его пополам («сформулирова / ть»). Дефект видно только глазами, поэтому
    он и дожил до Ф4 — на узких зонах вылезает сразу.

    Вынесено из `layout_issues` отдельной функцией (CC-14б): остальные претензии там —
    осознанно advisory (реестр архетипов ещё не откалиброван, `steps` в узком слоте
    законно вылезает), а эта — настоящий дефект набора, и тем, кто ВЫБИРАЕТ раскладку
    из многих вариантов, она нужна как отбраковка. Разница в цене ошибки: сборке
    приходится мириться с тем, что есть, перебору — незачем.
    """
    out = []
    for item in (resolve_layout(slide) if items is None else items):
        if item.kind != "flow":
            continue
        role = _text_role(item.block)
        if role is None:
            continue
        for word in _longest_words(item.block):
            if text_line_width(word, role) > item.w + tolerance:
                out.append(
                    f"слово «{word}» шире своей колонки ({item.w:.0f} px) — движок набора "
                    f"разорвёт его посередине"
                )
                break
    return out


def layout_issues(slide, tolerance=6.0, index=None, total=None):
    """Геометрические претензии к слайду (CC-12 Ф2) — СПИСОК СТРОК, без исключений.

    Пока архетипы не откалиброваны на реальном материале, это ADVISORY: предупреждаем,
    но не роняем. Иначе первая же колода утонет в ложных срабатываниях на голых слотах,
    а пороги никто не измерит. Перевод в жёсткие — после Фазы 3, когда геометрия
    доказана против ручного ряда B.
    """
    issues = []
    archetype = archetype_of(slide)
    zones = resolve_zones(slide)
    items = resolve_layout(slide)

    # 1) Зоны одного слоя обязаны быть дизъюнктны вне ALLOWED_OVERLAP. В проде это
    #    всегда истинно (зоны из реестра) — смысл в регрессии: новый архетип не может
    #    втихую создать пересекающиеся слоты.
    names = list(zones)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            za, zb = zones[a], zones[b]
            if not _rects_overlap((za.x, za.y, za.w, za.h), (zb.x, zb.y, zb.w, zb.h), tolerance):
                continue
            if overlap_allowed(archetype, a, b):
                continue
            issues.append(
                f"архетип {archetype}: зоны «{a}» и «{b}» пересекаются, "
                f"а в ALLOWED_OVERLAP такой пары нет"
            )

    # 2) Контент обязан жить в своём слоте (containment по ОБЪЯВЛЕННОЙ геометрии).
    for item in items:
        if item.kind != "flow":
            continue
        z = item.zone
        if (item.x < z.x - tolerance or item.y < z.y - tolerance
                or item.x + item.w > z.x + z.w + tolerance
                or item.y + item.h > z.y + z.h + tolerance):
            issues.append(
                f"архетип {archetype}, слот «{z.slot}»: блок {item.block['type']} "
                f"выходит за границы слота "
                f"({item.x:.0f},{item.y:.0f},{item.w:.0f}x{item.h:.0f} против "
                f"{z.x:.0f},{z.y:.0f},{z.w:.0f}x{z.h:.0f})"
            )

    # 2b) Самое длинное СЛОВО обязано помещаться в свою колонку.
    issues.extend(broken_words(slide, tolerance, items))

    # 3) Контент не наезжает на служебный слой (лого/номер слайда). Это ровно тот
    #    дефект «лого на кнопке», который в HTML-спайке не поймал никто: chrome не в
    #    словаре модели, соврать про «намеренность» невозможно.
    for item in items:
        if item.kind != "flow":
            continue
        for name, rect in chrome_rects(index, total).items():
            if _rects_overlap((item.x, item.y, item.w, item.h), rect, tolerance):
                issues.append(
                    f"блок {item.block['type']} наезжает на служебный слой «{name}» "
                    f"(логотип/номер слайда рисует движок, освободите угол)"
                )
    return issues


# ------------------------------------------------------------------------- декор
# Декор (плита, цифра-подложка, знак) считается ЗДЕСЬ по тем же правилам, что и блоки:
# иначе рисование знало бы про него, а проверки воздуха и границ — нет, и «бесплатный»
# декор мог бы залить слайд, не тронув ни одного порога.

DecorItem = namedtuple("DecorItem", "kind x y w h payload size")
DecorItem.__new__.__defaults__ = (None,)  # `size` нужен только глифу

# Кегль цифры-подложки задаётся зоной, но зона имеет ДВА измерения. Раньше брали только
# высоту — и «01» кеглем 546 набирался шириной 638 px в боксе шириной 634. Четырёх
# пикселей хватило, чтобы рендерер срезал вторую цифру ЦЕЛИКОМ: на слайде оставался
# одинокий «0», который читается не как номер раздела, а как случайный овал.
GLYPH_WIDTH_SAFETY = 4.0


def glyph_size(text, zone_w, zone_h, safety=GLYPH_WIDTH_SAFETY):
    """Кегль подложки: по высоте зоны, но не шире самой зоны.

    Подложка уходит за край холста намеренно — обрезает её ХОЛСТ, и это приём. Обрезка
    БОКСОМ приёмом не является: она срезает символ целиком и делает цифру неузнаваемой.
    """
    if not text or zone_h <= 0:
        return zone_h
    width_at_zone = text_line_width(text, "hero") * (zone_h / TYPE["hero"]["size"])
    if width_at_zone <= zone_w - safety:
        return zone_h
    return zone_h * (zone_w - safety) / width_at_zone


def mark_mode(slide):
    """Режим знака-паттерна: 'none' | 'corner' | 'bleed'.

    `params.mark` — точный режим. Легаси `slide.mark: true` (CC-10) остаётся синонимом
    крупного знака в обрез: это АЛИАС, а не второй источник истины — режим у слайда один.
    """
    params = slide.get("params") or {}
    mode = params.get("mark")
    if mode:
        return mode
    return "bleed" if slide.get("mark") else "none"


def mark_rect(mode):
    """Прямоугольник знака. `bleed` частично уходит за холст (это задумано), `corner`
    живёт целиком внутри поля."""
    if mode == "corner":
        w = MARK_CORNER_WIDTH
        h = w * MARK_AR
        return (_W - MARK_CORNER_INSET - w, _H - MARK_CORNER_INSET - h, w, h)
    w = MARK_WIDTH
    h = w * MARK_AR
    return (_W - w * 0.82, _H - h * 0.72, w, h)


def decor_items(slide):
    """Декоративные объекты слайда с геометрией: плита слота, цифра-подложка, знак."""
    archetype = archetype_of(slide)
    params = slide.get("params") or {}
    zones = resolve_zones(slide)
    items = []

    plate = zones.get("plate")
    if plate is not None:
        items.append(DecorItem("plate", plate.x, plate.y, plate.w, plate.h,
                               params.get("fill", "chalk")))

    glyph_zone = zones.get("glyph")
    glyph_text = params.get("glyph")
    if glyph_zone is not None and glyph_text:
        # Кегль подложки = высота зоны: глиф ЗАДАН зоной, а не выдуман композитором —
        # в контракте у него только сам текст («03»), размера там нет и быть не может.
        items.append(DecorItem("glyph", glyph_zone.x, glyph_zone.y, glyph_zone.w,
                               glyph_zone.h, glyph_text,
                               glyph_size(glyph_text, glyph_zone.w, glyph_zone.h)))

    mode = mark_mode(slide)
    if mode != "none":
        x, y, w, h = mark_rect(mode)
        items.append(DecorItem("mark", x, y, w, h, mode))
    return items


def slot_of(block, archetype, zones):
    """Слот блока: объявленный (если он есть у этого архетипа) либо слот по умолчанию.
    Несуществующий слот — не падение: блок уезжает в дефолтный, а несоответствие ловит
    схема (`if/then` по архетипу) и предупреждение проверки."""
    declared = block.get("slot")
    if declared and declared in zones and zones[declared].layer == "content":
        return declared
    return default_slot(archetype)


def resolve_layout(slide):
    """Слайд -> список Item с посчитанной геометрией. ЕДИНСТВЕННЫЙ источник координат
    для рисования, проверок, дек-предупреждений и пре-чека ремонта.

    Порядок: вне-потоковые (фоновый слой), затем поток КАЖДОГО контентного слота —
    как рисует движок. Внутри слота работает та же двухпроходная укладка, что и раньше:
    блоки одной зоны не пересекаются ПО ПОСТРОЕНИЮ — инвариант, на котором молча стоит
    вся система проверок, не теряется, а становится позонным.
    """
    blocks = slide["blocks"]
    archetype = archetype_of(slide)
    zones = resolve_zones(slide)
    items = []

    for block in blocks:
        if is_out_of_flow(block):
            x, y, w, h = out_of_flow_rect(block)
            items.append(Item(block, x, y, w, h, zones[default_slot(archetype)], "oof", 0.0))

    by_slot = {}
    for block in blocks:
        if is_out_of_flow(block):
            continue
        by_slot.setdefault(slot_of(block, archetype, zones), []).append(block)

    for slot, slot_blocks in by_slot.items():
        items.extend(_stack_items(slot_blocks, zones[slot]))
    return items
