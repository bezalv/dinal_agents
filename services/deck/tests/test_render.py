"""Полный путь «спека -> движок -> .pptx»: валидное собирается, нарушения видны.

Проверки те же, что и до переезда на браузер (CC-27 Ф1), но спрашивают у того пути,
которым колода собирается на самом деле. Разница в форме ответа: сборка больше не
роняет колоду на первом же нарушении — она докладывает, КАКОЙ слайд не лёг, и решение
(ремонт, пересборка, отказ) принимает `build.finish_deck`. Реальный polza здесь НЕ
дёргается — только сборка из готовой спеки.
"""
import json
import sys
from pathlib import Path

import pytest
from pptx import Presentation

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine import measure as render_mod  # noqa: E402
from pipeline.webbuild import render_deck  # noqa: E402

sys.path.insert(0, str(_ROOT / "pipeline"))

_SPECS = _ROOT / "specs"
_PHOTOS = _ROOT / "tests" / "fixtures" / "photos"


def _load(name):
    return json.loads((_SPECS / name).read_text(encoding="utf-8"))


# ------------------------------------------------------ валидная спека собирается

def test_trakt_builds_expected_slides(tmp_path):
    spec = _load("trakt.json")
    out = tmp_path / "trakt.pptx"
    result = render_deck(spec, out, photos_dir=str(_PHOTOS))
    assert out.is_file(), "колода не собралась"
    assert result["slides"] == len(spec["slides"])
    assert result["missing_photos"] == [], "фото demo.jpg должно найтись"
    assert len(Presentation(str(out)).slides) == len(spec["slides"])


def test_sampler_builds_every_block_type(tmp_path):
    spec = _load("sampler.json")
    out = tmp_path / "sampler.pptx"
    result = render_deck(spec, out, photos_dir=str(_PHOTOS))
    assert out.is_file()
    assert result["slides"] == len(spec["slides"])


# ------------------------------------------------------ нарушения роняют сборку

def test_slide_that_cannot_fit_stays_a_claim(tmp_path):
    """Что не помещается ни в какую раскладку — обязано остаться претензией.

    Фикстуры пришлось сделать заведомо непомерными: пять заголовков `display`, которые
    роняли старый путь, новый раскладывает сам — форма опускает ступени по замеру, а
    перебор находит зону. Это и есть смысл переезда; проверять здесь надо не «падает на
    плотном», а «не молчит о непоместившемся».
    """
    para = ("Длинный абзац, который невозможно уложить ни в одну зону слайда, сколько "
            "ни понижай кегль и как ни расставляй блоки. " * 12)
    spec = {
        "slides": [
            {
                "bg": "light",
                "blocks": [
                    {"type": "heading", "role": "display", "text": "Заголовок над стеной текста"},
                    {"type": "text", "role": "body", "content": para},
                    {"type": "text", "role": "body", "content": para},
                    {"type": "text", "role": "body", "content": para},
                ],
            }
        ]
    }
    out = tmp_path / "overflow.pptx"
    result = render_deck(spec, out, photos_dir=str(_PHOTOS))
    assert result["issues"].get(1), "непоместившийся слайд обязан остаться претензией"
    assert out.is_file(), "колода собирается даже с претензией — решение принимает build"


def test_missing_photo_is_reported_not_crash(tmp_path):
    spec = {
        "slides": [
            {
                "bg": "dark",
                "anchor": "top",
                "blocks": [
                    {"type": "eyebrow", "text": "Раздел", "color": "accent", "gap": 22},
                    {"type": "heading", "role": "hero", "text": "10", "color": "strong", "gap": 30},
                    {"type": "text", "role": "lead", "content": "подпись", "span": 5},
                    {"type": "image", "source": "нет-такого.jpg", "mode": "cover", "region": "right", "col": 7, "bleed": True},
                ],
            }
        ]
    }
    out = tmp_path / "nophoto.pptx"
    result = render_deck(spec, out, photos_dir=str(_PHOTOS))
    assert "нет-такого.jpg" in result["missing_photos"]
    assert out.is_file(), "отсутствие фото не должно ронять сборку — только отметиться"


def test_invalid_spec_rejected_before_render(tmp_path):
    bad = {"slides": [{"bg": "purple", "anchor": "top", "blocks": [{"type": "chart"}]}]}
    with pytest.raises(ValueError, match="контракт"):
        render_mod.validate_spec(bad)
