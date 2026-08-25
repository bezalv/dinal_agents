"""CC-12 Ф1: layout.py — единственный источник геометрии.

Смысл фазы не в новых возможностях, а в том, что координаты считаются В ОДНОМ месте:
рисование, проверки и дек-предупреждения читают один и тот же resolve_layout. Пока
источников было два (рендер считал на ходу, deck_warnings пересчитывал по-своему),
расхождение было вопросом времени и его никто бы не заметил.
"""
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine import layout, measure as render_mod  # noqa: E402
from engine.brand import CHROME_RECTS, MEASURE_LOGO_H, LOGO_AR, MARGIN, SLIDE_H, SLIDE_W  # noqa: E402


def _slide(*blocks, bg="light", anchor="top"):
    return {"bg": bg, "anchor": anchor, "blocks": list(blocks)}


# ------------------------------------------------------------------ зоны

def test_flow_zone_is_the_working_area():
    zones = layout.resolve_zones(_slide({"type": "text", "role": "body", "content": "x"}))
    z = zones["main"]
    assert (z.x, z.y, z.w, z.h) == (MARGIN, MARGIN, SLIDE_W - 2 * MARGIN, SLIDE_H - 2 * MARGIN)
    assert z.layer == "content"


def test_zone_local_grid_matches_global_grid_for_full_width():
    # Гарантия побитности Ф1: локальная сетка зоны шириной с рабочую область
    # тождественна глобальной brand.col().
    from engine.brand import col
    zone = layout.resolve_zones(_slide({"type": "rule"}))["main"]
    for col_i, span in ((0, 12), (2, 8), (6, 6), (7, 5)):
        block = {"type": "rule", "col": col_i, "span": span}
        assert layout.block_xw(block, zone) == pytest.approx(col(col_i, span))


# --------------------------------------------------- один источник для всех потребителей

def test_render_does_not_recompute_geometry():
    # Рендер обязан ПРИНИМАТЬ прямоугольник, а не вычислять его: сигнатура — контракт.
    import inspect
    sig = inspect.signature(render_mod._render_block)
    assert "rect" in sig.parameters, "_render_block должен принимать rect из resolve_layout"
    assert "y" not in sig.parameters, "самостоятельный расчёт координат недопустим"


def test_measure_requires_width_from_zone():
    # measure_block(block) без ширины больше не существует: ширину даёт зона.
    with pytest.raises(TypeError):
        layout.measure_block({"type": "rule"})


def test_deck_warnings_reads_the_same_source():
    # Слайд, плотно занимающий высоту, не должен получать предупреждение о пустом низе.
    dense = _slide(
        {"type": "heading", "role": "h2", "text": "Заголовок слайда", "gap": 32},
        {"type": "text", "role": "body", "content": ["Абзац один." * 8, "Абзац два." * 8], "gap": 24},
        {"type": "fields", "items": [
            {"label": "Цель", "text": "Первое значение поля." * 3},
            {"label": "Продукт", "text": "Второе значение поля." * 3},
            {"label": "Проверка", "text": "Третье значение поля." * 3},
        ]},
    )
    assert not any("рабочей высоты" in w for w in render_mod.deck_warnings({"slides": [dense]}))


# ------------------------------------------------------- инвариант инка и steps

def test_container_inks_once_not_twice():
    """Инкает ЛИБО контейнер, ЛИБО его содержимое — не оба. Двойной инк завышал бы
    плотность и ложно ронял воздух; на зонах это стало бы систематикой."""
    from pptx import Presentation
    from engine.brand import Canvas, background, px
    prs = Presentation()
    prs.slide_width, prs.slide_height = px(SLIDE_W), px(SLIDE_H)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background(slide, prs, render_mod.BG_FILL["light"])
    c = Canvas(slide, "тест")
    card = {"type": "card", "paras": ["Короткая мысль в карточке."], "span": 6}
    item = [it for it in layout.resolve_layout(_slide(card)) if it.kind == "flow"][0]
    render_mod._render_block(c, card, (item.x, item.y, item.w), "light", ".", [])
    assert len(c.boxes) == 1, f"карточка должна инкать один раз, а не {len(c.boxes)}"


def test_steps_geometry_is_relative_to_the_block_box():
    # В узкой зоне номер и текст обязаны жить ВНУТРИ бокса, а не по абсолютным полям.
    x, w = 600.0, 400.0
    text_x, text_w, num_w = layout.steps_geometry(x, w)
    assert x < text_x < x + w
    assert text_x + text_w <= x + w + 1
    assert 0 < num_w <= 150


def test_chrome_rects_are_declared_not_hardcoded():
    # Величины знака больше не вписаны в тест руками: он сверяется с ЕДИНСТВЕННЫМ
    # описанием знака в движке. Иначе тест «не хардкодь» сам был хардкодом.
    logo = CHROME_RECTS["logo"]
    assert logo[0] == MARGIN and logo[1] == SLIDE_H - MARGIN - MEASURE_LOGO_H
    assert logo[3] == MEASURE_LOGO_H and abs(logo[2] / logo[3] - LOGO_AR) < 1e-6
    assert CHROME_RECTS["slide_number"][0] > SLIDE_W / 2


def test_section_number_is_told_apart_from_a_sum():
    """«01 Дашборды CRM» — раздел, «12 992 031 ₽» — сумма. Признак один на весь конвейер.

    Живой прогон CC-23в: композитор записал номер вместе с названием, раздел перестал
    узнаваться — пропали и цифра-подложка, и меловой фон отбивки. А наивная починка
    «первый токен — цифра» записала в разделы слайды с крупными суммами.
    """
    from engine.layout import nav_number_of
    assert nav_number_of("01") == "01"
    assert nav_number_of("02 Отказы") == "02"
    assert nav_number_of("04 Робот-звонильщик") == "04"
    assert nav_number_of("12 992 031 ₽") is None
    assert nav_number_of("1 132 269 ₽") is None
    assert nav_number_of("Дашборды CRM") is None
    assert nav_number_of("2026 год") is None
