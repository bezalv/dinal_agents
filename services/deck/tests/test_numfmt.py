"""Типографика чисел (CC-07): группировка/₽/запятая; беречь годы/шаги/телефоны/диапазоны;
инвариант — дословность СЛОВ не задета (страж сверяет буквы, цифры вне сверки)."""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

from pipeline import numfmt as nf  # noqa: E402
from pipeline.verbatim import collect_author_text, verbatim_diff  # noqa: E402

NNBSP = " "


# ---------------------------------------------------------------- форматирует

def test_groups_integers_of_five_or_more_digits():
    assert nf.format_number_text("1132269") == f"1{NNBSP}132{NNBSP}269"


def test_narrow_space_before_ruble_and_grouping():
    assert nf.format_number_text("1132269 ₽") == f"1{NNBSP}132{NNBSP}269{NNBSP}₽"
    # без пробела в исходнике — тоже добавляем узкий
    assert nf.format_number_text("1132269₽") == f"1{NNBSP}132{NNBSP}269{NNBSP}₽"


def test_decimal_point_becomes_russian_comma():
    assert nf.format_number_text("×2.4") == "×2,4"
    assert nf.format_number_text("рост 2.5%") == "рост 2,5%"


def test_ruble_binds_to_unit_word_not_just_digit():
    # баг вёрстки: «89,8 млн ₽» рвал ₽ на новую строку — привязываем узкой шпацией
    out = nf.format_number_text("89,8 млн ₽ потерь")
    assert f"млн{NNBSP}₽" in out, out
    assert f"89,8{NNBSP}млн" in out, out


def test_ruble_binds_to_plain_number():
    assert nf.format_number_text("250000 ₽") == f"250{NNBSP}000{NNBSP}₽"


def test_idempotent():
    for src in ("1132269 ₽", "89,8 млн ₽", "12 992 031 ₽"):
        once = nf.format_number_text(src)
        assert nf.format_number_text(once) == once, src


# ------------------------------------------------------------------- бережёт

def test_year_is_not_grouped():
    assert nf.format_number_text("в 2026 году") == "в 2026 году"


def test_four_digit_integer_is_not_grouped():
    assert nf.format_number_text("5000 ₽") == f"5000{NNBSP}₽"


def test_range_of_single_digits_is_untouched():
    assert nf.format_number_text("шаги 1–5") == "шаги 1–5"


def test_contiguous_phone_is_not_grouped():
    # прогон ≥10 цифр — телефон/идентификатор, не сумма
    assert nf.format_number_text("89001234567") == "89001234567"


def test_plus_prefixed_run_is_not_grouped():
    assert nf.format_number_text("+79001234567") == "+79001234567"


def test_fully_spaced_phone_survives():
    # реальные контакт-слайды: все прогоны <5 цифр → нетронуты
    assert nf.format_number_text("+7 900 123-45-67") == "+7 900 123-45-67"


def test_sentence_final_dot_not_touched():
    assert nf.format_number_text("итого 5.") == "итого 5."


# --------------------------------------------------------- обход полей спеки

def test_formats_across_all_content_bearing_fields():
    spec = {
        "slides": [
            {
                "bg": "dark",
                "anchor": "top",
                "blocks": [
                    {"type": "eyebrow", "text": "02 · ОТКАЗЫ"},  # навигация — не форматируем
                    {"type": "number", "role": "hero", "text": "1132269"},
                    {"type": "text", "role": "body", "content": "возврат 1132269 ₽"},
                    {"type": "text", "role": "body", "content": ["строка 250000 ₽", "и ещё 2026 год"]},
                    {"type": "list", "role": "body", "items": ["сумма 340000"]},
                    {"type": "steps", "items": [{"num": "100000", "text": "порог 100000"}]},
                    {"type": "card", "paras": ["карточка 500000 ₽"]},
                    {"type": "fields", "items": [{"label": "Итог 12345", "text": "остаток 67890"}]},
                ],
            }
        ]
    }
    out = nf.format_numbers_in_spec(spec)
    b = out["slides"][0]["blocks"]
    assert b[0]["text"] == "02 · ОТКАЗЫ"  # eyebrow нетронут
    assert b[1]["text"] == f"1{NNBSP}132{NNBSP}269"
    assert b[2]["content"] == f"возврат 1{NNBSP}132{NNBSP}269{NNBSP}₽"
    assert b[3]["content"][0] == f"строка 250{NNBSP}000{NNBSP}₽"
    assert b[3]["content"][1] == "и ещё 2026 год"  # год цел
    assert b[4]["items"][0] == f"сумма 340{NNBSP}000"
    assert b[5]["items"][0]["num"] == "100000"  # steps.num служебный — не тронут
    assert b[5]["items"][0]["text"] == f"порог 100{NNBSP}000"
    assert b[6]["paras"][0] == f"карточка 500{NNBSP}000{NNBSP}₽"
    assert b[7]["items"][0]["label"] == f"Итог 12{NNBSP}345"
    assert b[7]["items"][0]["text"] == f"остаток 67{NNBSP}890"
    # исходник не мутирован
    assert spec["slides"][0]["blocks"][1]["text"] == "1132269"


