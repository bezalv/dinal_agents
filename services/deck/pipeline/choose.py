#!/usr/bin/env python3
"""
ДИНАЛ · ПЕРЕБРАТЬ И ВЫБРАТЬ вместо «сверстать и починить» (CC-14, пилот).

Почему это отдельный путь, а не ещё одно правило.

Архитектура «проверить -> починить» не сходится по построению: каждый ремонт создаёт
новое состояние, нарушающее ранее проверенный инвариант. Мы прошли это три фазы подряд —
Ф2 раздула заголовки, Ф2б понизила их и сделала слайд плоским, Ф2в вернула условие. Ни
одна из правок не была неверной по отдельности; ломалось их взаимодействие, потому что
каждое правило жило в своей ветке `if` и ничего не знало о соседях.

Здесь порядок обратный:

  1) СГЕНЕРИРОВАТЬ все допустимые варианты слайда целиком (архетип x кегли);
  2) ОТБРАКОВАТЬ негодные — теми же проверками движка, но как фильтром, а не поводом
     к ремонту: не влез — выбрасываем, а не правим;
  3) ОЦЕНИТЬ выживших ОДНОЙ функцией и взять максимум.

Что это меняет практически: новое правило — это новое слагаемое в `score`, а не новая
ветка. Оно физически не может сломать другое правило, только перевесить его, а конфликты
становятся вопросом весов, которые лежат в одном месте (`WEIGHTS`) и настраиваются
числом. И становится видно, ПОЧЕМУ выбран вариант: `top_candidates` отдаёт разбивку
score по слагаемым.

Состав не меняется — меняется порядок. Варианты сетки берём из реестра архетипов, кегли
из типошкалы, замер текста — тот же Pillow, слагаемые оценки — наши же проверки,
переведённые из режима «годен / не годен» в «сколько баллов».

ПИЛОТ: модуль не подключён к сборке. Он прогоняется на замороженных спеках, чтобы
сравнить его выбор с нынешним глазами. Расширение на весь движок — отдельная фаза.
"""
import copy
from collections import namedtuple

from engine.brand import (
    CompositionError, DOMINANCE_REQUIRED_ABOVE, MIN_AIR, MIN_DOMINANCE, OVERFLOW_TOLERANCE,
    SLIDE_H, SLIDE_W, TYPE, text_line_width, weighted_union_area,
)
from engine.layout import ARCHETYPE_SLOTS, broken_words, decor_items, work_rect
from engine.measure import role_enums, slide_canvas, validate_slide
from pipeline.archetype import Shape, apply_archetype, candidates_for

# --------------------------------------------------------------- пространство вариантов

# Допустимые роли берутся ИЗ КОНТРАКТА, а не дублируются здесь списком. Иначе перебор
# порождает варианты, невалидные по схеме: `list` со ступенью `small` геометрически
# ложится и роняет уже сборку колоды (поймано на первом же прогоне всей колоды).
_ROLE_ENUMS = role_enums()
HEAD_ROLES = tuple(_ROLE_ENUMS["headingRole"])
NUMBER_ROLES = tuple(_ROLE_ENUMS["numberRole"])
TEXT_ROLES = tuple(_ROLE_ENUMS["textRole"])
LIST_ROLES = tuple(_ROLE_ENUMS["listRole"])
ARCHETYPES = tuple(ARCHETYPE_SLOTS)

_HEAD_TYPES = ("heading",)
# Номер раздела — не длиннее трёх цифр («01»..«04»), как и трактует его сам движок.
_MARK_DIGITS = 3
# Роли текстовых блоков различаются по типу — у списка своя, более узкая шкала.
_TEXT_ROLE_BY_TYPE = {"text": TEXT_ROLES, "list": LIST_ROLES, "card": TEXT_ROLES}

Scored = namedtuple("Scored", "slide total parts")


def _variants_of(values, count):
    """Все сочетания `values` длиной `count` (без itertools — их тут единицы)."""
    if count == 0:
        return [()]
    tail = _variants_of(values, count - 1)
    return [(v,) + t for v in values for t in tail]


def _text_variants(slide, indexes):
    """Сочетания ролей текстовых блоков, каждому — своя шкала из контракта."""
    if not indexes:
        return [()]
    scales = [_TEXT_ROLE_BY_TYPE[slide["blocks"][i]["type"]] for i in indexes]
    out = [()]
    for scale in scales:
        out = [combo + (role,) for combo in out for role in scale]
    return out


