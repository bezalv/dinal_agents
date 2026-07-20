"""Движок дизайн-кода — ГЛАВНАЯ страховка CC-04.

На КАЖДОЕ правило Canvas — тест, что нарушение роняет сборку `CompositionError`.
Модель физически не может обойти дизайн-код: других величин у неё нет, а проверки
роняют генерацию. Здесь мы доказываем, что проверки действительно роняют.
"""
import sys
from pathlib import Path

import pytest
from pptx import Presentation

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine.brand import (  # noqa: E402
    Canvas, CompositionError, MARGIN, SLIDE_H, SLIDE_W, px,
)


def _canvas():
    prs = Presentation()
    prs.slide_width, prs.slide_height = px(SLIDE_W), px(SLIDE_H)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    return Canvas(slide, "тест")


# ------------------------------------------------------------------ доминанта

def test_no_dominance_all_same_size_fails():
    c = _canvas()
    c.sizes = [40, 40]
    with pytest.raises(CompositionError, match="одного кегля"):
        c._check_dominance()


def test_weak_dominance_below_2x_fails():
    c = _canvas()
    c.sizes = [60, 40]  # 1.5x < 2.0x
    with pytest.raises(CompositionError, match="доминанта"):
        c._check_dominance()


def test_strong_dominance_passes():
    c = _canvas()
    c.sizes = [150, 24, 14]  # 6.25x
    c._check_dominance()  # не роняет


def test_exact_2x_dominance_passes():
    c = _canvas()
    c.sizes = [40, 20]  # ровно 2.0x — граница включительно
    c._check_dominance()


def test_reading_slide_uniform_small_sizes_exempt():
    # Калибровка: слайд-читалка без заголовка ≥40px (3 равные карточки body=20)
    # — параллельный паттерн, доминанту не навязываем.
    c = _canvas()
    c.sizes = [20, 20, 20]
    c._check_dominance()  # не роняет


def test_reading_slide_close_sizes_exempt():
    # метка small(16) + абзац body(20): 1.25x, но нет заголовка ≥40 — читалка, проходит.
    c = _canvas()
    c.sizes = [20, 16]
    c._check_dominance()


def test_headline_slide_still_needs_dominance():
    # Есть заголовок h2=40, но следующий 28 — 1.4x: слайд-заявление обязан иметь доминанту.
    c = _canvas()
    c.sizes = [40, 28]
    with pytest.raises(CompositionError, match="доминанта"):
        c._check_dominance()


# -------------------------------------------------------------------- акценты

def test_too_many_accents_fails():
    c = _canvas()
    c.accents = 3
    with pytest.raises(CompositionError, match="акцент"):
        c._check_accents()


def test_two_accents_pass():
    c = _canvas()
    c.accents = 2
    c._check_accents()


# --------------------------------------------------------------------- поля

def test_bottom_overflow_fails():
    c = _canvas()
    c.boxes = [(MARGIN, SLIDE_H - MARGIN, 200, 120, False)]  # уходит за низ
    with pytest.raises(CompositionError, match="нижнее поле"):
        c._check_bounds()


def test_top_overflow_fails():
    # п.1 Сани: центрированный тяжёлый слайд уводит верхний блок выше MARGIN —
    # это НЕ должно молча пройти. Проверка верхнего поля обязана ронять.
    c = _canvas()
    c.boxes = [(MARGIN, 10, 200, 120, False)]  # y=10 < MARGIN=72
    with pytest.raises(CompositionError, match="верхнее поле"):
        c._check_bounds()


def test_bleed_box_ignores_bounds():
    c = _canvas()
    c.boxes = [(700, 0, 580, SLIDE_H, True)]  # фото на вылет — законно за полями
    c._check_bounds()  # не роняет


def test_within_bounds_passes():
    c = _canvas()
    c.boxes = [(MARGIN, MARGIN, 300, 200, False)]
    c._check_bounds()


# --------------------------------------------------------------------- воздух

def test_air_below_45_percent_fails():
    c = _canvas()
    # занять 60% площади слайда -> воздуха 40% < 45%
    c.boxes = [(0, 0, SLIDE_W, SLIDE_H * 0.6, False)]
    with pytest.raises(CompositionError, match="воздух"):
        c._check_air()


def test_enough_air_passes():
    c = _canvas()
    c.boxes = [(0, 0, SLIDE_W, SLIDE_H * 0.3, False)]  # 70% воздуха
    c._check_air()


# --------------------------------------------------------------------- осколок (CC-05b)

def test_orphan_lone_small_block_fails():
    # одинокий мелкий блок (small=16, без заголовка) на почти пустом холсте — сирота
    c = _canvas()
    c.sizes = [16]
    c.boxes = [(MARGIN, MARGIN, 300, 30, False)]  # ~2% занятости
    with pytest.raises(CompositionError, match="осколок"):
        c._check_orphan()


def test_slide_with_heading_is_not_orphan():
    # есть настоящий заголовок (display=88) — это заявление, не осколок, даже если пусто
    c = _canvas()
    c.sizes = [88]
    c.boxes = [(MARGIN, MARGIN, 400, 120, False)]
    c._check_orphan()  # не роняет


def test_filled_small_slide_is_not_orphan():
    # мелкий кегль, но холст занят достаточно (много labeled-строк) — не сирота
    c = _canvas()
    c.sizes = [16, 16, 16]
    c.boxes = [(MARGIN, MARGIN, 900, 260, False)]  # ~25% занятости
    c._check_orphan()


def test_sparse_h3_slide_is_not_orphan():
    # h3-заголовок (28) считается заголовком — разреженный слайд с ним не сирота (не ложный алерт)
    c = _canvas()
    c.sizes = [28, 20]
    c.boxes = [(MARGIN, MARGIN, 400, 60, False)]  # ~2% занятости, но есть h3
    c._check_orphan()
