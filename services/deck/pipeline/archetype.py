"""
ДИНАЛ · выбор композиционного архетипа КОДОМ (CC-12 Ф4).

Зачем кодом, а не промптом. Геометрию Ф3 уже доказала: движок дотягивает до ручной
вёрстки. Осталась вторая половина вопроса — попадает ли АВТОВЫБОР в смысл. Если бы
архетип выбирали и код, и модель одновременно, при плохом результате мы бы не знали,
кто виноват, и вся развилка «движок или композитор» схлопнулась бы. Поэтому здесь
единственный источник решения; поле `layout`, пришедшее из спеки, уважается как есть
(человек или будущий промпт вправе настоять), но сам этот модуль модель не спрашивает.

Три шага на слайд:
  1. ФОРМА КОНТЕНТА -> упорядоченный список уместных архетипов (`candidates_for`).
     Список, а не один вариант: анти-монотонности нужен запас осмысленных ходов.
  2. АНТИ-МОНОТОННОСТЬ: если первый кандидат уже идёт подряд MAX_RUN раз, берётся
     следующий УМЕСТНЫЙ, а не случайный — чередование ради цифры даёт зелёную метрику
     при бессмысленной колоде.
  3. ПРОВЕРКА: выбранный архетип прогоняется валидатором движка (бесплатно, локально)
     и при нарушении дизайн-кода деградирует по лестнице до `flow`. Выбор не может
     сломать слайд — худший исход равен сегодняшнему потоку.

Каждое решение возвращает ПРИЧИНУ человеческим текстом. Она не для логов: без неё
проверить осмысленность выбора можно только пересчитав счётчик разнообразия, а он
одинаково зелёный и для осмысленной колоды, и для механического чередования.
"""
import copy

from engine.brand import (
    MARGIN, SLIDE_W, TYPE, CompositionError, text_line_width,
)
from engine.layout import (
    nav_number_of,
    ARCHETYPE_FALLBACK, ARCHETYPE_SLOTS, SPLIT_RATIOS, image_aspect, kpi_role,
    layout_issues, resolve_layout, resolve_zones,
)
from engine.measure import validate_slide

# Сколько слайдов подряд один архетип — ещё ритм, а не монотонность. Три одинаковых
# подряд читаются как раздел («серия шагов»), четвёртый — как отсутствие вёрстки.
MAX_RUN = 3

# Число из ≤ этого числа знаков — НАВИГАЦИОННОЕ («01», «03»), а не величина. Оно про
# «где мы в рассказе», и его место — гигантская подложка раздела, а не строка текста.
NAV_NUMBER_LEN = 3

# Пропорция, с которой скриншот считается ШИРОКИМ и требует полной ширины слайда.
# Медиана реальных скринов ДИНАЛа — 1.86, боковая зона имеет 1.20: всё, что заметно
# шире зоны, в ней «худеет» до полоски.
WIDE_IMAGE_AR = 1.7

# Блоки, которые всегда уезжают в медиа-зону, если архетип её имеет.
_MEDIA_TYPES = ("shot", "image")
# Блоки-шапки полосового архетипа.
_HEAD_TYPES = ("eyebrow", "heading")


class Choice:
    """Решение по одному слайду: что выбрано, почему и откуда."""

    __slots__ = ("index", "archetype", "params", "reason", "source", "degraded_from")

    def __init__(self, index, archetype, params, reason, source, degraded_from=None):
        self.index = index
        self.archetype = archetype
        self.params = params
        self.reason = reason
        self.source = source
        self.degraded_from = degraded_from

    def as_row(self):
        note = self.reason
        if self.degraded_from:
            note += f"; {self.degraded_from} не разложился — деградация"
        return {"slide": self.index, "archetype": self.archetype,
                "source": self.source, "why": note}


# ------------------------------------------------------------------ форма контента

