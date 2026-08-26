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
from pathlib import Path
import re

from engine.brand import DOMINANCE_REQUIRED_ABOVE, MIN_DOMINANCE, TYPE
from engine.layout import nav_number_of, measure_block, work_rect
from engine.measure import slide_sizes

# Поля формы, которые модель больше не выбирает. Счётчик по ним — метрика того, врёт ли
# промпт: если через месяц модель всё ещё шлёт `span`, значит граница объявлена, но не
# усвоена.
TAKEN_FIELDS = ("col", "span", "gap", "role", "bg", "anchor")

# Блоки, у которых `role` означает НЕ ступень типошкалы (CC-23 Ф3).
_NON_TYPE_ROLE_BLOCKS = ("shot",)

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

# Тёмная ли обложка. Вынесено отдельно от структурного правила: это вопрос вкуса, а не
# устройства колоды, и решается он по листу, а не по описанию.
DARK_COVER = True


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
                # У `shot` поле `role` — это не ступень типошкалы, а РОЛЬ СКРИНШОТА
                # (улика или витрина): смысловое решение композитора, форма его не
                # назначает и снимать не вправе. Одинаковое имя, разные вещи.
                if f == "role" and block.get("type") in _NON_TYPE_ROLE_BLOCKS:
                    continue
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


# Блоки, которые НЕСУТ содержание слайда: если они есть, заголовок — навигация, а не
# главный объект. Заголовок над разбором крупнее самого разбора — перевёрнутая иерархия.
# `cta` сюда НЕ входит: кнопка — не содержание, а действие. На финальном слайде
# («Хотите, чтобы так было у вас?» + кнопка) заголовок и есть объект.
_BODY_TYPES = ("fields", "steps", "list", "card", "kpi_row", "shot", "image", "bars", "table", "progress")
# Блоки-ДОКАЗАТЕЛЬСТВА: ради них слайд и существует.
_EVIDENCE_TYPES = ("number", "kpi_row")

# Стартовая роль заголовка по ФУНКЦИИ, а не по максимуму влезания.
ROLE_STATEMENT = "display"   # слайд-заявление: одна мысль, воздух, заголовок и есть объект
ROLE_OVER_BODY = "h2"        # заголовок над разбором: навигация, подчинён содержанию
ROLE_UNDER_EVIDENCE = "h3"   # на слайде с числом-доказательством заголовок ещё тише
ROLE_MARK = "hero"           # заголовок-МЕТКА: номер раздела, имя метода — крупная засечка

# Метка — это не короткая фраза, а слово-знак: «01», «ТРАКТ». Длинная фраза кеглем hero
# превращается в стену текста, поэтому приём открыт только очень коротким заголовкам.
MARK_MAX_CHARS = 16

# Заголовок обязан оставаться заголовком: рядом с лидом 26 px заголовок h2 (44) даёт
# отношение 1.7 — движок такой слайд роняет, а ремонт «чинил» его, опуская заголовок до
# 28 px, где проверка доминанты выключается по DOMINANCE_REQUIRED_ABOVE. Формально чисто,
# фактически плоскость. Поэтому разрыв здесь тот же, что требует движок: заголовок вдвое
# крупнее текста. Уступает ТЕКСТ — заголовок поднять нельзя, сверху его держит
# доказательство (58 px KPI против 44 px заголовка — это уже 1.3).
HEAD_OVER_TEXT = MIN_DOMINANCE
_TEXT_ROLE_TYPES = ("text", "list")
TEXT_QUIET_ROLE = "body"
# Блоки, чья зона диктуется пропорцией картинки, а не типографикой.
_MEDIA_TYPES = ("shot", "image")


def _is_mark(block):
    """Заголовок-метка: номер раздела или короткое имя, живущее как знак, а не как фраза."""
    text = (block.get("text") or "").strip()
    return bool(text) and len(text) <= MARK_MAX_CHARS and " " not in text.strip()


def _keep_heading_above_text(blocks):
    """Согласовать текст с заголовком, если заголовок вынужденно тих.

    Правится текст, а не заголовок: заголовок уже зажат между доказательством сверху
    (оно обязано быть вдвое крупнее) и абзацем снизу. Единственная свободная переменная —
    кегль текста.
    """
    heads = [b for b in blocks if b.get("type") == "heading" and b.get("role") in TYPE]
    if not heads:
        return
    top = min(TYPE[b["role"]]["size"] for b in heads)
    for b in blocks:
        if b.get("type") not in _TEXT_ROLE_TYPES or b.get("role") not in TYPE:
            continue
        if TYPE[b["role"]]["size"] * HEAD_OVER_TEXT > top:
            b["role"] = TEXT_QUIET_ROLE


