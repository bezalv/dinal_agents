"""Мягкие дек-уровневые проверки методологии (CC-07): предупреждают, НЕ роняют сборку.
Проверяем чистую функцию deck_warnings(spec) — рендер не нужен."""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine.measure import deck_warnings  # noqa: E402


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


def test_light_chalk_base_plus_single_dark_finale_is_clean():
    # CC-10: белый+мел — база, единичный тёмный финал — легитимная пунктуация
    spec = {"slides": [_slide("light"), _slide("light"), _slide("chalk"), _slide("chalk"),
                       _slide("dark")]}
    w = deck_warnings(spec)
    assert not any("фон" in m.lower() for m in w)
    assert not any("тёмных" in m.lower() for m in w)


def test_more_than_one_dark_slide_warns():
    # CC-10: тёмный — редкий драматичный ход, максимум один на колоду
    spec = {"slides": [_slide("light"), _slide("light"), _slide("dark"), _slide("dark")]}
    assert any("тёмных" in m.lower() for m in deck_warnings(spec))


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
    # канон CC-10: светлая база + один тёмный финал
    spec = {"slides": [_slide("light", _num("hero")), _slide("chalk"), _slide("dark")]}
    assert deck_warnings(spec) == []


# ------------------------------------------- вертикальный баланс (CC-09, правка Сани)

def test_top_heavy_slide_warns_about_empty_bottom():
    # ≥3 блоков, стек занимает малую долю рабочей высоты, fields нет (растяжке нечего тянуть)
    spec = {"slides": [_slide(
        "light",
        {"type": "eyebrow", "text": "РАЗДЕЛ"},
        {"type": "heading", "role": "h3", "text": "Заголовок"},
        {"type": "text", "role": "body", "content": "Один короткий абзац."},
    )]}
    assert any("высот" in m for m in deck_warnings(spec)), deck_warnings(spec)


def test_one_thought_slide_is_not_flagged():
    # 1-2 блока — легитимная «одна мысль», чек баланса молчит
    spec = {"slides": [_slide(
        "dark",
        {"type": "heading", "role": "display", "text": "Проверки бинарны"},
        {"type": "text", "role": "lead", "content": "Критерий отвечает да или нет"},
    )]}
    assert not any("высот" in m for m in deck_warnings(spec))


def test_fields_slide_not_flagged_engine_stretch_fills_bottom():
    # слайд с fields не флажится: движок сам растягивает поля вниз (2b в _render_slide)
    spec = {"slides": [_slide(
        "light",
        {"type": "heading", "role": "h2", "text": "Шаг 1. Боль и цель"},
        {"type": "text", "role": "body", "content": "Что делаем. Определяем главную проблему."},
        {"type": "fields", "items": [
            {"label": "Цель шага", "text": "Получить ясную формулировку."},
            {"label": "Конечный продукт", "text": "Карта боли составлена."},
            {"label": "Проверка", "text": "Боль сформулирована одним предложением."},
        ]},
    )]}
    assert not any("высот" in m for m in deck_warnings(spec)), deck_warnings(spec)