class Shape:
    """Форма контента слайда — то, ЧТО на нём лежит, без единого слова о том, как это
    рисовать. Правила ниже читают только её."""

    def __init__(self, slide, index, total):
        blocks = slide.get("blocks", [])
        self.types = [b.get("type") for b in blocks]
        self.blocks = blocks
        self.bg = slide.get("bg", "light")
        self.index = index
        self.is_first = index == 1
        self.is_last = index == total
        self.media = [b for b in blocks if b.get("type") in _MEDIA_TYPES]
        self.numbers = [b for b in blocks if b.get("type") == "number"]
        self.has_kpi = "kpi_row" in self.types
        # Блок, объявивший слот перечня, — сигнал формы: это слайд-раздел с оглавлением.
        self.has_agenda = any(b.get("slot") == "agenda" for b in slide.get("blocks", []))
        self.has_cta = "cta" in self.types
        self.has_fields = "fields" in self.types
        self.has_steps = "steps" in self.types
        self.headings = [b for b in blocks if b.get("type") == "heading"]
        self.text_blocks = [b for b in blocks
                            if b.get("type") in ("text", "list", "card")]

    @property
    def nav_number(self):
        """Навигационный номер раздела («01»), если он на слайде есть.

        Ищем и среди `number`, и среди КРУПНЫХ заголовков: живой композитор оформляет
        «01» то числом, то заголовком, и от этого выбора смысл слайда не меняется —
        а правило, смотревшее только на `number`, теряло целый архетип раздела.
        """
        for b in self.numbers:
            text = (b.get("text") or "").strip()
            if text and len(text) <= NAV_NUMBER_LEN:
                return text
        for b in self.headings:
            text = (b.get("text") or "").strip()
            # Номер может быть склеен с названием раздела — «01 Дашборды CRM». Живой
            # прогон CC-23в показал именно такую запись: раздел переставал узнаваться,
            # и вместе с ним пропадали и цифра-подложка, и меловой фон отбивки.
            lead = nav_number_of(text, NAV_NUMBER_LEN)
            if lead is not None and b.get("role") in ("hero", "display"):
                return lead
            if (text.isdigit() and len(text) <= NAV_NUMBER_LEN
                    and b.get("role") in ("hero", "display")):
                return text
        return None

    @property
    def media_aspect(self):
        """Пропорция первого скриншота слайда — форма картинки, а не её тема."""
        for b in self.media:
            ar = image_aspect(b.get("source"))
            if ar:
                return ar
        return None

    @property
    def big_value(self):
        """Крупная величина (сумма, метрика) — число, которое НЕ навигационное."""
        for b in self.numbers:
            text = (b.get("text") or "").strip()
            if len(text) > NAV_NUMBER_LEN:
                return text
        return None

    def __str__(self):
        return "+".join(self.types)


# ------------------------------------------------------------------ правила выбора
# Каждое правило возвращает (кандидаты, причина). Порядок правил — от самой конкретной
# формы к самой общей; первое совпавшее выигрывает.

