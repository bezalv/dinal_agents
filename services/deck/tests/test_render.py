"""Рендерер: валидная спека собирается в .pptx; нарушения роняют сборку.

Дополняет test_engine.py на уровне ПОЛНОГО пути «спека -> движок -> .pptx»:
двухпроходная укладка, резолв цветовых ролей, картинки вне потока, авто-номер слайда.
Реальный polza здесь НЕ дёргается — только сборка из готовой спеки (как в CC-03).
"""
import json
import sys
from pathlib import Path

import pytest
from pptx import Presentation

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine.brand import CompositionError  # noqa: E402
from engine import render as render_mod  # noqa: E402

_SPECS = _ROOT / "specs"
_PHOTOS = _ROOT / "tests" / "fixtures" / "photos"


def _load(name):
    return json.loads((_SPECS / name).read_text(encoding="utf-8"))


# ------------------------------------------------------ валидная спека собирается

def test_trakt_builds_expected_slides(tmp_path):
    spec = _load("trakt.json")
    out = tmp_path / "trakt.pptx"
    result = render_mod.render(spec, out, photos_dir=str(_PHOTOS))
    assert out.is_file(), "колода не собралась"
    assert result["slides"] == len(spec["slides"])
    assert result["missing_photos"] == [], "фото demo.jpg должно найтись"
    assert len(Presentation(str(out)).slides) == len(spec["slides"])


def test_sampler_builds_every_block_type(tmp_path):
    spec = _load("sampler.json")
    out = tmp_path / "sampler.pptx"
    result = render_mod.render(spec, out, photos_dir=str(_PHOTOS))
    assert out.is_file()
    assert result["slides"] == len(spec["slides"])


# ------------------------------------------------------ нарушения роняют сборку

def test_center_anchor_overflow_hits_top_margin(tmp_path):
    # п.1 Сани, интеграция: центрированный тяжёлый стек уводит верхний блок выше
    # MARGIN — движок обязан ронять по ВЕРХНЕМУ полю, а не молча срезать сверху.
    spec = {
        "slides": [
            {
                "bg": "dark",
                "anchor": "center",
                "blocks": [
                    {"type": "heading", "role": "hero", "text": "Очень длинный заголовок в две строки для высоты", "span": 10, "gap": 40},
                    {"type": "heading", "role": "display", "text": "И ещё крупный подзаголовок ниже", "span": 10, "gap": 40},
                    {"type": "heading", "role": "h1", "text": "И третий тяжёлый блок для перегруза центра", "span": 10, "gap": 40},
                    {"type": "text", "role": "body", "content": "Хвост, который окончательно выталкивает стек за оба поля.", "span": 8},
                ],
            }
        ]
    }
    out = tmp_path / "overflow.pptx"
    with pytest.raises(CompositionError, match="верхнее поле"):
        render_mod.render(spec, out, photos_dir=str(_PHOTOS))


def test_overloaded_top_slide_fails(tmp_path):
    # Слишком плотный слайд (мало воздуха / вылет за низ) — роняет сборку.
    spec = {
        "slides": [
            {
                "bg": "light",
                "anchor": "top",
                "blocks": [
                    {"type": "heading", "role": "display", "text": "Заголовок раз", "span": 11, "gap": 30},
                    {"type": "heading", "role": "display", "text": "Заголовок два", "span": 11, "gap": 30},
                    {"type": "heading", "role": "display", "text": "Заголовок три", "span": 11, "gap": 30},
                    {"type": "heading", "role": "display", "text": "Заголовок четыре", "span": 11, "gap": 30},
                    {"type": "heading", "role": "display", "text": "Заголовок пять", "span": 11},
                ],
            }
        ]
    }
    out = tmp_path / "dense.pptx"
    with pytest.raises(CompositionError):
        render_mod.render(spec, out, photos_dir=str(_PHOTOS))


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
    result = render_mod.render(spec, out, photos_dir=str(_PHOTOS))
    assert "нет-такого.jpg" in result["missing_photos"]
    assert out.is_file(), "отсутствие фото не должно ронять сборку — только отметиться"


def test_invalid_spec_rejected_before_render(tmp_path):
    bad = {"slides": [{"bg": "purple", "anchor": "top", "blocks": [{"type": "chart"}]}]}
    out = tmp_path / "bad.pptx"
    with pytest.raises(ValueError, match="контракт"):
        render_mod.render(bad, out, photos_dir=str(_PHOTOS))
    assert not out.exists()