def candidates(slide, index=1, total=1):
    """Все допустимые варианты слайда: архетип x роли заголовков x роли текста.

    Без оценки и без отбраковки — просто полный список. Архетипы берутся не все подряд,
    а те, что применимы к ФОРМЕ этого слайда (`archetype.candidates_for`): «полноэкранное
    число» на слайде без числа геометрически сходится, но означает не то, и порождать его
    незачем. Применимость — это про смысл, и она решается до перебора; перебор решает
    только про величины.

    Пространство крохотное: два-три архетипа на пять ступеней заголовка на три ступени
    текста, и только по тем блокам, что на слайде реально есть.
    """
    heads = [i for i, b in enumerate(slide["blocks"]) if b.get("type") in _HEAD_TYPES]
    numbers = [i for i, b in enumerate(slide["blocks"]) if b.get("type") == "number"]
    texts = [i for i, b in enumerate(slide["blocks"])
             if b.get("type") in _TEXT_ROLE_BY_TYPE]

    shape = Shape(slide, index, total)
    archetypes, _reason = candidates_for(shape)

    out = []
    for head_roles in _variants_of(HEAD_ROLES, len(heads)):
        for num_roles in _variants_of(NUMBER_ROLES, len(numbers)):
            for text_roles in _text_variants(slide, texts):
                sized = copy.deepcopy(slide)
                for i, role in zip(heads, head_roles):
                    sized["blocks"][i]["role"] = role
                for i, role in zip(numbers, num_roles):
                    sized["blocks"][i]["role"] = role
                for i, role in zip(texts, text_roles):
                    sized["blocks"][i]["role"] = role
                # Архетип применяем ТОЙ ЖЕ функцией, что и нынешний пайплайн: слоты и
                # пропорции зон подбираются под контент, и подбираются они уже с новыми
                # кеглями. Поставить один `layout` без `params` — значит сравнивать
                # перебор с настроенным архетипом против него же ненастроенного.
                sized_shape = Shape(sized, index, total)
                for archetype in archetypes:
                    out.append(apply_archetype(sized, archetype, sized_shape))
    return out


def survives(slide, index, total, photos_dir):
    """Отбраковка: не влез, наехал, вылез за поля — вариант выбрасывается, не чинится."""
    try:
        validate_slide(slide, index, total, photos_dir)
        return True
    except CompositionError:
        return False


# --------------------------------------------------------------- оценка

# Веса слагаемых. Здесь и только здесь настраивается «что важнее», и это единственное
# место, где правила спорят друг с другом. Обоснование каждого — рядом.
WEIGHTS = {
    # Иерархия — то, ради чего затевалась вся CC-13: без точки входа слайд не читается.
    # Вес наибольший, потому что именно её проигрыш мы видели глазами на слайде 13.
    "dominance": 1.0,
    # Доказательство держит доминанту — правило Ф2в как слагаемое вместо ветвления.
    # Считается ТОЛЬКО там, где доказательство объявлено (см. `_evidence_part`).
    "evidence": 1.0,
    # Дисбаланс по осям — то, на что жаловался и критик, и человек («контент прижат влево»).
    # Ниже иерархии: кривая композиция читается, отсутствие главного — нет.
    "balance": 0.8,
    # Заполнение: и перегруз, и пустота одинаково плохи. Ещё ниже — это вопрос вкуса,
    # тогда как иерархия вопрос понимания.
    "fill": 0.6,
    # ПОДАЧА МЕДИА (CC-29). Роль скриншота движок уже назначает (улика или витрина,
    # CC-25), но оценка об этом не знала — и витрина раз за разом уезжала в боковую
    # полоску: замер показал 13% рабочего поля при оценке 0.985 против 43% при 0.935.
    # Вес на уровне баланса: подача важнее композиционной симметрии, но иерархию
    # перебить не может.
    "media": 0.8,
    # ДЕКОР АРХЕТИПА (CC-29). Бледная цифра-подложка раздела — часть языка колоды с
    # CC-12, но для оценки её не существовало, и кандидат без неё выигрывал у кандидата
    # с ней. Вес намеренно мал: это преимущество ПРИ ПРОЧИХ РАВНЫХ, а не аргумент.
    "decor": 0.3,
}

# Коридоры слагаемых: (нет смысла / оптимум / перебор). Каждое слагаемое — непрерывная
# функция с ОПТИМУМОМ, а не ступень «порог пройден -> 1.0». Ступень бесполезна ровно
# там, где нужна: отбраковка уже отсекла всё, что ниже порога, и вариация умирает —
# в пилоте топ-5 решался третьим знаком одного слагаемого из пяти.

