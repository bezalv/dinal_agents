"""Детерминированный last-resort ремонт раскладки (CC-08).

Компактизация (роль заголовка + gaps) и разбивка перегруженного слайда на два — БЕЗ LLM.
Обязательный инвариант: слова автора сохраняются (verbatim), режем/переносим, не переписываем.
"""
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

from engine.render import validate_slide  # noqa: E402
from engine.brand import CompositionError  # noqa: E402
from pipeline.repair import repair_slide, RepairFailed  # noqa: E402
from pipeline.verbatim import collect_author_text, verbatim_diff  # noqa: E402

_LONG = ("Источник правды — прямое свидетельство, а не пересказ. Факты берём из самих "
         "разговоров, данных и документов, а не из чьего-то изложения как обычно бывает в жизни.")


def _fits(slide, i=3, n=6):
    try:
        validate_slide(slide, i, n, ".")
        return True
    except CompositionError:
        return False


# перегруженный список: заголовок + 5 длинных пунктов — не влезает на один слайд
_OVERLOADED_LIST = {
    "bg": "light", "anchor": "top", "blocks": [
        {"type": "heading", "role": "h1", "text": "Сквозные правила метода", "gap": 40},
        {"type": "text", "role": "body", "content": "Поверх шагов действуют сквозные правила:", "gap": 24},
        {"type": "list", "role": "body", "items": [_LONG] * 6},
    ],
}

# слегка перегруженный заголовком — лечится компактизацией без разбивки
_HEAVY_HEADING = {
    "bg": "light", "anchor": "top", "blocks": [
        {"type": "eyebrow", "text": "ЕДИНЫЙ КОНТУР", "gap": 16},
        {"type": "heading", "role": "h1", "text": "Вместе это система управления выручкой", "gap": 40},
        {"type": "steps", "items": [
            {"num": "1", "text": "Дашборды показывают, где течёт."},
            {"num": "2", "text": "Отказы возвращают списанное."},
            {"num": "3", "text": "Тонус чинит навык на реальных возражениях."},
            {"num": "4", "text": "Робот масштабирует касания."},
        ], "gap": 32},
        {"type": "text", "role": "small", "content": "Замкнутый цикл управления выручкой.", "color": "muted"},
    ],
}


def test_overloaded_slide_fails_without_repair():
    assert not _fits(_OVERLOADED_LIST), "фикстура должна честно не влезать (иначе тест ничего не проверяет)"


def test_repair_splits_overloaded_list_into_two_passing_slides():
    result = repair_slide(_OVERLOADED_LIST, 3, 6, ".")
    assert len(result) == 2, "перегруженный список должен разбиться на два слайда"
    assert _fits(result[0], 3, 7) and _fits(result[1], 4, 7), "обе половины проходят дизайн-код"


def test_repair_split_preserves_verbatim():
    # ОБЯЗАТЕЛЬНЫЙ инвариант: слова автора слайда целиком сохранены в сумме половин.
    author = collect_author_text({"slides": [_OVERLOADED_LIST]})
    result = repair_slide(_OVERLOADED_LIST, 3, 6, ".")
    missing, fabricated = verbatim_diff(author, {"slides": result})
    assert not missing, f"ремонт потерял слова автора: {missing}"
    assert not fabricated, f"ремонт выдумал слова: {fabricated}"


def test_repair_compacts_heavy_heading_without_splitting():
    result = repair_slide(_HEAVY_HEADING, 3, 6, ".")
    assert len(result) == 1, "заголовочный перегруз лечится компактизацией, без разбивки"
    assert _fits(result[0], 3, 6)
    # дословность цела и при компактизации
    author = collect_author_text({"slides": [_HEAVY_HEADING]})
    missing, fabricated = verbatim_diff(author, {"slides": result})
    assert not missing and not fabricated


def test_repair_returns_valid_slides_only():
    # что бы ни вернул ремонт — оно проходит движок
    for slide in (_OVERLOADED_LIST, _HEAVY_HEADING):
        for k, s in enumerate(repair_slide(slide, 3, 6, ".")):
            assert _fits(s, 3 + k, 8)
