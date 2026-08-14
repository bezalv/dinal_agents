#!/usr/bin/env python3
"""Перебрать и выбрать (CC-14, пилот).

Проверяется не «красивее ли стало» — это решает человек по листу, — а инженерные
свойства подхода: перебор не трогает слова автора, негодные варианты выбрасываются,
а оценка отличает слайд с иерархией от плоского.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline.choose import (  # noqa: E402
    HEAD_ROLES, TEXT_ROLES, WEIGHTS, candidates, choose, evaluate, score, survives,
    top_candidates,
)
from pipeline.verbatim import collect_author_text, verbatim_diff  # noqa: E402

_SLIDE = {
    "bg": "light", "anchor": "top", "blocks": [
        {"type": "eyebrow", "text": "03 · ТОНУС", "gap": 16},
        {"type": "heading", "role": "h2", "gap": 40,
         "text": "Техника продаж двигает доверие клиента. И это видно в цифрах."},
        {"type": "fields", "gap": 32, "items": [
            {"label": "Было", "text": "−9 доверия за реплику, когда менеджер говорит без техники"},
            {"label": "Стало", "text": "+6,3 доверия, когда работает по методу: присоединение"},
        ]},
        {"type": "text", "role": "body", "content": "Честно: пока это пилот на 35 сессиях."},
    ],
}


def test_candidate_space_is_small_and_nonempty():
    """Пространство должно быть переборным целиком, а не сэмплируемым."""
    cands = candidates(_SLIDE, 3, 6)
    assert 0 < len(cands) <= 500, len(cands)


def test_candidates_never_touch_author_words():
    """Перебор двигает только форму. Ни один вариант не смеет потерять или выдумать слово."""
    author = collect_author_text({"slides": [_SLIDE]})
    for cand in candidates(_SLIDE, 3, 6):
        missing, fabricated = verbatim_diff(author, {"slides": [cand]})
        assert not missing and not fabricated, (missing, fabricated)


def test_every_candidate_carries_a_full_set_of_roles():
    for cand in candidates(_SLIDE, 3, 6):
        for b in cand["blocks"]:
            if b["type"] == "heading":
                assert b["role"] in HEAD_ROLES
            if b["type"] == "text":
                assert b["role"] in TEXT_ROLES


def test_rejects_are_dropped_not_repaired():
    """Отбраковка — фильтр, а не повод к починке: выживших строго меньше, чем всего."""
    cands = candidates(_SLIDE, 3, 6)
    alive = [c for c in cands if survives(c, 3, 6, ".")]
    assert 0 < len(alive) < len(cands), (len(alive), len(cands))


def test_score_prefers_hierarchy_over_flatness():
    """Плоский вариант обязан проигрывать иерархичному — тот самый слайд 13.

    Оба формально проходят проверки движка (ниже порога иерархии проверка доминанты
    отключается), поэтому отличить их может только оценка. Это и есть причина, по
    которой мы уходим от «проверить -> починить».
    """
    flat = {**_SLIDE, "blocks": [dict(b) for b in _SLIDE["blocks"]]}
    tall = {**_SLIDE, "blocks": [dict(b) for b in _SLIDE["blocks"]]}
    for b in flat["blocks"]:
        if b["type"] == "heading":
            b["role"] = "h3"
    for b in tall["blocks"]:
        if b["type"] == "heading":
            b["role"] = "h1"
    flat_total, flat_parts = score(flat, 3, 6, ".")
    tall_total, tall_parts = score(tall, 3, 6, ".")
    assert tall_total > flat_total, (tall_total, flat_total)
    assert tall_parts["dominance"] > flat_parts["dominance"]


def test_top_candidates_are_sorted_and_explained():
    """Разбивка score — не отладочный вывод, а обязательная часть ответа: без неё нельзя
    понять, почему выбран вариант."""
    top = top_candidates(_SLIDE, 3, 6, ".", limit=5)
    assert top, "не выжил ни один кандидат"
    assert [s.total for s in top] == sorted((s.total for s in top), reverse=True)
    for s in top:
        assert set(s.parts) == set(WEIGHTS)
        # None — «слагаемое неприменимо к этому слайду», см. `_evidence_part`
        assert all(v is None or 0.0 <= v <= 1.0 for v in s.parts.values()), s.parts


def test_inapplicable_term_does_not_pad_the_score():
    """Слайд без доказательства не должен получать за него полный балл ни за что.

    Иначе оценки разных слайдов несравнимы, а слагаемое, которое нечего мерить, тихо
    добавляет вес — ровно та подмена, из-за которой в пилоте пять критериев работали как
    один.
    """
    top = top_candidates(_SLIDE, 3, 6, ".", limit=1)
    assert top[0].parts["evidence"] is None, "на этом слайде число не объявлено"
    assert 0.0 <= top[0].total <= 1.0, top[0].total


def test_flat_variant_is_rejected_not_ranked():
    """Вариант без точки входа выбрасывается отбраковкой, а не просто получает мало баллов.

    «Есть ли на слайде главный элемент» — вопрос да/нет: движок такой слайд пропускает
    (ниже DOMINANCE_REQUIRED_ABOVE проверка доминанты отключается), поэтому ловим здесь.
    """
    flat = {**_SLIDE, "blocks": [dict(b) for b in _SLIDE["blocks"]]}
    for b in flat["blocks"]:
        if b["type"] == "heading":
            b["role"] = "h3"
    assert survives(flat, 3, 6, "."), "движок сам такой слайд пропускает — в этом и дыра"
    assert evaluate(flat, 3, 6, ".") is None, "перебор обязан его отбраковать"


def test_choice_is_deterministic_and_valid():
    first = choose(_SLIDE, 3, 6, ".")
    second = choose(_SLIDE, 3, 6, ".")
    assert first is not None
    assert first == second, "один и тот же вход обязан давать один и тот же слайд"
    assert survives(first, 3, 6, "."), "выбранный вариант обязан проходить движок"


# ------------------------------------------- проверки, забранные из hands-on-deck (CC-14б Ф2)

def _box(x, y, w=300, h=60, bleed=False, layer="content"):
    from engine.brand import Box
    return Box(x, y, w, h, bleed, "text", layer, 1.0, None, (x, y, w, h))


def test_near_miss_alignment_catches_an_edge_that_almost_lines_up():
    """Три края держат линию, четвёртый промахивается на волосок — это дефект.

    Ни доминанта, ни воздух такого не видят: слайд формально безупречен, а глаз читает
    неряшливость. Проверка забрана из линтера hands-on-deck.
    """
    from pipeline.choose import _near_misses
    grid = [_box(100, 100), _box(100, 200), _box(100, 300)]
    assert _near_misses(grid + [_box(108, 400)]) > 0, "промах в 8 px обязан ловиться"
    assert _near_misses(grid + [_box(100, 400)]) == 0, "край на линии — норма"
    assert _near_misses(grid + [_box(400, 400)]) == 0, "осознанная асимметрия — норма"


def test_alignment_is_measured_but_not_scored():
    """Слагаемое не в сумме: на нашей сетке оно равно 1.0 у всех кандидатов.

    Координаты вычисляются формулой из 12 колонок, поэтому края либо совпадают точно,
    либо расходятся заметно. Держать такое в сумме — создавать видимость критерия.
    """
    from pipeline.choose import WEIGHTS, _alignment_part
    assert "alignment" not in WEIGHTS
    assert _alignment_part([_box(100, 100), _box(100, 200), _box(100, 300)]) == 1.0


def test_bleed_heuristic_is_not_used_as_a_filter():
    """Эвристика вылета за край написана под ручную вёрстку и нам не подходит.

    Наш флаг `bleed` значит «не проверять границы» (плита архетипа panel, знак в углу), а не
    «уехало за край». В лоб она отбраковывала 444 кандидата из 2704, вырезая архетипы
    целиком, — проверяем, что её вердикт ни на что не влияет.
    """
    from pipeline.choose import _bleed_is_intentional
    panel_plate = _box(0, 0, 640, 720, bleed=True, layer="surface")
    assert not _bleed_is_intentional([panel_plate]), "именно так она и ошибается"
    assert evaluate(_SLIDE, 3, 6, ".") is not None, "а на отбраковку не влияет"