# Контраст доминанты. 2.0 — минимум дизайн-кода (MIN_DOMINANCE), при нём слайд ещё
# читается, но иерархия едва заметна. Плато 2.5–5.5 — то, что человек принимал глазами:
# «01» (150) над названием раздела (60) = 2.5, титул 92/26 = 3.5, крупный титул над
# подписью small = 5.4. Выше 9 второй элемент перестаёт читаться как часть композиции.
DOMINANCE_RANGE = (1.0, 2.5, 5.5, 9.0)

# Доказательство против заголовка. Коридор тот же: KPI 88 против заголовка h3 28 = 3.1.
EVIDENCE_RANGE = (1.0, 2.5, 5.5, 9.0)

# Заполненность. Верх — от MIN_AIR (воздуха не меньше 45%). Оптимум взят по слайдам,
# которые человек принимал: ниже 22% критик звал `empty`, у принятых выходило около трети.
FILL_RANGE = (0.06, 0.26, 0.42, 1.0 - MIN_AIR)

# Подача ВИТРИНЫ: какую долю рабочего поля занимает нарисованный скриншот. Границы взяты
# замером живых кандидатов колоды sell (CC-29), а не на глаз:
#
#   боковая полоска  11–20% — та самая «марка на конверте», из-за которой всё затевалось
#   широкая подача   30–51% — board и flow, которые человек принимал глазами
#
# Плато начинается там, где кончаются боковые варианты, и тянется до половины поля:
# выше начинается слайд, на котором кроме экрана уже ничего не помещается.
#
# Мерим ПЛОЩАДЬ, а не ширину, и это принципиально: портретный скриншот в боковой зоне
# занимает высокую узкую полосу и набирает ту же площадь, что панорама во всю ширину.
# «Шире — лучше» душило бы законную боковую подачу вертикального экрана; «больше площадь»
# само учитывает пропорцию, потому что зона и картинка соотносятся формой.
MEDIA_RANGE = (0.06, 0.28, 0.55, 0.80)

# Декор архетипа: приём применён или нет. Не колокол — да/нет, поэтому просто две
# величины. Кандидат без приёма не наказывается в ноль: `full-number` без бледной цифры
# — законный слайд, просто менее фирменный.
DECOR_WITH = 1.0
DECOR_WITHOUT = 0.45

# Пол читаемости: мельче `small` в колоде не появляется ничего, кроме служебных подписей.
# Это вопрос да/нет, а не степени, поэтому живёт в отбраковке (`_readable`), а не в сумме:
# слагаемое с нулевым разбросом создаёт видимость лишнего критерия.
READABLE_FLOOR = TYPE["small"]["size"]


def _bell(value, low, best_lo, best_hi, high):
    """Непрерывная оценка с ПЛАТО: 0 вне (low, high), 1 на [best_lo, best_hi].

    Именно «с оптимумом», а не «чем больше, тем лучше»: контраст 12x — это уже не
    иерархия, а разрыв композиции. Но и оптимум — не точка: и 2.5x, и 4x читаются
    одинаково хорошо, и делать между ними выбор оценка не должна — иначе она начинает
    решать за композицию там, где разницы нет (на титуле так проигрывал display: его
    контраст 5.4 штрафовался сильнее, чем 3.5 у h1, хотя глазами крупный титул лучше).
    """
    if value <= low or value >= high:
        return 0.0
    if value < best_lo:
        return (value - low) / (best_lo - low)
    if value <= best_hi:
        return 1.0
    return (high - value) / (high - best_hi)


def _dominance_part(sizes):
    """Контраст доминанты: во сколько раз главный кегль крупнее следующего."""
    uniq = sorted(set(sizes), reverse=True)
    if len(uniq) < 2:
        return 1.0  # сравнивать не с чем — это не провал иерархии
    return _bell(uniq[0] / uniq[1], *DOMINANCE_RANGE)


def _evidence_part(slide, sizes):
    """Насколько уверенно объявленное доказательство держит доминанту.

    Возвращает None, если доказательства на слайде нет: тогда слагаемое НЕ участвует в
    сумме. Прежняя версия отдавала в этом случае «величину заголовка относительно порога»
    и тем самым повторяла `dominance` другими словами — два слагаемых мерили одно и то же
    и давали ему двойной вес. Требование «заголовок не ниже порога иерархии, когда
    доминанту принять некому» — вопрос да/нет, и оно ушло в отбраковку (`_has_anchor`).
    """
    declared = [b for b in slide["blocks"] if b.get("type") in ("number", "kpi_row")]
    if not declared:
        return None
    heads = [b for b in slide["blocks"]
             if b.get("type") == "heading" and b.get("role") in TYPE]
    if not heads:
        return 1.0
    head_size = max(TYPE[b["role"]]["size"] for b in heads)
    evidence = max(sizes) if sizes else 0
    return _bell(evidence / head_size, *EVIDENCE_RANGE)