def candidates_for(shape):
    if shape.has_agenda:
        # Перечень тем главы (CC-36) требует раскладки с правой колонкой: в потоке он
        # превращается в обычный список под лидом, и раздел перестаёт быть разделом.
        return (["backdrop-number", "full-number"],
                "на разделе объявлен перечень тем главы: ему нужна правая колонка")

    if shape.has_cta:
        # Финал с кнопкой: плашка тяжёлая, и в узкой зоне героя она упирается в логотип.
        return ["flow"], "есть кнопка-призыв: финалу нужна полная высота под плашку"

    if shape.has_kpi:
        return ["kpi-band", "flow"], "ряд KPI-цифр: три полосы — заголовок, цифры, вывод"

    if shape.nav_number and not shape.media:
        return (["backdrop-number", "full-number", "flow"],
                f"навигационный номер «{shape.nav_number}» и ни одной картинки: "
                f"это разделитель рассказа — номер уходит в гигантскую подложку")

    if shape.media and shape.big_value:
        # Форма скриншота решает и здесь. Панорамный пруф в боковой зоне вырождается
        # в ленту (замер кульминации: зона 553 px, пропорция 3.35 -> высота 165 px), и
        # доказательство теряется в углу. Такому слайду нужна раскладка «цифра сверху,
        # пруф во всю ширину под ней» — тогда и величина герой, и пруф читается.
        ar = shape.media_aspect
        if ar and ar >= WIDE_IMAGE_AR:
            return (["board", "panel", "split", "flow"],
                    f"величина «{shape.big_value}» и панорамный скриншот ({ar:.1f}:1): "
                    f"цифра держит верх, пруф забирает всю ширину под ней")
        return (["panel", "split", "flow"],
                f"величина «{shape.big_value}» рядом со скриншотом: доказательство — "
                f"плита выделяет цифру, пруф живёт в своей зоне")

    if shape.media:
        # Форма САМОГО скриншота решает, куда его класть. Широкий пруф (медиана реальных
        # скринов — 1.86) в боковой зоне (1.20) вырождается в полоску среди белого поля:
        # ему нужна полная ширина. Узкий/квадратный, наоборот, нормально живёт сбоку.
        ar = shape.media_aspect
        if ar and ar >= WIDE_IMAGE_AR:
            return (["board", "split", "flow"],
                    f"широкий скриншот ({ar:.1f}:1): в боковой зоне он превратится в "
                    f"полоску — отдаём ему всю ширину под заголовком")
        return (["split", "panel", "flow"],
                "скриншот при тексте: медиа-зона напротив колонки текста")

    if shape.big_value and len(shape.text_blocks) <= 1 and not shape.has_fields:
        return (["full-number", "backdrop-number", "flow"],
                f"величина «{shape.big_value}» почти без текста: цифра-герой")

    if shape.is_first:
        return (["hero", "flow"],
                "титул: широкий заголовок с воздухом, знак в обрез")

    if len(shape.blocks) == 1 and shape.headings:
        return (["hero", "flow"],
                "одинокий заголовок — слайд-заявление, ему нужен воздух, а не поток")

    if shape.has_fields or shape.has_steps:
        # Рабочая лошадь методички: метка + заголовок + лид + служебные поля. Именно
        # эта форма идёт десятками подряд, поэтому запас ходов здесь важнее всего.
        # Плита — светлый приём: на угольном фоне она превращается в резкую заплату,
        # поэтому предлагается только на светлой базе. Фоны в методичке чередуются,
        # так что ритм «плита / без плиты» получается из самого материала.
        options = ["flow", "split", "hero"]
        if shape.bg in ("light", "chalk"):
            options.insert(2, "panel")
        return (options,
                "заголовок с разбором (поля/шаги): вертикальный разбор мысли")

    return ["flow", "hero"], "обычный текстовый слайд"


# ------------------------------------------------- применение архетипа к слайду

def _params_for(archetype, shape):
    params = {}
    if archetype == "backdrop-number" and shape.nav_number:
        params["glyph"] = shape.nav_number
        # Знак здесь НЕ навязываем. Цветной угловой знак — акцентная масса, и на слайде,
        # где декор уже держит цифра-подложка, он становится вторым центром внимания:
        # тихий раздел превращается в шум. Режим знака остаётся тем, что у слайда есть
        # (у разделов это бледный крупный `bleed`), — ровно как было до архетипов.
    if archetype == "panel":
        params["fill"] = "chalk"
    if archetype == "hero" and shape.is_first:
        params["mark"] = "bleed"
    return params


def _before_kpi(slide, block):
    """Стоит ли блок ДО ряда цифр в исходном порядке автора."""
    blocks = slide["blocks"]
    kpi_i = next((i for i, b in enumerate(blocks) if b.get("type") == "kpi_row"), None)
    if kpi_i is None:
        return False
    return blocks.index(block) < kpi_i


