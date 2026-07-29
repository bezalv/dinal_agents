#!/usr/bin/env python3
"""
ДИНАЛ · ФОРМА — то, что решает движок, а не модель (CC-13 Ф2).

Граница проведена так: модель отвечает за СМЫСЛ (как порезать текст по слайдам, каким
типом блока выразить мысль, где акцент-слово, что важно), движок — за ФОРМУ (кегли,
сетка, ритм фонов, привязка). Причина не в недоверии, а в измерении: на живых прогонах
CC-12 Ф5 шесть отказов из шести были АРИФМЕТИЧЕСКИМИ — переполнение на 44 px, доминанта
1.6x вместо 2.0x, ряд шире блока. Модель не считает пиксели и не может: ни одна, ни
четыре. Всё, что решается замером, обязано решаться замером.

Что здесь делается:
- `assign_roles`   — кегли заголовков и текста подбираются ЗАМЕРОМ, а не назначаются;
- `assign_gaps`    — интервалы по закону близости + раздача свободной высоты;
- `assign_backgrounds` — ритм фонов на уровне КОЛОДЫ (тёмный — драматический ресурс);
- `strip_form_fields`  — снять поля, которые модель прислала по старой привычке, и
                         посчитать их: счётчик прямо показывает, усвоен ли новый контракт.
"""
import copy

from engine.brand import TYPE
from engine.layout import measure_block, work_rect

# Поля формы, которые модель больше не выбирает. Счётчик по ним — метрика того, врёт ли
# промпт: если через месяц модель всё ещё шлёт `span`, значит граница объявлена, но не
# усвоена.
TAKEN_FIELDS = ("col", "span", "gap", "role", "bg", "anchor")

# Шкала заголовков от крупной к мелкой.
HEADING_SCALE = ("hero", "display", "h1", "h2", "h3")
# Доминанта обязана быть вдвое крупнее следующего кегля (правило дизайн-кода MIN_DOMINANCE),
# поэтому подчинённые заголовки уводятся минимум на столько ступеней.
SUBORDINATE_STEPS = 2

# Текст: подзаголовок под заголовком — `lead`, но только если он короткий. Длинный лид
# 26-м кеглем занимает пол-слайда и выталкивает остальное; порог взят по замеру реальных
# спек, где композитор сам ставил lead почти исключительно коротким строкам.
LEAD_MAX_CHARS = 120
TEXT_DEFAULT_ROLE = "body"
# Между блоками движок ставит воздух — при подборе кегля его надо вычесть заранее,
# иначе заголовок «влезает» в расчёте и вылезает на рендере.
HEAD_RESERVE = 120.0

# Ритм фонов колоды. Светлый — база, меловой — вторичный, тёмный — редкий драматический
# ход. Это правило КОЛОДЫ: глядя на один слайд, выбрать его нельзя, поэтому модель и не
# должна была этого делать.
BG_BASE = "light"
BG_SECOND = "chalk"
BG_DRAMA = "dark"


# --------------------------------------------------------------- снятые поля

def strip_form_fields(spec):
    """Убрать поля формы из спеки. Возвращает (спека, счётчик по полям).

    Спека не мутируется. Поля не «запрещены» схемой, а просто не читаются движком —
    старые замороженные спеки остаются рабочими, и бесплатные гейты продолжают жить.
    """
    out = copy.deepcopy(spec)
    counter = {f: 0 for f in TAKEN_FIELDS}
    for slide in out.get("slides", []):
        for f in ("bg", "anchor"):
            if f in slide:
                counter[f] += 1
                del slide[f]
        for block in slide.get("blocks", []):
            for f in ("col", "span", "gap", "role"):
                if f in block:
                    counter[f] += 1
                    del block[f]
    return out, counter


# --------------------------------------------------------------- кегли

def _fits(block, role, width, height_budget):
    trial = {**block, "role": role}
    try:
        return measure_block(trial, width) <= height_budget
    except Exception:  # noqa: BLE001 — неизмеримый блок роль не выбирает
        return False