def _media_part(canvas):
    """Подача ВИТРИНЫ: какую долю рабочего поля занял нарисованный скриншот.

    Возвращает None в двух случаях, и оба намеренные:

    - медиа на слайде нет — оценивать нечего;
    - скриншот объявлен УЛИКОЙ. Улика доказывает сказанное рядом число, и скромная
      подача для неё норма (CC-25). Слагаемое, требующее от улики масштаба, гнало бы
      её в витрины — то есть ломало бы решение формы, а не поддерживало его.

    Считается по НАРИСОВАННОЙ картинке (`drawn`), а не по слоту: слот бывает шире
    картинки, и мерить его значит хвалить пустые поля вокруг экрана.
    """
    geometry = getattr(canvas, "geometry", None)
    if not geometry:
        return None                      # старый путь снимков не отдаёт — слагаемое молчит
    wx, wy, ww, wh = work_rect()
    work_area = ww * wh
    for node in geometry.get("nodes", []):
        if node.get("kind") != "image" or node.get("layer") != "content":
            continue
        if node.get("shot_role") != "showcase":
            return None                  # улика: подачу не оцениваем
        drawn = node.get("drawn") or node["rect"]
        return _bell(drawn["w"] * drawn["h"] / work_area, *MEDIA_RANGE)
    return None


def _decor_part(slide):
    """Приём архетипа применён или нет — для слайдов, где он вообще возможен.

    Сегодня это бледная цифра-подложка раздела (`backdrop-number`). Для остальных
    слайдов слагаемое не участвует: колоде незачем получать одинаковый штраф за приём,
    который к ней неприменим.
    """
    if not _section_number(slide):
        return None
    return DECOR_WITH if (slide.get("params") or {}).get("glyph") else DECOR_WITHOUT


def _section_number(slide):
    """Номер раздела слайда («01») или None. Тот же разбор, что у движка."""
    from engine.layout import nav_number_of
    for block in slide.get("blocks", []):
        if block.get("type") in ("heading", "number"):
            number = nav_number_of(block.get("text") or "")
            if number:
                return number
    return None


def _fill_part(boxes, decor_mass=0.0):
    """Заполненность слайда: и стена текста, и пустыня одинаково плохи.

    Считается ТОЙ ЖЕ функцией, которой движок меряет воздух (`weighted_union_area`):
    простая сумма площадей завышает занятость на пересечениях и по-разному весит текст и
    картинки — и тогда оценка и проверка расходятся. Титул с крупным заголовком получал
    у неё fill = 0 (мнимое переполнение) и проигрывал мелкому, хотя воздуха на нём вдоволь.

    `decor_mass` — масса декоративного слоя, взвешенная по контрасту к фону (CC-29).
    Без неё раздел с бледной цифрой-подложкой считался ПУСТЫМ на 58% и проигрывал по
    заполненности голому варианту с крупным заголовком: приём, которым слайд и держится,
    для оценки не существовал. Декор не приравнивается к содержанию — он входит ровно
    настолько, насколько виден глазу.
    """
    return _bell(weighted_union_area(boxes) / (SLIDE_W * SLIDE_H) + decor_mass, *FILL_RANGE)


# Насколько виден декор ГЛАЗУ, даже когда он почти не весит по контрасту.
#
# Мера воздуха (`contrast_weight`) отвечает на вопрос «не душит ли элемент слайд», и для
# бледной цифры-подложки честно даёт 0.02: воздуха она не съедает. Но оценка спрашивает
# другое — «не пуст ли слайд», и для этого вопроса цифра во весь холст пустотой не
# является. Отсюда пол видимости: декор входит в заполненность минимум на четверть своей
# площади, а тяжёлый (тёмная плита) — по своему контрасту, как и раньше.
DECOR_VISIBLE_FLOOR = 0.25


def _decor_mass(canvas):
    """Доля холста, занятая декоративным слоем, взвешенная по видимости."""
    geometry = getattr(canvas, "geometry", None)
    if not geometry:
        return 0.0
    from engine.brand import contrast_weight
    bg = _surface_color(geometry)
    total = 0.0
    for node in geometry.get("nodes", []):
        if node.get("layer") != "backdrop":
            continue
        rect = node.get("drawn") or node["rect"]
        colour = _node_colour(node)
        fill, back = _rgb(colour), _rgb(bg)
        weight = contrast_weight(fill, back) if fill and back else DECOR_VISIBLE_FLOOR
        total += rect["w"] * rect["h"] * max(weight, DECOR_VISIBLE_FLOOR)
    return total / (SLIDE_W * SLIDE_H)


