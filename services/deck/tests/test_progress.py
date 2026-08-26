#!/usr/bin/env python3
"""Блок `progress` (CC-30): сколько израсходовано из потолка.

Кейс — условия оплаты КП: «70% при заключении договора» само по себе ничего не говорит,
пока рядом не видно, от какой суммы этот процент.
"""
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

from engine import layout  # noqa: E402
from engine.brand import TYPE  # noqa: E402
from pipeline.numfmt import format_numbers_in_spec  # noqa: E402
from pipeline.verbatim import collect_author_text, verbatim_diff  # noqa: E402
from pipeline.webbuild import render_deck  # noqa: E402

PAYMENT = {"type": "progress",
           "label": "Оплата материалов при заключении договора",
           "value": "2 810 945 руб",
           "cap": "4 015 635 руб",
           "note": "Оставшиеся 30% — за 3 банковских дня до даты готовности к отгрузке"}


def _slide(*blocks):
    return {"bg": "light", "blocks": [dict(b) for b in blocks]}


def test_share_is_counted_from_author_numbers():
    assert layout.progress_share(PAYMENT) == pytest.approx(2810945 / 4015635, abs=1e-6)


def test_overspend_fills_the_bar_but_numbers_stay_honest():
    """Полоса длиннее потолка не бывает — перерасход читается по самим числам."""
    over = {**PAYMENT, "value": "5 000 000 руб"}
    assert layout.progress_share(over) == 1.0


def test_incomparable_values_do_not_draw_a_bar():
    """Нет числа — нет полосы: рисовать «на глаз» блок не станет."""
    assert layout.progress_share({**PAYMENT, "cap": "по договору"}) == 0.0


def test_spent_value_is_the_dominant_of_the_slide():
    """Израсходованное — цифра-герой, а не второй подзаголовок.

    На одном кегле с заголовком слайд получал две точки входа и падал на проверке
    иерархии — поймано сборкой, а не глазом.
    """
    assert TYPE[layout.PROGRESS_VALUE_ROLE]["size"] >= 2 * TYPE[layout.PROGRESS_CAP_ROLE]["size"]


def test_all_four_fields_are_under_verbatim():
    author = collect_author_text({"slides": [_slide(PAYMENT)]})
    for probe in ("Оплата", "2 810 945", "4 015 635", "банковских"):
        assert probe in author, probe

    without_note = {"slides": [_slide({k: v for k, v in PAYMENT.items() if k != "note"})]}
    missing, _fabricated = verbatim_diff(author, without_note)
    assert "банковских" in missing, missing


def test_numbers_get_the_same_typography():
    """Разряды связываются узкой неразрывной шпацией — здесь так же, как везде."""
    spec = format_numbers_in_spec({"slides": [_slide(PAYMENT)]})
    block = spec["slides"][0]["blocks"][0]
    assert " " in block["value"], repr(block["value"])
    assert " " in block["cap"], repr(block["cap"])


def test_progress_slide_holds_together(tmp_path):
    report = render_deck({"slides": [_slide(
        {"type": "heading", "role": "h2", "text": "Что платится при заключении договора"},
        PAYMENT)]}, tmp_path / "progress.pptx", photos_dir=".")
    assert report["issues"] == {}, report["issues"]