# ---------------------------------------------------- инвариант дословности

def test_number_formatting_does_not_disturb_verbatim():
    """Форматирование чисел не создаёт ни пропавших, ни выдуманных СЛОВ автора."""
    spec = {
        "slides": [
            {
                "bg": "dark",
                "anchor": "top",
                "blocks": [
                    {"type": "heading", "role": "h2", "text": "Реанимировано отказов"},
                    {"type": "number", "role": "hero", "text": "1132269"},
                    {"type": "text", "role": "body", "content": "Возврат составил 1132269 ₽ за 2026 год"},
                    {"type": "fields", "items": [{"label": "Итог", "text": "рост ×2.4 к 250000"}]},
                ],
            }
        ]
    }
    author_before = collect_author_text(spec)
    formatted = nf.format_numbers_in_spec(spec)
    missing, fabricated = verbatim_diff(author_before, formatted)
    assert missing == {} or not missing, f"пропали слова: {missing}"
    assert not fabricated, f"выдуманы слова: {fabricated}"


# ------------------------------------------------- CC-27 Ф3: дата — не десятичная дробь

def test_date_keeps_its_dots():
    """«до 29.09.25г» — календарная запись, а не число.

    Живой прогон CC-26: заголовок слайда 9 приехал как «29,09,25г», а кикер того же
    слайда — как «29.09.25Г». Одна дата, два написания, и оба видит клиент.
    """
    assert nf.format_number_text("При условии заключения договора до 29.09.25г") == \
        "При условии заключения договора до 29.09.25г"
    assert nf.format_number_text("ПРИ УСЛОВИИ ЗАКЛЮЧЕНИЯ ДОГОВОРА ДО 29.09.25Г") == \
        "ПРИ УСЛОВИИ ЗАКЛЮЧЕНИЯ ДОГОВОРА ДО 29.09.25Г"


def test_both_writings_of_the_same_date_come_out_alike():
    """Кикер и заголовок обязаны показать дату ОДИНАКОВО — иначе слайд спорит сам с собой."""
    kicker = nf.format_number_text("ПРИ УСЛОВИИ ЗАКЛЮЧЕНИЯ ДОГОВОРА ДО 29.09.25Г")
    heading = nf.format_number_text("При условии заключения договора до 29.09.25г")
    assert kicker.lower().split("до ")[-1] == heading.lower().split("до ")[-1]


def test_full_year_and_ranges_survive():
    assert nf.format_number_text("с 01.02.2026 по 31.12.2026") == "с 01.02.2026 по 31.12.2026"
    assert nf.format_number_text("29.09.25–15.10.25") == "29.09.25–15.10.25"


def test_decimal_fraction_still_becomes_a_comma():
    """Правило узкое: цифры вокруг точки — ещё не дата."""
    assert nf.format_number_text("рост в 2.4 раза") == "рост в 2,4 раза"
    assert nf.format_number_text("2.5% годовых") == "2,5% годовых"
    # Три группы, но невозможные день и месяц — не календарь.
    assert nf.format_number_text("10.20.30") == "10,20,30"
