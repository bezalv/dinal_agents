"""Страж дословности на НОВОМ контракте блоков (CC-04, Фаза 3).

Проверяем обход дерева слайд→блоки: контент-несущие поля (heading/text/list/steps/card)
идут в сверку; метки (eyebrow), нумерация (steps.num) и структурные поля — нет.
Реальный polza здесь НЕ дёргается.
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from pipeline.verbatim import verbatim_diff, collect_author_text, _tokens  # noqa: E402


def _spec_with(*blocks, bg="light", anchor="top"):
    return {"slides": [{"bg": bg, "anchor": anchor, "blocks": list(blocks)}]}


AUTHOR = (
    "Найти и сформулировать боль. Собрать, как работа идёт сейчас. "
    "Источник правды — прямое свидетельство, а не пересказ."
)


def test_verbatim_clean_when_all_words_present():
    spec = _spec_with(
        {"type": "eyebrow", "text": "ШАГИ"},  # метка — не слово автора
        {"type": "heading", "role": "h1", "text": "Найти и сформулировать боль"},
        {"type": "text", "role": "body", "content": "Собрать, как работа идёт сейчас"},
        {"type": "text", "role": "body",
         "content": "Источник правды — прямое свидетельство, а не пересказ"},
    )
    missing, fabricated = verbatim_diff(AUTHOR, spec)
    assert not missing, f"ложные пропажи: {dict(missing)}"
    assert not fabricated, f"ложные лишние: {sorted(fabricated)}"


def test_missing_word_is_caught():
    # композитор потерял слово «свидетельство»
    spec = _spec_with(
        {"type": "heading", "role": "h1", "text": "Найти и сформулировать боль"},
        {"type": "text", "role": "body", "content": "Собрать, как работа идёт сейчас"},
        {"type": "text", "role": "body", "content": "Источник правды — прямое, а не пересказ"},
    )
    missing, _ = verbatim_diff(AUTHOR, spec)
    assert "свидетельство" in missing, "потерянное слово автора не поймано"


def test_eyebrow_label_not_flagged_as_fabricated():
    # eyebrow сочинён композитором и НЕ встречается у автора — но это метка, не фабрикация
    spec = _spec_with(
        {"type": "eyebrow", "text": "СКВОЗНОЕ ПРАВИЛО"},
        {"type": "heading", "role": "h1", "text": "Найти и сформулировать боль"},
        {"type": "text", "role": "body", "content": "Собрать, как работа идёт сейчас"},
        {"type": "text", "role": "body",
         "content": "Источник правды — прямое свидетельство, а не пересказ"},
    )
    missing, fabricated = verbatim_diff(AUTHOR, spec)
    assert not missing
    assert "сквозное" not in fabricated and "правило" not in fabricated, \
        "метка eyebrow не должна считаться фабрикацией"


def test_fabricated_content_word_is_caught():
    spec = _spec_with(
        {"type": "heading", "role": "h1", "text": "Найти и сформулировать боль немедленно"},
        {"type": "text", "role": "body", "content": "Собрать, как работа идёт сейчас"},
        {"type": "text", "role": "body",
         "content": "Источник правды — прямое свидетельство, а не пересказ"},
    )
    _, fabricated = verbatim_diff(AUTHOR, spec)
    assert "немедленно" in fabricated, "выдуманное содержательное слово не поймано"


def test_steps_num_is_not_verbatim_but_text_is():
    spec = _spec_with(
        {"type": "steps", "items": [
            {"num": "1", "text": "Найти и сформулировать боль"},
            {"num": "2", "text": "Собрать, как работа идёт сейчас"},
        ]},
    )
    collected = collect_author_text(spec)
    assert "боль" in _tokens(collected), "текст шага должен идти в сверку"
    # нумерация — цифры, в буквенные токены не попадает вовсе
    assert "1" not in _tokens(collected)


def test_fields_label_and_text_both_verbatim():
    # у fields и метка (авторское название поля), и текст — слова автора, оба в сверке
    spec = _spec_with(
        {"type": "fields", "items": [
            {"label": "Цель шага", "text": "Получить одну ясную формулировку"},
        ]},
    )
    toks = _tokens(collect_author_text(spec))
    for w in ("цель", "шага", "получить", "формулировку"):
        assert w in toks, f"слово {w!r} из fields потеряно в сверке"


def test_structural_fields_excluded():
    spec = _spec_with(
        {"type": "heading", "role": "hero", "text": "боль", "color": "strong", "col": 0, "span": 9},
    )
    toks = _tokens(collect_author_text(spec))
    assert toks == ["боль"], f"в сверку просочилось лишнее: {toks}"