def _assign_slots(slide, archetype, shape):
    """Разложить блоки по именованным зонам архетипа. Без этого шага архетип
    бессмыслен: всё уедет в слот по умолчанию и композиция схлопнется в поток."""
    slots = ARCHETYPE_SLOTS[archetype]
    # Что уезжает в медиа-зону, когда медиа нет. Без этого `split`/`panel` были живыми
    # только для слайдов со скриншотом, а главная форма методички («заголовок + разбор»,
    # десятки слайдов подряд) не имела ни одного альтернативного архетипа и ложилась
    # сплошным потоком. Разбор в правой зоне — не трюк ради разнообразия: служебные поля
    # рядом с мыслью читаются как её расшифровка, а не как продолжение текста.
    media_slot = "aside" if "aside" in slots else ("media" if "media" in slots else None)
    aside_type = None
    if media_slot:
        types_present = [b.get("type") for b in slide["blocks"]]
        if any(t in _MEDIA_TYPES for t in types_present):
            aside_type = _MEDIA_TYPES
        else:
            aside_type = next((("fields",) for t in types_present if t == "fields"),
                              None) or \
                next(((t,) for t in types_present if t in ("steps", "list", "card")), None)

    for block in slide["blocks"]:
        # Перечень тем главы (CC-36) — единственный слот, который объявляет КОМПОЗИТОР:
        # это смысловое решение («вот что внутри главы»), а не раскладка. Остальные слоты
        # раздаёт архетип, поэтому чужие значения снимаются.
        if block.get("slot") != "agenda":
            block.pop("slot", None)
        t = block.get("type")

        # СЕТКА ЛОКАЛЬНА К ЗОНЕ. `span: 6`, выставленный композитором для рабочей области
        # (558px), в зоне `split` означает 233px — половину и без того узкой колонки.
        # Значения приехали из другого контекста и там же потеряли смысл, поэтому смена
        # архетипа обязана их снять: кто назначает зону, тот и отвечает за сетку в ней.
        if archetype != "flow":
            block.pop("col", None)
            block.pop("span", None)

        if aside_type and t in aside_type:
            block["slot"] = media_slot
            # `region: right` — легаси-способ вынести скрин вправо (CC-06) МИМО потока.
            # В архетипе с медиа-зоной это делает сама зона, а два механизма разом
            # дают рамку, нарисованную по старым координатам в обход слота.
            if block.get("region") == "right":
                block.pop("region")
        elif archetype == "kpi-band":
            # Полосы идут по ПОРЯДКУ рассказа: всё, что автор поставил ДО ряда цифр, —
            # это подводка (шапка), после — вывод (подвал). Раньше сюда смотрел только
            # ТИП блока, и лид-абзац из подводки уезжал в подвал к выводу: подвал
            # переполнялся, а шапка пустовала.
            if t == "kpi_row":
                block["slot"] = "kpi"
            elif t in _HEAD_TYPES:
                block["slot"] = "head"
            else:
                block["slot"] = "head" if _before_kpi(slide, block) else "foot"


def _fit_ratio(slide, archetype, shape):
    """Долю разделителя выбирает ЗАМЕР, а не вкус.

    Два условия, оба вычисляемые: крупная величина обязана поместиться в строку (иначе
    сумма переносится и разваливается), а стек основной зоны — по высоте (узкая колонка
    гонит текст в лишние строки, и слайд вылезает за поля). Берётся самая узкая доля,
    при которой оба условия выполнены: широкая половина отбирает место у медиа-зоны,
    поэтому расширяем ровно настолько, насколько нужно.
    """
    if archetype not in ("split", "panel"):
        return None
    role = next((b.get("role", "display") for b in shape.numbers
                 if (b.get("text") or "").strip() == shape.big_value), "display")
    for ratio in SPLIT_RATIOS:
        trial = {**slide, "layout": archetype,
                 "params": {**(slide.get("params") or {}), "ratio": ratio}}
        _assign_slots(trial, archetype, shape)
        main = resolve_zones(trial)["main"]
        if shape.big_value and text_line_width(shape.big_value, role) > main.w:
            continue
        items = [it for it in resolve_layout(trial)
                 if it.kind == "flow" and it.zone.slot == "main"]
        if not items:
            return ratio
        stack = max(it.y + it.h for it in items) - min(it.y for it in items)
        if stack <= main.h:
            return ratio
    return SPLIT_RATIOS[-1]


# Потолок роли заголовка внутри архетипа. Это свойство ФОРМЫ, а не текста: в полосе
# высотой 155 px заголовок кеглем 92 занимает три строки и вываливается за неё вместе
# со всей полосой. Композитор масштаб не выбирает — зона его и диктует.
_HEADING_CAP = {"kpi-band": "h2", "board": "h2"}
_HEADING_ORDER = ["hero", "display", "h1", "h2", "h3"]