def _rgb(hex_value):
    """«RRGGBB» -> (r, g, b). Снимок отдаёт цвета строкой, движок меряет их числами."""
    value = (hex_value or "").lstrip("#")
    if len(value) != 6:
        return None
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def _surface_color(geometry):
    """Цвет самого слайда — фон, относительно которого меряется контраст декора."""
    for node in geometry.get("nodes", []):
        if node.get("layer") == "surface" and node.get("fill"):
            return node["fill"]["hex"]
    return None


def _node_colour(node):
    """Цвет узла: заливка фигуры или цвет первой надписи. У картинок цвета нет —
    считаем их полной массой, как и делает движок с фотографией."""
    if node.get("fill"):
        return node["fill"]["hex"]
    runs = node.get("runs") or []
    if runs:
        return runs[0].get("color")
    return None


def _balance_part(boxes):
    """Дисбаланс по осям: насколько центр массы съехал от центра рабочей зоны.

    Это то самое «контент прижат влево, правая половина пустует» — оно и у критика, и
    у человека звучало одинаково, а в проверках движка не было вовсе.
    """
    total = sum(max(0.0, w) * max(0.0, h) for _x, _y, w, h, *_ in boxes)
    if total <= 0:
        return 0.0
    cx = sum((x + w / 2) * w * h for x, _y, w, h, *_ in boxes) / total
    cy = sum((y + h / 2) * w * h for _x, y, w, h, *_ in boxes) / total
    wx, wy, ww, wh = work_rect()
    dx = abs(cx - (wx + ww / 2)) / (ww / 2)
    dy = abs(cy - (wy + wh / 2)) / (wh / 2)
    return max(0.0, 1.0 - (dx + dy) / 2)


# --------------------------------------------------- почти-выравнивание (из hands-on-deck)

# Пороги переведены из дюймов в пиксели по нашему холсту (1280x720 = 13.33"x7.5", 96 dpi).
# Смысл: край ближе EPS — стоит на сетке (норма); дальше BAND — осознанная асимметрия
# (тоже норма); между ними — край, который ПЫТАЛСЯ выровняться и не дотянул. Это и есть
# дефект, которого не видят ни доминанта, ни воздух: глаз читает его как неряшливость,
# а ни одна наша проверка о нём не знает.
ALIGN_EPS = 3.0            # 0.03"
ALIGN_BAND = 15.0          # 0.15"
ALIGN_MIN_CLUSTER = 3      # гридлайну верим, только если её держат три края и больше
ALIGN_MIN_DIM = 15.0       # «спеки» мельче этого сетку не образуют
_ALIGN_MISS_CAP = 3        # при стольких промахах слагаемое обнуляется
# Вылет за край: приёмом считается только то, что уходит сразу за две стороны или
# занимает больше этой доли слайда.
_BLEED_MIN_EDGES = 2
_BLEED_MIN_AREA = 0.6


def _content_boxes(boxes):
    """Боксы, из которых складывается видимая сетка: контент, не декор навылет."""
    return [b for b in boxes
            if not b.bleed and getattr(b, "layer", "content") == "content"
            and b.w >= ALIGN_MIN_DIM and b.h >= ALIGN_MIN_DIM]


def _alignment_edges(boxes):
    """Края блоков по ролям: левый, правый, центр по X — и то же по Y."""
    edges = {"left": [], "right": [], "hcenter": [], "top": [], "bottom": [], "vcenter": []}
    for b in boxes:
        edges["left"].append(b.x)
        edges["right"].append(b.x + b.w)
        edges["hcenter"].append(b.x + b.w / 2)
        edges["top"].append(b.y)
        edges["bottom"].append(b.y + b.h)
        edges["vcenter"].append(b.y + b.h / 2)
    return edges


def _near_misses(boxes):
    """Сколько краёв «почти» попали на неявную сетку слайда.

    Сетка не задаётся заранее — она ВЫЧИТЫВАЕТСЯ из самой раскладки: если три и больше
    краёв стоят на одной линии, эта линия существует для глаза, даже если её нет в коде.
    Край, отстоящий от неё на волосок, читается как промах, а не как решение.
    """
    misses = 0
    for values in _alignment_edges(_content_boxes(boxes)).values():
        ordered = sorted(values)
        clusters, current = [], [ordered[0]] if ordered else []
        for v in ordered[1:]:
            if v - current[-1] <= ALIGN_EPS:
                current.append(v)
            else:
                clusters.append(current)
                current = [v]
        if current:
            clusters.append(current)
        lines = [sum(c) / len(c) for c in clusters if len(c) >= ALIGN_MIN_CLUSTER]
        for c in clusters:
            if len(c) >= ALIGN_MIN_CLUSTER:
                continue
            for v in c:
                if any(ALIGN_EPS < abs(v - line) <= ALIGN_BAND for line in lines):
                    misses += 1
                    break
    return misses


