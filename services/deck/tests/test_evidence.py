#!/usr/bin/env python3
"""Числа со скриншота, поднятые в типографику (CC-22 Ф2).

Главный инвариант здесь не «функция что-то нашла», а ДОСЛОВНОСТЬ: на слайд не может
попасть число, которого нет в тексте сотрудника. Скриншот — улика, а не источник данных:
он подтверждает уже сказанное, а не добавляет своё.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline.evidence import (  # noqa: E402
    as_prompt_hint, candidates_for_slide, deck_candidates, numbers_on_shot,
)

SHOT = "dash.png"


def _slide(*texts, source=SHOT):
    blocks = [{"type": "text", "role": "body", "content": t} for t in texts]
    blocks.append({"type": "shot", "source": source, "caption": "Панель зависших"})
    return {"blocks": blocks}


def _analysis(*numbers, kind="dashboard"):
    return {SHOT: {"kind": kind, "topic": "дашборд", "numbers": list(numbers),
                   "confidence": 0.9}}


def test_number_must_be_in_both_the_shot_and_the_authors_text():
    """Подтверждённое число — то, что есть И на скрине, И в тексте автора."""
    slide = _slide("заморожено в 60 зависших сделках. Средний простой 11,5 дней.")
    found = candidates_for_slide(slide, _analysis("60", "11.5 дн", "227"))
    values = [item["value"] for item in found]
    assert any(v.startswith("60") for v in values)
    assert any(v.startswith("11,5") for v in values)
    # «227» есть на скрине, но автор его не писал — на слайд оно не попадёт.
    assert not any("227" in v for v in values)


def test_number_only_in_text_is_not_confirmed():
    """Число, которого нет на скрине, подтверждённым не считается: улики нет."""
    slide = _slide("Мы вернули 1 132 269 ₽ и закрыли 10 сделок.")
    found = candidates_for_slide(slide, _analysis("1 132 269"))
    values = [item["value"] for item in found]
    assert any("1 132 269" in v for v in values)
    assert not any(v.startswith("10 ") for v in values)


def test_author_spelling_wins_over_the_screenshot():
    """В типографику идёт АВТОРСКОЕ написание, а не то, как это набрано на экране."""
    slide = _slide("заморожено 12 992 031 ₽ в воронке")
    found = candidates_for_slide(slide, _analysis("12992031 р"))
    assert found and found[0]["value"].startswith("12 992 031")


def test_section_number_is_not_data():
    """Кикер «01 · ДАШБОРДЫ» — навигация. Совпадение с «01» на экране ничего не значит."""
    slide = {"blocks": [
        {"type": "eyebrow", "text": "01 · ДАШБОРДЫ CRM"},
        {"type": "shot", "source": SHOT, "caption": "Дашборд"}]}
    assert candidates_for_slide(slide, _analysis("01", "1")) == []


def test_bare_short_number_needs_a_unit():
    """Голое «4» без единицы — не данные: такое совпадение случайно на любом экране."""
    slide = _slide("Шаг 4 повторяется")
    assert candidates_for_slide(slide, _analysis("4")) == []
    with_unit = _slide("порог 4 дня без активности")
    assert candidates_for_slide(with_unit, _analysis("4 дн"))


def test_unrecognized_shot_confirms_nothing():
    slide = _slide("заморожено 12 992 031 ₽")
    assert numbers_on_shot({"kind": "unrecognized", "numbers": ["12 992 031"]}) == []
    assert candidates_for_slide(slide, _analysis("12 992 031", kind="unrecognized")) == []


def test_slide_without_a_shot_has_no_candidates():
    slide = {"blocks": [{"type": "text", "role": "body", "content": "12 992 031 ₽"}]}
    assert candidates_for_slide(slide, _analysis("12 992 031")) == []


def test_hint_lists_values_and_does_not_instruct():
    """Подсказка перечисляет числа и НЕ указывает, что с ними делать: это смысл, он за моделью."""
    slide = _slide("заморожено 12 992 031 ₽, средний простой 11,5 дней")
    hint = as_prompt_hint(candidates_for_slide(slide, _analysis("12 992 031", "11,5 дн")))
    assert "12 992 031" in hint and "11,5" in hint
    for word in ("сделай", "поставь", "используй", "kpi"):
        assert word not in hint.lower()


def test_deck_candidates_are_keyed_by_slide_number():
    spec = {"slides": [
        {"blocks": [{"type": "text", "role": "body", "content": "без картинок"}]},
        _slide("заморожено 12 992 031 ₽")]}
    found = deck_candidates(spec, _analysis("12 992 031"))
    assert list(found) == [2]
