#!/usr/bin/env python3
"""
Детерминированный last-resort ремонт раскладки слайда (CC-07).

LLM-recompose (умный, но вероятностный) иногда не дожимает плотный слайд за N попыток —
и раньше это роняло всю сборку. Здесь ДЕТЕРМИНИРОВАННЫЙ бэкап, который build_deck зовёт,
когда recompose исчерпан: гарантированно приводит слайд в дизайн-код БЕЗ новых вызовов LLM
и БЕЗ потери слов автора. Две стратегии по возрастанию силы:

  1) КОМПАКТИЗАЦИЯ — понизить роль крупного заголовка (hero→…→h3), число hero→display,
     ужать gaps. Лечит малый перелёт и нехватку воздуха, не трогая текст.
  2) РАЗБИВКА — если контента честно на два слайда, разбить самый «многоэлементный» блок
     (list/steps/fields/card/абзацы text) ~50/50 на ДВА слайда, повторив заголовок-якорь.
     Слова автора целиком сохраняются (элементы распределяются, не удаляются).

Каждый кандидат ПРОВЕРЯЕТСЯ движком (validate_slide) — возвращаем только то, что реально
проходит все проверки (перелёт/воздух/доминанта/акценты/осколок). Если ни компактизация,
ни разбивка не помогли — честный DeckBuildError (слайд объективно не ложится).
"""
import copy

from engine.brand import DOMINANCE_REQUIRED_ABOVE, TYPE, CompositionError
from engine.layout import ARCHETYPE_FALLBACK, ARCHETYPE_SLOTS
from engine.measure import slide_sizes, validate_slide


# Порядок ролей заголовка от крупного к мелкому — для понижения.
_HROLE_ORDER = ["hero", "display", "h1", "h2", "h3"]
# Блоки-контейнеры и ключ их элементов — что можно разбить между слайдами.
# kpi_row: 4 цифры не влезли -> 2+2 (контракт требует ≥2 на ряд — сплит держит инвариант).
_ITEM_KEYS = {"list": "items", "steps": "items", "fields": "items", "card": "paras",
              "kpi_row": "items"}
# Слайд со скрином в правой зоне: текст живёт в ЛЕВОЙ колонке (CC-06). Композитор,
# забывший span, растягивает текст под рамку — чиним детерминированно, ужимая спаны.
_LEFT_COLUMN_SPAN = 5


class RepairFailed(Exception):
    """Детерминированный ремонт не смог разложить слайд в дизайн-код."""


def _fits(slide, index, total, photos_dir):
    try:
        validate_slide(slide, index, total, photos_dir)
        return True
    except CompositionError:
        return False


def _lower(block, steps, floor=None):
    """Понизить роль заголовка/числа на `steps` ступеней (мутирует блок).

    `floor` — роль, ниже которой заголовок опускать нельзя (см. `_heading_floor`).
    """
    if block.get("type") == "heading" and block.get("role") in _HROLE_ORDER:
        cur = _HROLE_ORDER.index(block["role"])
        limit = len(_HROLE_ORDER) - 1
        if floor in _HROLE_ORDER:
            limit = min(limit, _HROLE_ORDER.index(floor))
        # пол только ограничивает понижение, поднимать роль ремонт не вправе
        block["role"] = _HROLE_ORDER[max(cur, min(limit, cur + steps))]
    if block.get("type") == "number" and block.get("role") == "hero" and steps >= 2:
        block["role"] = "display"


def _heading_floor(slide, index, total, photos_dir):
    """Ниже какой роли нельзя ронять заголовок слайда (CC-13 Ф2в).

    Проверка доминанты отключается, когда самый крупный кегль слайда ниже
    DOMINANCE_REQUIRED_ABOVE: «слайд-читалка» иерархию не обязана иметь. Ремонт этим
    пользовался — ронял заголовок под порог и получал ФОРМАЛЬНО чистый слайд, на котором
    все три абзаца одного веса (слайд 13 sell: h2 44px -> h3 28px, доминанта не перешла
    никому, слайд стал плоским). Это обход проверки, а не починка.

    Ронять можно только когда доминанту есть кому принять. Кто её примет — знает движок:
    крупные номера рисует `steps`, крупную цифру `number`, KPI-ряд свою шкалу. Поэтому
    спрашиваем фактические кегли слайда с заголовком, опущенным до дна: если и без него
    остаётся кто-то выше порога — понижать безопасно.
    """
    probe = copy.deepcopy(slide)
    for b in probe.get("blocks", []):
        if b.get("type") == "heading" and b.get("role") in _HROLE_ORDER:
            b["role"] = _HROLE_ORDER[-1]
    try:
        sizes = slide_sizes(probe, index, total, photos_dir)
    except Exception:  # noqa: BLE001 — неизмеримый слайд права понижать не даёт
        sizes = []
    floor_size = TYPE[_HROLE_ORDER[-1]]["size"]
    if any(s >= DOMINANCE_REQUIRED_ABOVE for s in sizes if s > floor_size):
        return None
    keep = [r for r in _HROLE_ORDER if TYPE.get(r, {}).get("size", 0) >= DOMINANCE_REQUIRED_ABOVE]
    return keep[-1] if keep else None