def _heading_floor(slide, index, total, photos_dir="."):
    """Ниже какой роли нельзя опускать заголовок: см. `repair._heading_floor`.

    Тот же вопрос, что решает ремонт, только раньше — на этапе формы. Понижать заголовок
    «потому что не влезает» можно лишь пока доминанту есть кому принять; иначе слайд
    выходит формально чистым (проверка отключается ниже DOMINANCE_REQUIRED_ABOVE) и
    фактически плоским. Не влезает — это задача воздуха и раскладки, а не иерархии.

    ИСКЛЮЧЕНИЕ — слайды с медиа. Там зону диктует пропорция скриншота, и заголовок h2
    упирается не в высоту, а в чужую зону: на слайдах 05/12/15 sell пол приводил ровно к
    тому же тихому заголовку, только через ремонт (чистота 94% -> 78% при том же
    результате). Пока живёт долг медиа-зоны (plans/handoffs/DEBT_deck-media-zone-
    readability.md), правило иерархии там невыполнимо — и притворяться иначе значит
    гонять ремонт вхолостую. Ремонт при этом остаётся защищён своим полом: он уступает
    его лишь последней ступенью, доказав, что иначе слайд не ложится.
    """
    if any(b.get("type") in _MEDIA_TYPES for b in slide.get("blocks", [])):
        return None
    probe = copy.deepcopy(slide)
    for b in probe.get("blocks", []):
        if b.get("type") == "heading":
            b["role"] = HEADING_SCALE[-1]
    try:
        sizes = slide_sizes(probe, index, total, photos_dir)
    except Exception:  # noqa: BLE001 — неизмеримый слайд права понижать не даёт
        return None
    floor_size = TYPE[HEADING_SCALE[-1]]["size"]
    if any(s >= DOMINANCE_REQUIRED_ABOVE for s in sizes if s > floor_size):
        return None
    keep = [r for r in HEADING_SCALE if TYPE[r]["size"] >= DOMINANCE_REQUIRED_ABOVE]
    return keep[-1] if keep else None


def _heading_role(block, width, height_budget, slide_blocks=(), floor=None):
    """Роль заголовка ПО ФУНКЦИИ блока на слайде, затем проверка на влезание.

    Раньше бралась «самая крупная роль, при которой заголовок влезает». Это максимизация,
    а не иерархия: влезание — ОГРАНИЧЕНИЕ, а не цель. Пока роль ставила модель, она
    интуитивно не раздувала заголовок над доказательством; забрав поле, мы заменили её
    суждение максимумом — и заголовок начал весить больше того, ради чего слайд сделан
    («Техника продаж... И это видно в цифрах» набран в четыре строки, а сами цифры идут
    обычным текстом).

    Функция определяется составом слайда:
    - есть числовое доказательство -> заголовок тише всех: главное здесь число;
    - есть содержательные блоки (разбор, шаги, пруф) -> заголовок навигационный;
    - ничего этого нет -> слайд-заявление, заголовок и ЕСТЬ объект, его можно крупно.
    """
    types = {b.get("type") for b in slide_blocks}
    if types & set(_EVIDENCE_TYPES):
        start = ROLE_UNDER_EVIDENCE
    elif _is_mark(block):
        start = ROLE_MARK
    elif types & set(_BODY_TYPES):
        start = ROLE_OVER_BODY
    else:
        start = ROLE_STATEMENT

    # Влезание — ограничение: от стартовой роли спускаемся, но никогда не поднимаемся.
    # Пол иерархии сильнее влезания: если доминанту принять некому, заголовок остаётся
    # заголовком, а тесноту разбирают воздух, раскладка и — в крайнем случае — ремонт.
    scale = HEADING_SCALE[HEADING_SCALE.index(start):]
    if floor in scale:
        scale = scale[:scale.index(floor) + 1]
    for role in scale:
        if _fits(block, role, width, height_budget):
            return role
    return scale[-1]


def assign_roles(spec, photos_dir="."):
    """Проставить роли блокам там, где их нет. Роли уже заданные — уважаем (человек или
    промпт вправе настоять), но модель их больше не присылает."""
    out = copy.deepcopy(spec)
    _x, _y, work_w, work_h = work_rect()
    total = len(out.get("slides", []))

    for index, slide in enumerate(out.get("slides", []), start=1):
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
                role = _heading_role(b, work_w, head_budget, blocks,
                                     _heading_floor(slide, index, total, photos_dir))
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

        _keep_evidence_dominant(blocks)
        _keep_heading_above_text(blocks)

    return out