def _alignment_part(boxes):
    """Слагаемое почти-выравнивания. В СУММЕ НЕ УЧАСТВУЕТ — измерено, что не различает.

    На 2704 кандидатах обеих колод оно равно 1.0 у всех до единого: наши координаты
    вычисляются из 12-колоночной сетки формулой, поэтому края либо совпадают точно, либо
    расходятся заметно, и «почти выровненных» не бывает по построению. Держать его в
    сумме — создавать видимость критерия, который ничего не решает.

    Оставлено рабочим измерителем: детектор поймает промах, как только в раскладке
    появится величина, заданная руками, а не сеткой (доказано синтетикой в тестах).
    """
    return max(0.0, 1.0 - _near_misses(boxes) / _ALIGN_MISS_CAP)


# ------------------------------------------------------------- фильтры «да/нет»

def _bleed_is_intentional(boxes):
    """Вылет за край слайда — приём или ошибка? (эвристика из hands-on-deck)

    НЕ ИСПОЛЬЗУЕТСЯ в отбраковке, и вот почему. Правило написано под ручную вёрстку в
    PowerPoint, где фигуру двигают мышкой и она случайно уезжает за край: там «за краем»
    и «намеренный full-bleed» действительно надо различать эвристикой.

    У нас `bleed` значит другое — «этот блок не участвует в проверке границ»: плита-
    подложка архетипа `panel` (640x720 от нулевой координаты), цифра-подложка раздела,
    знак в углу. Такие блоки за край не выходят вовсе, и правило, применённое в лоб,
    отбраковало 444 кандидата из 2704 — то есть вырезало архетипы `panel` и
    `backdrop-number` целиком. Оставлено как измеритель для будущей ручной геометрии.
    """
    for b in boxes:
        if not b.bleed:
            continue
        off = sum((b.x < 0, b.y < 0, b.x + b.w > SLIDE_W, b.y + b.h > SLIDE_H))
        if off >= _BLEED_MIN_EDGES:
            continue
        if b.w * b.h > _BLEED_MIN_AREA * SLIDE_W * SLIDE_H:
            continue
        return False
    return True


def _fits_own_frame(boxes):
    """Текст не переполняет СВОЮ рамку — отдельно от коллизий с соседями.

    У нас рамка блока считается по замеру, поэтому переполнение возможно лишь там, где
    высота задана извне (плашка `cta`, рамка-пруф с подписью). Инк по реальной строке
    против объявленной геометрии эту разницу и показывает.
    """
    for b in boxes:
        declared = getattr(b, "declared", None)
        if not declared:
            continue
        dx, dy, dw, dh = declared
        if b.w > dw + OVERFLOW_TOLERANCE or b.h > dh + OVERFLOW_TOLERANCE:
            return False
    return True


# Цифра-подложка уходит за край холста намеренно, но узнаётся, только пока видно
# ОБЕ цифры. Порог взят замером: при нынешней зоне (x=726, ширина глифа 628 при холсте
# 1280) видно 88%; если видна лишь первая цифра из двух — это 53%. Между этими числами
# и проходит граница «приём» / «случайный овал»; 70% берём с запасом в обе стороны.
GLYPH_MIN_VISIBLE = 0.70


def _glyph_is_legible(slide):
    """Подложка обязана читаться как цифра, а не как обрезок.

    Меряется доля видимой ГЛИФОВОЙ ширины, а не «влезает ли бокс»: бокс здесь заведомо
    за краем, это и есть приём. Дефект в другом — когда холст съедает столько, что от
    «01» остаётся одинокий «0».
    """
    for item in decor_items(slide):
        if item.kind != "glyph" or not item.payload:
            continue
        size = item.size or item.h
        width = text_line_width(item.payload, "hero") * (size / TYPE["hero"]["size"])
        if width <= 0:
            continue
        visible = max(0.0, min(SLIDE_W, item.x + width) - max(0.0, item.x))
        if visible / width < GLYPH_MIN_VISIBLE:
            return False
    return True