def _heading_role(block, width, height_budget):
    """Самая крупная роль, при которой заголовок помещается в отведённую высоту.

    Размер означает важность, поэтому спускаемся только вынужденно. Замер вместо
    назначения: на живых прогонах именно «крупный заголовок в три строки» был самым
    частым классом отказов.
    """
    for role in HEADING_SCALE:
        if _fits(block, role, width, height_budget):
            return role
    return HEADING_SCALE[-1]


def assign_roles(spec):
    """Проставить роли блокам там, где их нет. Роли уже заданные — уважаем (человек или
    промпт вправе настоять), но модель их больше не присылает."""
    out = copy.deepcopy(spec)
    _x, _y, work_w, work_h = work_rect()

    for slide in out.get("slides", []):
        blocks = slide.get("blocks", [])
        heads = [b for b in blocks if b.get("type") in ("heading", "number")]
        texts = [b for b in blocks if b.get("type") in ("text", "list", "card")]

        # Роли текста назначаем ПЕРВЫМИ: они не зависят от заголовка, зато заголовок
        # зависит от них. Иначе бюджет доминанты считается по фиксированной доле, и на
        # плотном слайде (заголовок + лид + служебные поля) она забирает место у того,
        # что уже есть, — ровно так методичка теряла пять слайдов из восемнадцати.
        for i, b in enumerate(texts):
            if b.get("role"):
                continue
            if b["type"] == "card":
                b["role"] = "small"
            elif b["type"] == "list":
                b["role"] = TEXT_DEFAULT_ROLE
            else:
                length = _text_length(b)
                b["role"] = "lead" if (i == 0 and heads and length <= LEAD_MAX_CHARS) \
                    else TEXT_DEFAULT_ROLE

        # Бюджет доминанты = рабочая высота минус то, что уже занято остальными блоками.
        occupied = 0.0
        for b in blocks:
            if b in heads:
                continue
            try:
                occupied += measure_block(b, work_w)
            except Exception:  # noqa: BLE001 — неизмеримый блок бюджет не двигает
                pass
        head_budget = max(TYPE["h3"]["size"] * 2.0, work_h - occupied - HEAD_RESERVE)

        for i, b in enumerate(heads):
            if b.get("role"):
                continue
            if i == 0:
                role = _heading_role(b, work_w, head_budget)
                if b["type"] == "number":
                    # у числа своя короткая шкала — оно всегда доминанта
                    role = "hero" if _fits(b, "hero", work_w, head_budget) else "display"
            else:
                # подчинённый заголовок: на две ступени ниже доминанты, чтобы иерархия
                # ПОЯВИЛАСЬ, а не сдвинулась (эту ошибку мы уже ловили в ремонте)
                top = heads[0].get("role", "h1")
                idx = HEADING_SCALE.index(top) if top in HEADING_SCALE else 1
                role = HEADING_SCALE[min(len(HEADING_SCALE) - 1, idx + SUBORDINATE_STEPS)]
                if b["type"] == "number":
                    role = "display"
            b["role"] = role

    return out


def _text_length(block):
    content = block.get("content", "")
    if isinstance(content, (list, tuple)):
        return sum(len(x) for x in content)
    return len(content or "")


# --------------------------------------------------------------- интервалы

# Закон близости: связанное ближе, разное дальше. Числа — из живых спек, где композитор
# сам ставил после заголовка 40+, между смысловыми блоками около 24.
GAP_AFTER_HEAD = 40.0
GAP_BETWEEN = 24.0
GAP_TIGHT = 16.0        # внутри пары «подпись -> её объект»
GAP_MAX_STRETCH = 72.0  # потолок растяжки, чтобы слайд не превратился в решето