def _cap_headings(slide, archetype):
    cap = _HEADING_CAP.get(archetype)
    if not cap:
        return
    if archetype == "kpi-band":
        # На слайде-полосе доминанта — ЦИФРЫ, заголовок им подчинён. Поэтому его кегль
        # следует за фактической ступенью ряда: три длинные суммы спускаются до 58 px,
        # и заголовок 44 px даёт иерархию 1.3x вместо 2.0x — слайд без главного.
        row = next((b for b in slide["blocks"] if b.get("type") == "kpi_row"), None)
        if row is not None:
            zone_w = SLIDE_W - 2 * MARGIN
            size = TYPE[kpi_role(row, zone_w)]["size"]
            for role in _HEADING_ORDER:
                if TYPE[role]["size"] * 2 <= size:
                    cap = role
                    break
            else:
                cap = _HEADING_ORDER[-1]
    limit = _HEADING_ORDER.index(cap)
    for b in slide["blocks"]:
        if b.get("type") == "heading" and b.get("role") in _HEADING_ORDER:
            if _HEADING_ORDER.index(b["role"]) < limit:
                b["role"] = cap


def apply_archetype(slide, archetype, shape):
    """Копия слайда с проставленным архетипом, слотами и параметрами."""
    out = copy.deepcopy(slide)
    out["layout"] = archetype
    _cap_headings(out, archetype)
    params = _params_for(archetype, shape)
    ratio = _fit_ratio(out, archetype, shape)
    if ratio is not None:
        params["ratio"] = ratio
    if params:
        out["params"] = {**(out.get("params") or {}), **params}
    elif "params" in out:
        del out["params"]
    _assign_slots(out, archetype, shape)
    return out


# ------------------------------------------------------------------ анти-монотонность

def _run_length(history, key):
    """Сколько раз подряд этот вариант уже стоит в конце колоды.

    Считается по АРХЕТИПУ: именно смена раскладки — то, чем этот модуль управляет.
    Фон приходит из спеки и в решение не входит, поэтому мешать его сюда нельзя: если
    учитывать пару (архетип, фон), чередование фонов будет вечно обрывать серию и
    анти-монотонность не сработает ни разу. Визуальный ритм фонов — отдельная метрика
    отчёта (`diversity_report`), а не оправдание одинаковой раскладки.
    """
    run = 0
    for prev in reversed(history):
        if prev != key:
            break
        run += 1
    return run


def _pick(candidates, history):
    """Первый кандидат, не продолжающий слишком длинную серию.

    Выбор идёт по списку УМЕСТНЫХ вариантов: монотонность лечится сменой на другой
    подходящий архетип, а не случайным. Если уместных больше не осталось — серия
    продолжается: лучше честный повтор, чем композиция не по смыслу.
    """
    run = _run_length(history, candidates[0])
    if run < MAX_RUN:
        return candidates[0], None
    for alt in candidates[1:]:
        if alt != candidates[0]:
            return alt, (f"{candidates[0]} шёл подряд {run} раз — взят следующий "
                         f"уместный вариант")
    return candidates[0], f"{candidates[0]} шёл подряд {run} раз, но замены по смыслу нет"


def _fits(slide, archetype, shape, index, total, photos_dir):
    """Подходит ли архетип ЭТОМУ слайду.

    Двойная планка сознательно. `validate_slide` — дизайн-код движка (поля, воздух,
    доминанта): его нарушать нельзя никому. `layout_issues` — геометрия зон: контент
    обязан помещаться в СВОЙ слот и не лезть на служебный слой. Вторая проверка для
    чужих спек остаётся advisory (пороги ещё калибруются), но для СОБСТВЕННОГО решения
    она жёсткая: предлагать зону, в которую контент не влезает, — это и есть выбор
    не по смыслу, а по счётчику.
    """
    trial = apply_archetype(slide, archetype, shape)

    # Смысловая планка: в главной зоне обязано остаться СОДЕРЖАНИЕ, а не один кикер.
    # Если весь контент уехал в правую зону, слева получается пустая колонка с меткой —
    # формально валидная композиция, глазами — брошенный слайд.
    if {"aside", "media"} & set(ARCHETYPE_SLOTS[archetype]):
        main_types = {b.get("type") for b in trial["blocks"]
                      if b.get("slot") not in ("aside", "media")}
        if not (main_types - {"eyebrow", "rule", "hairline"}):
            return False

    try:
        validate_slide(trial, index, total, photos_dir)
    except CompositionError:
        return False
    except Exception:  # noqa: BLE001 — чужая беда (нет фото и т.п.) не наша
        pass
    return not layout_issues(trial, index=index, total=total)


def _degradation_chain(archetype):
    chain, seen = [], set()
    cur = ARCHETYPE_FALLBACK.get(archetype)
    while cur and cur not in seen:
        chain.append(cur)
        seen.add(cur)
        cur = ARCHETYPE_FALLBACK.get(cur)
    return chain