def _readable(sizes):
    """Ничего мельче пола читаемости на слайде быть не должно."""
    return all(s >= READABLE_FLOOR for s in sizes)


def _mark_leads(slide):
    """Заголовок-метка не может быть мельче того, что он метит.

    Слайд-раздел ДИНАЛа — это крупный номер и сдержанное название под ним: «01» кеглем
    hero, «Дашборды CRM» вдвое тише. Перебор, знающий только про контраст, охотно
    выворачивает приём наизнанку — номер мелкий, название на пол-слайда, — и формально
    контраст даже лучше. Что метка, а что содержание, из величин не выводится: это
    смысл, и здесь он объявляется прямо.
    """
    heads = [b for b in slide["blocks"]
             if b.get("type") == "heading" and b.get("role") in TYPE]
    if len(heads) < 2:
        return True
    marks = [b for b in heads if _is_mark_text(b.get("text"))]
    rest = [b for b in heads if b not in marks]
    if not marks or not rest:
        return True
    # Вдвое, а не «не мельче»: две ступени одного кегля — совпадение, а не иерархия, и
    # слайд-раздел с равновеликими «04» и названием приём не читает.
    return min(TYPE[b["role"]]["size"] for b in marks) \
        >= max(TYPE[b["role"]]["size"] for b in rest) * MIN_DOMINANCE


def _is_mark_text(text):
    """Метка раздела — НОМЕР: «01», «04».

    Мерить меткость длиной строки нельзя: «Робот-звонильщик» — ровно 16 символов без
    пробелов, и порог длины из `form` записал его в метки, после чего правило замолчало
    и слайд 14 вышел с крошечным «04» над названием во всю ширину. Здесь сравниваются
    два заголовка одного слайда, и признак нужен точный, а не эвристический.
    """
    text = (text or "").strip()
    return text.isdigit() and len(text) <= _MARK_DIGITS


def _has_anchor(slide, sizes):
    """Есть ли у слайда точка входа — элемент, который держит доминанту.

    Дыра, из-за которой спорили Ф2/Ф2б/Ф2в: проверка доминанты движка отключается, когда
    самый крупный кегль ниже DOMINANCE_REQUIRED_ABOVE («слайд-читалка»), и вариант с
    заголовком 28 px против текста 22 px проходит её формально чистым. Здесь это ловится
    там, где и должно, — в отбраковке: вопрос «есть ли главный элемент» не имеет степени.

    Исключение — слайд, где заголовка нет вовсе: набор равнозначных карточек и метка с
    абзацем живут без доминанты законно, ровно как трактует их сам движок.
    """
    if not any(b.get("type") == "heading" for b in slide["blocks"]):
        return True
    if any(b.get("type") in ("number", "kpi_row") for b in slide["blocks"]):
        return True  # доминанту принимает доказательство, а не заголовок
    return bool(sizes) and max(sizes) >= DOMINANCE_REQUIRED_ABOVE


def evaluate(slide, index, total, photos_dir):
    """Отбраковать и оценить за ОДИН проход. Возвращает (сумма, разбивка) или None.

    Отбраковка и оценка смотрят на одни и те же измерения, поэтому и холст нужен один:
    раздельные вызовы рисовали слайд дважды и удваивали время перебора на ровном месте.
    """
    canvas = slide_canvas(slide, index, total, photos_dir)
    try:
        canvas.check()
    except CompositionError:
        return None  # не влез, наехал, вылез — вариант выбрасывается, а не чинится
    sizes = list(canvas.sizes)
    if not _readable(sizes) or not _has_anchor(slide, sizes) or not _mark_leads(slide):
        return None
    if not _fits_own_frame(list(canvas.boxes)) or not _glyph_is_legible(slide):
        return None
    # Разорванное слово — настоящий дефект набора, и для ПЕРЕБОРА это отбраковка:
    # вариантов много, отдавать заведомо порченый незачем. Так поймано «Робот-звониль»
    # на слайде 14; проверки Canvas этого не видят, а глаз видит сразу. Остальные
    # претензии `layout_issues` берём НЕ все: они осознанно advisory (реестр архетипов
    # не откалиброван, `steps` в узком слоте законно вылезает), и в лоб они оставляли
    # слайды 6 и 7 методички вовсе без кандидатов.
    if broken_words(slide):
        return None
    return _score_canvas(slide, canvas)


def score(slide, index, total, photos_dir):
    """Оценить вариант без отбраковки. Возвращает (сумма, разбивка по слагаемым).

    Разбивка — не отладочный вывод «на всякий случай», а рабочий инструмент: все три
    фазы CC-13 мы гадали, почему движок выбрал плохой вариант. Теперь это видно.
    """
    return _score_canvas(slide, slide_canvas(slide, index, total, photos_dir))