def assign_gaps(spec):
    """Проставить интервалы между блоками.

    Забрать `gap` у модели и не назначить его самому — значит склеить блоки вплотную:
    контент жмётся к верхнему полю, низ слайда пустует. Критик поймал это сразу
    («текст занимает только верхнюю половину»), и он прав — это перекос, а не воздух.

    Базовый ритм ставится по смыслу, затем СВОБОДНЫЙ ОСТАТОК слайда раздаётся в
    интервалы: слайд заполняется по высоте, а не копится пустотой внизу.
    """
    out = copy.deepcopy(spec)
    _x, _y, work_w, work_h = work_rect()

    for slide in out.get("slides", []):
        blocks = slide.get("blocks", [])
        if len(blocks) < 2:
            continue
        gaps = []
        for i, b in enumerate(blocks[:-1]):
            nxt = blocks[i + 1]
            if b.get("type") in ("heading", "number"):
                gaps.append(GAP_AFTER_HEAD)
            elif b.get("type") == "eyebrow":
                gaps.append(GAP_TIGHT)          # кикер липнет к своему заголовку
            elif nxt.get("type") in ("heading", "number"):
                gaps.append(GAP_AFTER_HEAD)
            else:
                gaps.append(GAP_BETWEEN)

        # раздать остаток высоты, но только если он есть
        content = 0.0
        for b in blocks:
            try:
                content += measure_block(b, work_w)
            except Exception:  # noqa: BLE001
                pass
        leftover = work_h - content - sum(gaps)
        if leftover > 0 and gaps:
            add = min(GAP_MAX_STRETCH, leftover / len(gaps))
            gaps = [g + add for g in gaps]

        for b, g in zip(blocks, gaps):
            if "gap" not in b:
                b["gap"] = round(g, 1)
    return out


# --------------------------------------------------------------- ритм фонов

def assign_backgrounds(spec):
    """Расставить фоны ПО КОЛОДЕ.

    Тёмный слайд — драматический ресурс всей колоды: его нельзя выбирать, глядя на один
    слайд, поэтому решение принимается здесь, где видно всю последовательность. Правило:
    светлая база; меловой вторичный отмечает слайды-разделы (они узнаются по архетипу или
    по одинокому навигационному номеру); тёмный — не чаще одного, и достаётся финалу.
    """
    out = copy.deepcopy(spec)
    slides = out.get("slides", [])
    total = len(slides)
    for i, slide in enumerate(slides):
        if slide.get("bg"):
            continue
        if _is_section(slide):
            slide["bg"] = BG_SECOND
        else:
            slide["bg"] = BG_BASE

    # тёмный — ровно один и только финалу, и только если финал этого стоит (есть кнопка
    # или он последний в колоде длиннее трёх слайдов)
    if total >= 4:
        last = slides[-1]
        if not last.get("_bg_locked"):
            has_cta = any(b.get("type") == "cta" for b in last.get("blocks", []))
            if has_cta or _is_closing(last):
                last["bg"] = BG_DRAMA
    return out


def _is_section(slide):
    """Слайд-раздел: короткий навигационный номер и почти нет текста."""
    blocks = slide.get("blocks", [])
    if len(blocks) > 4:
        return False
    for b in blocks:
        text = (b.get("text") or "").strip()
        if b.get("type") in ("number", "heading") and text.isdigit() and len(text) <= 3:
            return True
    return False


def _is_closing(slide):
    """Финальный слайд: мало блоков и есть заголовок — «спасибо/что дальше»."""
    blocks = slide.get("blocks", [])
    return len(blocks) <= 4 and any(b.get("type") == "heading" for b in blocks)


# --------------------------------------------------------------- вход модуля

def apply_form(spec):
    """Полный проход формы: снять поля модели -> кегли -> фоны.

    Возвращает (спека, счётчик снятых полей). Порядок важен: роли считаются замером уже
    после того, как чужие значения убраны, иначе движок «уважал» бы их и мерил вхолостую.
    """
    spec, counter = strip_form_fields(spec)
    spec = assign_roles(spec)
    spec = assign_gaps(spec)      # забрали интервалы — обязаны их и назначить
    spec = assign_backgrounds(spec)
    return spec, counter
