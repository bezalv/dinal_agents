#!/usr/bin/env python3
"""Происхождение картинки (CC-33): график — источник чисел, скриншот — свидетельство.

Правило CC-25 («рядом есть число -> скриншот доказывает его и подаётся скромно») писалось
про снимки интерфейса. На аналитике оно дало обратный эффект: `kpi_row` был СПИСАН с
графика, и график из-за этого подавался мелко — то есть прятался единственный источник.
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

from pipeline.build import _numbers_of, mark_chart_origin  # noqa: E402
from pipeline.form import validate_shot_roles  # noqa: E402


def _slide_with(shot_source="x.png"):
    return {"slides": [{"bg": "light", "blocks": [
        {"type": "heading", "role": "h3", "text": "Динамика 2012–2024"},
        {"type": "kpi_row", "items": [{"value": "57,6", "label": "2012"},
                                      {"value": "32", "label": "2024"}]},
        {"type": "shot", "source": shot_source, "role": "evidence"},
    ]}]}


def _role_after(kind, numbers):
    analyses = {"x.png": {"kind": kind, "topic": "динамика", "numbers": numbers,
                          "confidence": 0.9}}
    marked = mark_chart_origin(_slide_with(), analyses)
    block = validate_shot_roles(marked, ".")["slides"][0]["blocks"][2]
    return marked["slides"][0]["blocks"][2].get("origin"), block.get("role")


def test_chart_that_sourced_the_numbers_becomes_a_showcase():
    """Диаграмма, с которой списаны числа слайда, подаётся крупно."""
    assert _role_after("chart", ["57,6", "32", "-6"]) == ("chart", "showcase")


def test_chart_with_foreign_numbers_stays_evidence():
    """Связь должна быть доказана числами, а не типом картинки."""
    assert _role_after("chart", ["11", "12", "13"]) == ("screen", "evidence")


def test_interface_screenshot_still_lives_by_the_old_rule():
    """Снимок интерфейса рядом с числом — по-прежнему улика (CC-25)."""
    origin, role = _role_after("dashboard", ["57,6", "32"])
    assert origin is None and role == "evidence"


def test_one_matching_number_is_not_a_proof():
    """Год «2024» встречается на половине слайдов любого отчёта — одного мало."""
    assert _role_after("chart", ["2024", "99", "98"]) == ("screen", "evidence")


def test_numbers_are_compared_by_value_not_by_spelling():
    """«57,6» и «57.6» — одно число; разряды не мешают, соседние числа не склеиваются."""
    assert _numbers_of("57,6") == {"57.6"}
    assert _numbers_of("1 132 269 ₽ и 245 000") == {"1132269", "245000"}
    # «32 2024» — это два числа, а не разрядное «32 202» с хвостом.
    assert _numbers_of("32 2024") == {"32", "2024"}