def _has_right_shot(slide):
    return any(b.get("type") == "shot" and b.get("region") == "right" for b in slide["blocks"])


def _left_column(slide):
    """Ужать текстовые блоки в левую колонку (спаны ≤ _LEFT_COLUMN_SPAN), чтобы текст
    не жил под правой рамкой-пруфом. Структурная правка: слова автора не тронуты.
    `number` НЕ ужимаем: крупная цифра не должна переноситься на строки («1 132 /
    269 ₽» — дефект); если она конфликтует с рамкой, лестница компактизации понизит
    её роль (hero→display), а не сломает перенос."""
    v = copy.deepcopy(slide)
    for b in v["blocks"]:
        # `hairline` — отбивка во всю ширину слота: ужатая до половины, она перестаёт
        # делить смысл и превращается в случайную чёрточку.
        if b.get("type") in ("shot", "number", "hairline"):
            continue
        if b.get("col", 0) + b.get("span", 12) > _LEFT_COLUMN_SPAN:
            b["col"] = 0
            b["span"] = _LEFT_COLUMN_SPAN
    return v


def _simpler_archetypes(slide):
    """Слайд в более простых архетипах — по лестнице деградации до `flow` (CC-12 Ф4).

    Ступень стоит ПЕРЕД резкой текста сознательно: если сложная композиция не сошлась,
    честнее отдать тот же контент простой раскладке, чем ужимать кегль или делить мысль
    надвое. Дно лестницы — сегодняшний поток, поэтому хуже, чем было до архетипов,
    ремонт сделать не может.
    """
    current = slide.get("layout")
    if not current or current == "flow":
        return
    seen = set()
    nxt = ARCHETYPE_FALLBACK.get(current)
    while nxt and nxt not in seen:
        seen.add(nxt)
        v = copy.deepcopy(slide)
        v["layout"] = nxt
        # Слоты чужого архетипа бессмысленны, а `params` подстроены под прежнюю зону.
        allowed = set(ARCHETYPE_SLOTS.get(nxt, ()))
        for b in v["blocks"]:
            if b.get("slot") not in allowed:
                b.pop("slot", None)
        if nxt == "flow":
            v.pop("params", None)
        yield v
        nxt = ARCHETYPE_FALLBACK.get(nxt)


def _lower_subordinates(slide):
    """Понизить все заголовки, КРОМЕ самого крупного (CC-12 Ф5).

    Слайд-раздел «01 / Название» приходил с парой hero(150) + display(92): по правилу
    «размер = важность» это 1.6x вместо 2.0x, и слайд падал. Прежняя компактизация
    понижала ВСЕ заголовки разом, сохраняя ту же пропорцию, — и не помогала никогда.
    Понижать надо подчинённое, а не доминанту: тогда иерархия появляется, а не сдвигается.
    """
    ranked = [b for b in slide["blocks"]
              if b.get("type") in ("heading", "number") and b.get("role") in _HROLE_ORDER]
    if len(ranked) < 2:
        return
    top = min(_HROLE_ORDER.index(b["role"]) for b in ranked)
    for steps in (1, 2):
        v = copy.deepcopy(slide)
        for b in v["blocks"]:
            if b.get("type") not in ("heading", "number"):
                continue
            if b.get("role") not in _HROLE_ORDER:
                continue
            if _HROLE_ORDER.index(b["role"]) == top:
                continue  # доминанту не трогаем — она и есть главная мысль
            _lower(b, steps)
        yield v


def _compaction_variants(slide, index, total, photos_dir):
    """От слабой к сильной компактизации: as-is, затем понижение ролей + ужатие gaps.
    Для слайдов с right-рамкой каждая ступень идёт и в варианте «левая колонка»."""
    bases = [slide]
    bases.extend(_lower_subordinates(slide))
    bases.extend(_simpler_archetypes(slide))
    if _has_right_shot(slide):
        bases.append(_left_column(slide))
    for base in bases:
        yield base

    # Понижение ролей и урезание воздуха — ДВЕ РАЗНЫЕ ручки (CC-13 Ф0).
    # Раньше они были связаны в одну ступень ((1,24), (2,16), (3,12)): слайду, которому
    # хватало понижения роли на три ступени, заодно доставался gap 12 — и он выходил
    # заметно плотнее, чем та же починка у модели (она оставляла 24–40). Сверка гейта
    # Ф0 показала это на всех восьми починенных слайдах.
    # Перебираем по возрастанию УЩЕРБА: сначала слабое понижение при щедром воздухе.
    ladder = sorted(
        ((steps, gapcap) for steps in (0, 1, 2, 3) for gapcap in (40, 28, 20, 12)),
        key=lambda sg: sg[0] * 2 + (40, 28, 20, 12).index(sg[1]),
    )
    # Пол иерархии — ещё одна ручка, и она СИЛЬНЕЕ прочих: сперва вся лестница с полом,
    # и лишь если не прошло ничего — та же лестница без пола. Порядок задаёт цену ущерба:
    # тихий заголовок хуже плотного слайда, но лучше слайда, разорванного надвое. Слайд 05
    # sell — как раз этот случай: заголовок h2 не уживается с рамкой-пруфом (это медиа-зона,
    # свой долг), и разбивка ради иерархии была бы лечением не той болезни.
    floor = _heading_floor(slide, index, total, photos_dir)
    for active_floor in ([floor, None] if floor else [None]):
        for steps, gapcap in ladder:
            if steps == 0 and gapcap == 40:
                continue  # это и есть исходный слайд, он уже отдан выше
            for base in bases:
                v = copy.deepcopy(base)
                for b in v["blocks"]:
                    _lower(b, steps, active_floor)
                    if "gap" in b:
                        b["gap"] = min(b["gap"], gapcap)
                yield v