def _keep_evidence_dominant(blocks):
    """Число-доказательство не может быть визуально слабее заголовка (CC-13 Ф2б).

    Заголовок не главный по умолчанию: главное то, что несёт доказательство. Ровно этот
    принцип человек применил на сверке 6-на-6, выделив сумму среди четырёх цифр, — здесь
    он же на уровень выше: не «какое из чисел главное», а «число важнее заголовка».
    """
    numbers = [b for b in blocks if b.get("type") == "number" and b.get("role")]
    heads = [b for b in blocks if b.get("type") == "heading" and b.get("role")]
    if not numbers or not heads:
        return
    sizes = [TYPE[b["role"]]["size"] for b in numbers if b["role"] in TYPE]
    if not sizes:
        return
    top_number = max(sizes)
    for h in heads:
        if h["role"] not in TYPE:
            continue
        # заголовок обязан быть заметно мельче числа, иначе доказательство не читается
        while TYPE[h["role"]]["size"] * 1.5 > top_number:
            i = HEADING_SCALE.index(h["role"])
            if i >= len(HEADING_SCALE) - 1:
                break
            h["role"] = HEADING_SCALE[i + 1]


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

def assign_backgrounds(spec, chapter_edges=True, dark_cover=DARK_COVER):
    """Расставить фоны ПО КОЛОДЕ.

    Тёмный слайд — драматический ресурс всей колоды: его нельзя выбирать, глядя на один
    слайд, поэтому решение принимается здесь, где видно всю последовательность.

    Правило структурное (CC-36, приём чужой системы): тёмными становятся ГРАНИЦЫ ГЛАВ —
    обложка, слайды-разделы и финал. Тогда колода читается как «глава — содержание —
    глава», и зритель понимает, где он находится, не считая слайды. Плюс кульминация
    (CC-24): самое сильное доказательство остаётся тёмным независимо от структуры.

    Меловой продолжает разбавлять ВНУТРИ глав: он вторичный фон, а не граница.

    До этого правило было счётным — «тёмный ровно один, и достаётся финалу». Оно писалось
    под колоду в восемнадцать слайдов и на двадцати пяти давало пробеги по пять белых
    подряд: границы глав ничем не отличались от их середины.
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

    if chapter_edges:
        # ГРАНИЦЫ ГЛАВ. Обложка и финал — по позиции, разделы — по навигационному номеру
        # (тем же разбором, которым их узнаёт `_is_section`).
        for index, slide in enumerate(slides):
            if slide.get("_bg_locked"):
                continue
            if total >= 4 and index == total - 1:
                slide["bg"] = BG_DRAMA
            elif total >= 4 and index == 0:
                # Обложка — граница главы формально, но она же лицо колоды. Тёмная даёт
                # эффектный вход, светлая — узнаваемый фирменный: решение владельца, не
                # движка, поэтому вынесено флагом и показано листом (CC-36).
                if dark_cover:
                    slide["bg"] = BG_DRAMA
            elif _is_section(slide):
                slide["bg"] = BG_DRAMA
    else:
        # Прежнее счётное правило: тёмный достаётся только финалу.
        if total >= 4:
            last = slides[-1]
            if not last.get("_bg_locked"):
                has_cta = any(b.get("type") == "cta" for b in last.get("blocks", []))
                if has_cta or _is_closing(last):
                    last["bg"] = BG_DRAMA

    # КУЛЬМИНАЦИЯ (CC-24): самое сильное доказательство колоды тёмное независимо от того,
    # где проходят границы глав.
    if total >= LONG_DECK and not any(s.get("_bg_locked") for s in slides):
        peak = _climax_index(slides)
        if peak is not None:
            slides[peak]["bg"] = BG_DRAMA

    _break_white_runs(slides)
    return out


# Колода, начиная с которой одного тёмного акцента мало.
LONG_DECK = 19
# Сколько белых подряд ещё читается как воздух, а не как однообразие.
MAX_WHITE_RUN = 4


def _climax_index(slides):
    """Слайд-кульминация: самое сильное ДОКАЗАТЕЛЬСТВО колоды.

    Не номер и не «середина»: кульминация — там, где стоит крупная цифра результата.
    Выбираем слайд с самым большим числом среди тех, где число само является доминантой
    (блок `number`), и только во второй половине колоды — до этого доказывать ещё нечего.
    Финал исключён: он уже тёмный.
    """
    best, best_value = None, 0.0
    for i, slide in enumerate(slides[:-1]):
        if i < len(slides) // 2:
            continue
        for block in slide.get("blocks", []):
            if block.get("type") != "number":
                continue
            digits = re.sub(r"[^\d]", "", block.get("text") or "")
            value = float(digits) if digits else 0.0
            if value > best_value:
                best, best_value = i, value
    return best


def _break_white_runs(slides):
    """Разбавить длинные пробеги белого меловым — на ГРАНИЦАХ смысловых серий.

    Механическое «каждый пятый меловой» дало бы полосатость. Границу серии видно по
    кикеру: смена раздела — законное место для смены поверхности.
    """
    run = 0
    previous_kicker = None
    for slide in slides:
        kicker = next((b.get("text") for b in slide.get("blocks", [])
                       if b.get("type") == "eyebrow"), None)
        starts_series = bool(kicker) and kicker != previous_kicker
        previous_kicker = kicker or previous_kicker

        if slide.get("bg") != BG_BASE:
            run = 0
            continue
        run += 1
        if run > MAX_WHITE_RUN and starts_series:
            slide["bg"] = BG_SECOND
            run = 0


def _is_section(slide):
    """Слайд-раздел: короткий навигационный номер и почти нет текста."""
    blocks = slide.get("blocks", [])
    if len(blocks) > 4:
        return False
    for b in blocks:
        text = (b.get("text") or "").strip()
        if b.get("type") not in ("number", "heading") or not text:
            continue
        # Номер отдельным блоком («01») или склеенный с названием («01 Дашборды CRM») —
        # это один и тот же слайд-отбивка. Признак не должен зависеть от того, как
        # композитор решил записать заголовок.
        if nav_number_of(text) is not None:
            return True
    return False


def _is_closing(slide):
    """Финальный слайд: мало блоков и есть заголовок — «спасибо/что дальше»."""
    blocks = slide.get("blocks", [])
    return len(blocks) <= 4 and any(b.get("type") == "heading" for b in blocks)


# --------------------------------------------------------------- вход модуля

# Блоки, которые делают скриншот УЛИКОЙ: рядом есть своя цифра, и она — главное.
_NUMERIC_BLOCKS = ("number", "kpi_row")

# Панорамный скриншот: шире высоты во столько раз, что в боковой зоне превращается
# в полоску. Замер кульминации: зона `aside` 553 px, пропорция 3.35 -> высота 165 px
# при минимуме читаемой рамки 150. Формально проходит, глазами — лента, потерянная
# в углу. Такому скриншоту место во всю ширину, а не сбоку.
PANORAMIC_RATIO = 3.0


def _shot_ratio(source, photos_dir):
    path = Path(photos_dir or ".") / str(source)
    if not path.exists():
        return None
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.width / im.height if im.height else None
    except Exception:  # noqa: BLE001 — нечитаемый файл роль не меняет
        return None


def validate_shot_roles(spec, photos_dir="."):
    """Роль скриншота: выбор модели — подсказка, решение — за движком.

    Правило: если рядом со скриншотом на слайде НЕТ ни крупного числа, ни ряда цифр, он
    не может быть уликой. Улика доказывает уже сказанное; когда сказать нечего, кроме неё
    самой, «улика» превращается в картинку в углу, вокруг которой пусто. Такой скриншот
    повышается до витрины: он и есть содержание слайда.

    Зеркало правила CC-13 Ф2в про заголовок: нельзя освобождать место для доминанты,
    которой нет, — и нельзя ужимать в улику то, что на слайде единственное содержание.
    """
    out = copy.deepcopy(spec)
    for slide in out.get("slides", []):
        blocks = slide.get("blocks", [])
        alone = not any(b.get("type") in _NUMERIC_BLOCKS for b in blocks)
        for block in blocks:
            if block.get("type") != "shot":
                continue
            ratio = _shot_ratio(block.get("source"), photos_dir)
            panoramic = ratio is not None and ratio >= PANORAMIC_RATIO
            # Диаграмма — ИСТОЧНИК чисел слайда, а не их подтверждение (CC-33): рядом
            # стоящий `kpi_row` списан с неё же, и «доказательство» тут не работает.
            # Снимки интерфейса продолжают жить по правилу CC-25.
            from_chart = block.get("origin") == "chart"
            if alone or panoramic or from_chart:
                block["role"] = "showcase"
    return out


def apply_form(spec, photos_dir="."):
    """Полный проход формы: снять поля модели -> кегли -> фоны.

    Возвращает (спека, счётчик снятых полей). Порядок важен: роли считаются замером уже
    после того, как чужие значения убраны, иначе движок «уважал» бы их и мерил вхолостую.
    """
    spec, counter = strip_form_fields(spec)
    spec = assign_roles(spec, photos_dir)
    spec = assign_gaps(spec)      # забрали интервалы — обязаны их и назначить
    spec = assign_backgrounds(spec)
    spec = validate_shot_roles(spec, photos_dir)
    return spec, counter
