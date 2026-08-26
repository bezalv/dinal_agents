#!/usr/bin/env python3
"""Источник данных — свойство слайда (CC-33).

На аналитике О.К.Н.А. (CC-32) атрибуция уцелела на 18 слайдах из 33: пока источник был
обычным абзацем, модель «экономила» на повторяющемся тексте. Для чужих данных это не
косметика, поэтому источник переехал в поле слайда — рисует его движок, а сверка
дословности считает обязательным к сохранению.
"""
import sys
import zipfile
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

from engine.capture import Capture  # noqa: E402
from engine.domcheck import Snapshot, hard_issues  # noqa: E402
from engine.html import deck_html  # noqa: E402
from engine.measure import validate_spec  # noqa: E402
from pipeline.numfmt import format_numbers_in_spec  # noqa: E402
from pipeline.verbatim import collect_author_text, verbatim_diff  # noqa: E402

SOURCE = "Источник: О.К.Н.А. Маркетинг и ОКНА МЕДИА, ноябрь 2024 г., www.oknamedia.ru"
SLIDE = {"bg": "light", "source": SOURCE, "blocks": [
    {"type": "eyebrow", "text": "РЫНОК ПВХ"},
    {"type": "heading", "role": "h2", "text": "Динамика 2012–2024"},
    {"type": "text", "role": "body", "content": "Объём рынка сократился на 6% за год."},
]}


@pytest.fixture(scope="module")
def browser():
    with Capture() as cap:
        yield cap


def test_source_is_part_of_the_contract():
    validate_spec({"slides": [SLIDE]})


def test_source_counts_as_the_authors_words():
    """Поле, а не блок — но для сверки это тот же текст автора."""
    author = collect_author_text({"slides": [SLIDE]})
    assert "О.К.Н.А" in author and "oknamedia" in author

    lost = {"slides": [{k: v for k, v in SLIDE.items() if k != "source"}]}
    missing, _fabricated = verbatim_diff(author, lost)
    assert "маркетинг" in missing, missing


def test_source_gets_the_same_typography():
    spec = format_numbers_in_spec({"slides": [{**SLIDE, "source": "Источник: отчёт 2024 г., 1 132 269 наблюдений"}]})
    assert " " in spec["slides"][0]["source"], spec["slides"][0]["source"]


def test_source_lives_in_the_footer_and_not_in_the_content(browser):
    """Подвал — служебный слой: проверки полей и воздуха его не меряют."""
    browser.open(deck_html({"slides": [SLIDE]}, embed_fonts=False))
    geometry = browser.deck_geometry()[0]
    footer = [n for n in geometry["nodes"] if n.get("chrome") == "source"]
    assert footer, "источник не нарисован"
    assert all(n["layer"] == "chrome" for n in footer)
    assert not hard_issues(Snapshot(geometry, 1, 1)), hard_issues(Snapshot(geometry, 1, 1))


def test_source_reaches_the_pptx(browser, tmp_path):
    """Подвал едет в файл текстом — его можно выделить и поправить.

    Собираем из той же геометрии, что снял браузер фикстуры: второй Chromium в одном
    модуле поднимать незачем, а проверяем мы именно перенос снятого в .pptx.
    """
    from engine.webrender import build_pptx

    browser.open(deck_html({"slides": [SLIDE]}, embed_fonts=False))
    out = tmp_path / "deck.pptx"
    build_pptx(browser.deck_geometry(), out)
    with zipfile.ZipFile(out) as archive:
        xml = archive.read("ppt/slides/slide1.xml").decode("utf-8")
    assert "О.К.Н.А" in xml
