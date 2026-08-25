"""shot (CC-06 Фаза 1): рамка-пруф под приложенный скриншот + коллизия картинка↔текст.

Скрин — чужая картинка (Bitrix), живёт в нейтральной рамке в СВОЕЙ зоне; дизайн-код
держит текст слайда. Движок обязан ловить наезд картинки на текст (CompositionError).
Эталон — .scratch/sell/sell-sheet.jpg слайд 04.
"""
import sys
from pathlib import Path

import pytest
from pptx import Presentation

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine import measure as render_mod  # noqa: E402
from pipeline.webbuild import render_deck  # noqa: E402
from engine.brand import CompositionError  # noqa: E402
from pipeline.verbatim import collect_author_text  # noqa: E402

_PHOTOS = str(_ROOT / "tests" / "fixtures" / "photos")


def _slide(*blocks, bg="light", anchor="top"):
    return {"bg": bg, "anchor": anchor, "blocks": list(blocks)}


# ------------------------------------------------------------------ рендер/замер

def test_shot_in_flow_renders_and_passes_checks(tmp_path):
    spec = {"slides": [_slide(
        {"type": "heading", "role": "h2", "text": "Доказательство", "gap": 24},
        {"type": "shot", "source": "demo.jpg", "caption": "скриншот: дашборд «Реанимировано»",
         "height": 300, "span": 8},
    )]}
    out = tmp_path / "shot.pptx"
    result = render_deck(spec, out, photos_dir=_PHOTOS)
    assert out.is_file()
    assert result["missing_photos"] == []
    assert len(Presentation(str(out)).slides) == 1


def test_shot_minimal_without_caption_renders(tmp_path):
    spec = {"slides": [_slide(
        {"type": "heading", "role": "h2", "text": "Скрин", "gap": 24},
        {"type": "shot", "source": "demo.jpg", "height": 280, "span": 7},
    )]}
    result = render_deck(spec, tmp_path / "s.pptx", photos_dir=_PHOTOS)
    assert result["missing_photos"] == []


def test_shot_measures_explicit_and_default_height():
    # CC-12 Ф1: замер получает ширину от зоны — блок её больше не выдумывает.
    w = 800
    assert render_mod.measure_block({"type": "shot", "source": "x.png", "height": 300}, w) == 300.0
    assert render_mod.measure_block({"type": "shot", "source": "x.png"}, w) == float(
        render_mod._SHOT_DEFAULT_H)


def test_shot_right_zone_is_out_of_flow_text_lives_left():
    # эталон sell-04: текст слева в дизайн-коде, рамка-пруф справа — не мешают друг другу
    slide = _slide(
        {"type": "eyebrow", "text": "02 · ОТКАЗЫ · РЕЗУЛЬТАТ", "gap": 16, "span": 5},
        {"type": "number", "role": "display", "text": "1 132 269 ₽", "span": 5, "gap": 16},
        {"type": "text", "role": "body", "content": "уже вернулись в кассу.", "span": 5},
        {"type": "shot", "source": "demo.jpg", "caption": "дашборд «Реанимировано»",
         "region": "right"},
        bg="dark", anchor="center",
    )
    render_mod.validate_slide(slide, 2, 5, _PHOTOS)  # не кидает


def test_missing_screenshot_reported_not_fatal(tmp_path):
    spec = {"slides": [_slide(
        {"type": "heading", "role": "h2", "text": "Скрин", "gap": 24},
        {"type": "shot", "source": "IMG_2026.png", "height": 280, "span": 7},
    )]}
    result = render_deck(spec, tmp_path / "m.pptx", photos_dir=_PHOTOS)
    assert result["missing_photos"] == ["IMG_2026.png"], "битый источник — в missing, не краш"


# ------------------------------------------------------------- коллизия картинка↔текст

def test_text_under_right_shot_frame_raises_collision():
    # Явная высокая рамка (на всю рабочую высоту) + широкий заголовок сверху — наезд.
    slide = _slide(
        {"type": "heading", "role": "h2",
         "text": "Очень длинный заголовок который тянется на всю ширину слайда и заезжает под рамку скрина",
         "span": 12, "gap": 24},
        {"type": "shot", "source": "demo.jpg", "region": "right", "height": 560},
        bg="dark",
    )
    with pytest.raises(CompositionError, match="налезает на текст"):
        render_mod.validate_slide(slide, 2, 5, _PHOTOS)


def test_right_shot_default_height_is_centered_band_not_full_wall():
    # Калибровка primary CC-06: дефолтная right-рамка ~360px по центру (эталон sell-04),
    # НЕ стена во всю высоту — иначе воздух валится на любом живом слайде.
    # CC-12: константа читается из ЕДИНОГО источника геометрии (engine/layout.py) —
    # через рендер она была видна лишь как ре-экспорт.
    from engine.layout import SHOT_RIGHT_DEFAULT_H
    assert SHOT_RIGHT_DEFAULT_H == 360


def test_text_over_bleed_photo_is_legal():
    # bleed-фото — фон на вылет (правая зона, как в ТРАКТе): широкий заголовок ЗАЕЗЖАЕТ
    # в зону фото, и это легально — bleed исключён из коллизий (фон, не вставка).
    slide = _slide(
        {"type": "heading", "role": "h2",
         "text": "Широкий заголовок дотянувшийся до зоны фонового фото справа",
         "span": 10, "gap": 24},
        {"type": "text", "role": "body", "content": "Текст слайда.", "span": 5},
        {"type": "image", "source": "demo.jpg", "mode": "cover", "bleed": True, "region": "right"},
        bg="dark",
    )
    render_mod.validate_slide(slide, 2, 5, _PHOTOS)  # не кидает


def test_valid_layout_with_shot_still_passes_full_deck(tmp_path):
    # регрессия: колода из текста + shot в потоке собирается end-to-end
    spec = {"slides": [
        _slide({"type": "heading", "role": "display", "text": "Отчёт"}, bg="dark", anchor="center"),
        _slide(
            {"type": "eyebrow", "text": "ДОКАЗАТЕЛЬСТВО", "gap": 16},
            {"type": "heading", "role": "h2", "text": "Дашборд показывает возврат", "gap": 24},
            {"type": "shot", "source": "demo.jpg", "caption": "скриншот из Bitrix24",
             "height": 300, "span": 8},
        ),
    ]}
    result = render_deck(spec, tmp_path / "deck.pptx", photos_dir=_PHOTOS)
    assert result["slides"] == 2


# ----------------------------------------------------------------- дословность

def test_shot_caption_is_navigation_not_author_words():
    # подпись рамки — служебная навигация (как eyebrow): в сверку дословности не входит
    spec = {"slides": [_slide(
        {"type": "shot", "source": "x.png", "caption": "подпись сочинённая композитором"},
    )]}
    assert collect_author_text(spec) == ""