# ------------------------------------------------------------------ вход модуля

def assign_archetypes(spec, photos_dir=".", verbose=False):
    """Проставить архетипы всей колоде. Возвращает (спека, список Choice).

    Спека не мутируется: возвращается новая. Слайды с уже заданным `layout` не трогаются
    — решение человека или промпта старше решения этого модуля.
    """
    slides = spec.get("slides", [])
    total = len(slides)
    out_slides, choices, history = [], [], []

    for i, slide in enumerate(slides, 1):
        if slide.get("layout"):
            out_slides.append(copy.deepcopy(slide))
            history.append(slide["layout"])
            choices.append(Choice(i, slide["layout"], slide.get("params"),
                                  "архетип задан в спеке — решение уважается как есть",
                                  source="спека"))
            continue

        shape = Shape(slide, i, total)
        candidates, reason = candidates_for(shape)
        picked, monotony_note = _pick(candidates, history)
        if monotony_note:
            reason = f"{reason}; {monotony_note}"

        # Проверка: архетип обязан РАБОТАТЬ на этом контенте. Порядок попыток —
        # сначала ОСТАЛЬНЫЕ УМЕСТНЫЕ кандидаты этой формы, и только потом лестница
        # деградации. Иначе первый же не влезший вариант скидывал слайд в `flow`, минуя
        # ещё один осмысленный архетип, — и колода схлопывалась в один поток.
        wanted = picked
        attempts, seen_attempt = [], set()
        for candidate in [picked] + candidates + _degradation_chain(picked):
            if candidate not in seen_attempt:
                seen_attempt.add(candidate)
                attempts.append(candidate)

        # Серию делает ФАКТИЧЕСКИЙ выбор, а не задуманный: когда задуманный архетип не
        # лёг и слайд ушёл вниз по списку, монотонность копится там, куда он ушёл.
        # Поэтому кандидаты, продолжающие слишком длинную серию, пробуются последними —
        # но пробуются: честный повтор лучше композиции не по смыслу.
        attempts.sort(key=lambda c: _run_length(history, c) >= MAX_RUN)

        chosen = None
        for candidate in attempts:
            if _fits(slide, candidate, shape, i, total, photos_dir):
                chosen, picked = apply_archetype(slide, candidate, shape), candidate
                break

        if chosen is None:  # ничего не легло — сегодняшний поток без затей
            picked = "flow"
            chosen = apply_archetype(slide, "flow", shape)

        # Честная запись: «не лёг» пишем ТОЛЬКО если пришлось уйти с задуманного.
        # Иначе в отчёте появится деградация там, где её не было, и таблицу «почему»
        # нельзя будет читать как есть.
        out_slides.append(chosen)
        history.append(picked)
        choices.append(Choice(i, picked, chosen.get("params"), reason, source="код",
                              degraded_from=wanted if picked != wanted else None))
        if verbose:
            print(f"[archetype] {i:02d} {picked:<16} {reason}")

    return {**spec, "slides": out_slides}, choices


def diversity_report(choices, slides=None):
    """Сводка для гейта.

    Две разные серии, и обе показываются намеренно. `longest_run` — по архетипу: это то,
    чем управляет модуль, и по нему судят выбор. `longest_visual_run` — по паре
    «архетип + фон»: то, что реально видит глаз. Когда первая цифра больше второй,
    однообразие раскладки прикрыто сменой фона — это стоит знать, но не выдавать за
    разнообразие композиции.
    """
    used = {}
    longest = current = 0
    visual_longest = visual_current = 0
    prev = prev_visual = None
    for i, ch in enumerate(choices):
        used[ch.archetype] = used.get(ch.archetype, 0) + 1
        current = current + 1 if ch.archetype == prev else 1
        longest = max(longest, current)
        prev = ch.archetype

        bg = slides[i].get("bg") if slides and i < len(slides) else None
        key = (ch.archetype, bg)
        visual_current = visual_current + 1 if key == prev_visual else 1
        visual_longest = max(visual_longest, visual_current)
        prev_visual = key
    return {"distinct": len(used), "counts": used, "longest_run": longest,
            "longest_visual_run": visual_longest}