def score_measured(slide, measured):
    """Оценка по УЖЕ снятому слайду: годится и для Canvas старого пути, и для снимка DOM.

    Оба мира отдают одно и то же: кегли () и боксы содержания (). Держать
    для нового пути отдельную оценку означало бы сравнивать пути разными линейками.
    """
    return _score_canvas(slide, measured)


def _score_canvas(slide, canvas):
    sizes = list(canvas.sizes)
    boxes = list(canvas.boxes)

    parts = {
        "dominance": _dominance_part(sizes),
        "evidence": _evidence_part(slide, sizes),
        "balance": _balance_part(boxes),
        "fill": _fill_part(boxes, _decor_mass(canvas)),
        "media": _media_part(canvas),
        "decor": _decor_part(slide),
    }
    # Неприменимое слагаемое (None) не участвует, а сумма нормируется на вес активных:
    # иначе слайд без доказательства получал бы за него полный балл ни за что, и оценки
    # разных слайдов были бы несравнимы между собой.
    active = {k: v for k, v in parts.items() if v is not None}
    weight = sum(WEIGHTS[k] for k in active) or 1.0
    return sum(WEIGHTS[k] * v for k, v in active.items()) / weight, parts


def top_candidates(slide, index, total, photos_dir, limit=5):
    """Годные варианты, отсортированные по оценке. Первый — выбор движка.

    Пустой список означает, что не выжил ни один вариант: слайд не ложится в дизайн-код
    ни в одном сочетании архетипа и кеглей. Это честный сигнал «контента больше, чем
    помещается», и его надо показывать, а не заминать ремонтом.
    """
    scored = []
    for cand in candidates(slide, index, total):
        verdict = evaluate(cand, index, total, photos_dir)
        if verdict is None:
            continue
        scored.append(Scored(cand, verdict[0], verdict[1]))
    scored.sort(key=lambda s: -s.total)
    return scored[:limit]


def choose(slide, index, total, photos_dir):
    """Лучший вариант слайда или None, если не выжил ни один."""
    best = top_candidates(slide, index, total, photos_dir, limit=1)
    return best[0].slide if best else None


def choose_deck(spec, photos_dir=".", on_empty=None):
    """Собрать колоду перебором. Возвращает (спека, отчёт по слайдам).

    Слайд, для которого не выжил ни один кандидат, НЕ чинится: он честно помечается как
    «контента больше, чем влезает», и решение отдаётся вызывающему через `on_empty`
    (обычно — детерминированный разворот в два слайда). Разница принципиальная: ремонт
    как тихая правка кегля порождал каскад «фикс сломал фикс», ремонт как ответ на явный
    сигнал «не помещается» — нормальный инструмент.
    """
    slides = list(spec.get("slides", []))
    out, report = [], []
    for index, slide in enumerate(slides, start=1):
        top = top_candidates(slide, index, len(slides), photos_dir, limit=5)
        if top:
            out.append(top[0].slide)
            report.append({"slide": index, "chosen": top[0].slide.get("layout", "flow"),
                           "score": round(top[0].total, 3), "alive": len(top),
                           "parts": top[0].parts, "top": top})
            continue
        # не выжило ничего — сигнал, а не повод молча ужать кегль
        replacement = on_empty(slide, index, len(slides)) if on_empty else [slide]
        out.extend(replacement)
        report.append({"slide": index, "chosen": None, "score": None, "alive": 0,
                       "parts": {}, "top": [], "overflow": len(replacement)})
    return {**spec, "slides": out}, report


def describe(scored, slide_no=None):
    """Человекочитаемая разбивка для отчёта: почему выбран именно этот вариант."""
    lines = []
    head = "слайд %s" % slide_no if slide_no is not None else "кандидаты"
    lines.append("%s: %d вариантов в топе" % (head, len(scored)))
    lines.append("%-4s %-16s %-26s %6s  %s" % (
        "№", "архетип", "роли", "score", "  ".join("%-9s" % k for k in WEIGHTS)))
    for i, s in enumerate(scored, start=1):
        roles = ",".join(b["role"] for b in s.slide["blocks"] if b.get("role"))
        lines.append("%-4d %-16s %-26s %6.3f  %s" % (
            i, s.slide.get("layout", "flow"), roles[:26], s.total,
            "  ".join("%-9s" % ("—" if s.parts[k] is None else "%.2f" % s.parts[k])
                      for k in WEIGHTS)))
    return "\n".join(lines)
