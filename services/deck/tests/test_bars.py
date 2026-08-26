#!/usr/bin/env python3
"""Блок `bars` (CC-30): полосы с подписью и величиной.

Проверяется не картинка, а договор: долю считает движок из авторских чисел, выделена
ровно одна строка, слова и величины автора доезжают до .pptx и участвуют в сверке
дословности наравне с абзацами.
"""
import sys
import zipfile
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

from engine import layout  # noqa: E402
from engine.capture import Capture  # noqa: E402
from engine.html import deck_html  # noqa: E402
from engine.measure import validate_spec  # noqa: E402
from pipeline.numfmt import format_numbers_in_spec  # noqa: E402
from pipeline.verbatim import collect_author_text, verbatim_diff  # noqa: E402
from pipeline.webbuild import render_deck  # noqa: E402

FUNNEL = {"type": "bars", "items": [
    {"label": "Все сделки", "value": "1 000"},
    {"label": "Квалифицированы", "value": "560"},
    {"label": "Коммерческое отправлено", "value": "390"},
    {"label": "Оплата", "value": "190", "accent": True},
]}


def _slide(*blocks):
    return {"bg": "light", "blocks": [dict(b) for b in blocks]}


@pytest.fixture(scope="module")
def browser():
    with Capture() as cap:
        yield cap


# ------------------------------------------------------------------ доли и акцент

def test_share_comes_from_author_numbers_not_from_a_declared_percent():
    """Длину полосы движок считает сам — объявить её композитор не может.

    Объявленная доля — это способ нарисовать картинку мимо чисел, и проверить её нечем.
    """
    shares = dict((item["label"], round(share, 3)) for item, share in layout.bars_shares(FUNNEL))
    assert shares == {"Все сделки": 1.0, "Квалифицированы": 0.56,
                      "Коммерческое отправлено": 0.39, "Оплата": 0.19}
    # Поля `share` в контракте нет: пусть схема это и подтвердит.
    with pytest.raises(ValueError, match="контракт"):
        validate_spec({"slides": [_slide({**FUNNEL, "items": [
            {"label": "Раз", "value": "10", "share": 100},
            {"label": "Два", "value": "5"}]})]})


def test_value_written_the_author_way_still_measures():
    """«1 132 269 ₽», «70%=2 810 945 руб» — числа берутся из авторского написания."""
    block = {"type": "bars", "items": [
        {"label": "Материалы", "value": "70%=2 810 945 руб"},
        {"label": "Монтаж", "value": "1 312 590 руб"},
    ]}
    shares = [round(share, 2) for _item, share in layout.bars_shares(block)]
    assert shares[0] == 1.0 and 0 < shares[1] < 1.0


def test_exactly_one_row_is_highlighted():
    """Выделение — состояние по умолчанию, но ровно одно.

    Композитор вправе назвать строку сам; не назвал — движок берёт наибольшую, потому
    что «выделить всё» равносильно «не выделить ничего».
    """
    assert layout.bars_accent_index(FUNNEL) == 3          # автор назвал «Оплату»
    silent = {"type": "bars", "items": [dict(it) for it in FUNNEL["items"]]}
    for item in silent["items"]:
        item.pop("accent", None)
    assert layout.bars_accent_index(silent) == 0          # движок берёт наибольшую


def test_more_than_seven_rows_is_not_a_bar_chart():
    """Семь строк уже пересчитывают, а не читают: дальше это таблица."""
    rows = [{"label": f"Строка {i}", "value": str(100 - i)} for i in range(8)]
    with pytest.raises(ValueError, match="контракт"):
        validate_spec({"slides": [_slide({"type": "bars", "items": rows})]})


# ------------------------------------------------------------------ интеграции

def test_author_words_and_values_are_under_verbatim():
    """Подпись и величина — слова автора, а не оформление.

    Норма библиотеки (CC-19): блок не готов, пока его текст не виден сверке дословности.
    """
    spec = {"slides": [_slide(FUNNEL)]}
    author = collect_author_text(spec)
    assert "Квалифицированы" in author and "1 000" in author

    lost = {"slides": [_slide({"type": "bars", "items": [
        {"label": "Все сделки", "value": "1 000"},
        {"label": "Оплата", "value": "190"}]})]}
    missing, _fabricated = verbatim_diff(author, lost)
    assert "квалифицированы" in missing, missing


def test_numbers_inside_bars_get_the_same_typography():
    """Разряды связываются шпацией и здесь: полоса, подписанная разорванным числом, —
    это подпись, которую нельзя прочесть."""
    spec = format_numbers_in_spec({"slides": [_slide({"type": "bars", "items": [
        {"label": "Итого", "value": "6 945 025 руб"},
        {"label": "Монтаж", "value": "1 312 590 руб"}]})]})
    values = [it["value"] for it in spec["slides"][0]["blocks"][0]["items"]]
    assert " " in values[0], values


# ------------------------------------------------------------------ сборка

def test_bars_reach_the_pptx_as_native_shapes(tmp_path):
    """Полосы едут в .pptx фигурами и текстом — не картинкой."""
    out = tmp_path / "bars.pptx"
    report = render_deck({"slides": [_slide(
        {"type": "heading", "role": "h2", "text": "Где теряются сделки"}, FUNNEL)]},
        out, photos_dir=".")
    assert report["issues"] == {}, report["issues"]
    # Четыре дорожки, четыре заливки — плюс фон слайда. Единственная картинка на слайде —
    # фирменный знак (слайд первый и последний разом), полосы картинками не рисуются.
    assert report["objects"]["shape"] >= 8, report["objects"]
    assert report["objects"]["skipped_images"] == 0

    with zipfile.ZipFile(out) as archive:
        xml = archive.read("ppt/slides/slide1.xml").decode("utf-8")
    assert "Квалифицированы" in xml and "560" in xml