def _items_of(block):
    if block["type"] in _ITEM_KEYS:
        return block.get(_ITEM_KEYS[block["type"]], [])
    if block["type"] == "text" and isinstance(block.get("content"), list):
        return block["content"]
    return []


def _set_items(block, items):
    if block["type"] in _ITEM_KEYS:
        block[_ITEM_KEYS[block["type"]]] = items
    else:  # text с list-content
        block["content"] = items


def _split_in_two(slide):
    """Разбить слайд на два по самому многоэлементному блоку. Возвращает (a, b) или None.

    Заголовок и кикер повторяются на обеих половинах (якорь). Блоки ДО контейнера
    остаются на первой половине, ПОСЛЕ — на второй. Слова автора не теряются.
    """
    blocks = slide["blocks"]

    def _can_split(b):
        n = len(_items_of(b))
        # kpi_row: контракт требует ≥2 цифр в ряду — делим только 4 -> 2+2.
        if b.get("type") == "kpi_row":
            return n >= 4
        return n >= 2

    splittable = [(i, b) for i, b in enumerate(blocks) if _can_split(b)]
    if not splittable:
        return None
    idx, block = max(splittable, key=lambda ib: len(_items_of(ib[1])))
    items = _items_of(block)
    mid = (len(items) + 1) // 2  # первая половина крупнее при нечёте

    # Якорь берём ТОЛЬКО из блоков ДО контейнера (CC-12 Ф0). Раньше брали со всего
    # слайда — и заголовок, стоящий ПОСЛЕ контейнера, попадал и в якорь, и в хвост
    # `blocks[idx+1:]`, то есть слова автора ДУБЛИРОВАЛИСЬ. Страж дословности этого не
    # видит: missing/fabricated считаются вычитанием Counter'ов, лишняя копия не даёт ни
    # того, ни другого.
    anchor = [copy.deepcopy(b) for b in blocks[:idx] if b["type"] in ("eyebrow", "heading")]

    a = copy.deepcopy(slide)
    a["blocks"] = blocks[:idx + 1]  # блоки до контейнера включительно
    a = copy.deepcopy(a)
    _set_items(a["blocks"][idx], items[:mid])

    # Вторая половина: якорь + контейнер со второй половиной элементов + хвостовые блоки.
    # Slide-уровневые поля копируются ЦЕЛИКОМ (CC-12 Ф0): литерал {bg, anchor} терял
    # `mark` уже сегодня, а с приходом `layout`/`params` половина «б» уезжала бы в другую
    # раскладку.
    tail_block = copy.deepcopy(block)
    _set_items(tail_block, items[mid:])
    b = {**{k: copy.deepcopy(v) for k, v in slide.items() if k != "blocks"},
         "blocks": anchor + [tail_block] + [copy.deepcopy(x) for x in blocks[idx + 1:]]}
    return a, b


def repair_slide(slide, index, total, photos_dir):
    """Детерминированно привести слайд в дизайн-код. Возвращает СПИСОК из 1–2 слайдов.

    Сначала пробует компактизацию (1 слайд), затем разбивку (2 слайда). Каждый кандидат
    проверяется движком; возвращаем первый проходящий. Не проходит ничего — RepairFailed.
    """
    # 1) компактизация — один слайд
    for variant in _compaction_variants(slide, index, total, photos_dir):
        if _fits(variant, index, total, photos_dir):
            return [variant]

    # 2) разбивка на два (total вырастет на 1 — валидируем половины при total+1)
    pair = _split_in_two(slide)
    if pair:
        a, b = pair
        for a2 in _compaction_variants(a, index, total + 1, photos_dir):
            if _fits(a2, index, total + 1, photos_dir):
                for b2 in _compaction_variants(b, index + 1, total + 1, photos_dir):
                    if _fits(b2, index + 1, total + 1, photos_dir):
                        return [a2, b2]

    raise RepairFailed(
        f"слайд {index}/{total}: детерминированный ремонт не смог разложить в дизайн-код "
        "(ни компактизация, ни разбивка не прошли проверки движка)"
    )
