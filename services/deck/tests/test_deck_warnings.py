"""Мягкие дек-уровневые проверки методологии (CC-07): предупреждают, НЕ роняют сборку.
Проверяем чистую функцию deck_warnings(spec) — рендер не нужен."""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine.render import deck_warnings  # noqa: E402


def _slide(bg, *blocks):
    return {"bg": bg, "anchor": "top", "blocks": list(blocks) or [{"type": "eyebrow", "text": "x"}]}


def _num(role):
    return {"type": "number", "role": role, "text": "10"}


# ------------------------------------------------------------------- фоны

def test_three_base_backgrounds_warns():
    spec = {"slides": [_slide("dark"), _slide("dark"), _slide("light"), _slide("light"),
                       _slide("chalk"), _slide("chalk")]}
    w = deck_warnings(spec)
    assert any("фон" in m.lower() for m in w), w


def test_two_base_plus_single_accent_break_is_clean():
    # dark и light — основы (по ≥2 слайда), accent — единичный разрыв: не считается основой
    spec = {"slides": [_slide("dark"), _slide("dark"), _slide("light"), _slide("light"),
                       _slide("accent")]}
    assert not any("фон" in m.lower() for m in deck_warnings(spec))


# ------------------------------------------------------------- шкала цифр

def test_mixed_number_scale_warns():
    spec = {"slides": [_slide("dark", _num("hero")), _slide("dark", _num("display")),
                       _slide("light", _num("hero"))]}
    assert any("шкал" in m.lower() or "цифр" in m.lower() for m in deck_warnings(spec))


def test_uniform_number_scale_is_clean():
    spec = {"slides": [_slide("dark", _num("hero")), _slide("dark", _num("hero")),
                       _slide("light", _num("hero"))]}
    assert not any("шкал" in m.lower() or "цифр" in m.lower() for m in deck_warnings(spec))


def test_clean_deck_has_no_warnings():
    spec = {"slides": [_slide("dark", _num("hero")), _slide("light"), _slide("dark")]}
    assert deck_warnings(spec) == []
