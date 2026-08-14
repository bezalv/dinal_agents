#!/usr/bin/env python3
"""
ДИНАЛ · числа со скриншота — в типографику слайда (CC-22 Ф2).

Разбор эталона показал, где мы боролись не с тем. Мы полгода делали читаемым САМ скриншот
(рамки, пропорции, увеличенные фрагменты). Эталон читает скриншот ЗА зрителя: ключевые
числа набраны на слайде крупно, а сам скрин стоит рядом уликой — «цифры настоящие,
вот источник». Щуриться в чужой интерфейс не нужно никому.

Здесь готовится ВХОД для композитора: какие числа он вправе поднять в типографику.

ПРАВИЛО ДОСЛОВНОСТИ (жёсткое). В типографику попадает только число, которое есть
И на скриншоте (его увидел vision), И в тексте сотрудника. Число, которого в тексте нет,
остаётся внутри улики: сочинять за автора данные мы не будем — ни числом, ни подписью.
Поэтому здесь нет никакой генерации: только пересечение двух множеств.

Кэш разборов (CC-06) уже лежит рядом с прогоном — новых вызовов зрения не делается.
"""
import re

from placement import _slide_text

# Сверка идёт по ЗНАЧЕНИЮ, а не по длине прогона цифр. Сверка размещения (`placement`)
# берёт только длинные прогоны (≥3 цифр) — ей нужно понять, «та ли это картинка», и
# короткое совпадение там шум. Здесь задача другая: эталон поднимает в типографику и
# «60 из 227», и «11,5 дня», и «4 дня» — отбросив короткие, мы потеряли бы ровно то,
# ради чего всё затевалось. Защита от случайного совпадения — не длина, а требование
# присутствия числа СРАЗУ в двух источниках: на скриншоте и в тексте сотрудника.
_VALUE = re.compile(r"\d[\d\s  ]*(?:[.,]\d+)?")

# Хвост после числа: единица или слово автора («дней», «₽», «%», «сделок»). Он не участвует
# в сравнении, но едет в подсказку — чтобы модель видела смысл числа, а не голую цифру.
_TAIL = re.compile(r"\s*(?:[₽%]|[^\W\d_]{2,12})")


def _normalize(value):
    """Число как ЗНАЧЕНИЕ: «12 992 031» и «12992031» — одно и то же, «11.5» и «11,5» тоже."""
    out = set()
    for match in _VALUE.finditer(value or ""):
        cleaned = re.sub(r"[\s  ]", "", match.group(0)).replace(",", ".").rstrip(".")
        if not cleaned:
            continue
        try:
            out.add(f"{float(cleaned):g}")
        except ValueError:
            continue
    return out


def _data_text(slide):
    """Текст слайда БЕЗ навигации.

    Кикер «01 · ДАШБОРДЫ CRM» — это номер раздела, а не данные: без этого отсева «01»
    со скрина «подтверждало» номер раздела и лезло в кандидаты.
    """
    parts = []
    for block in slide.get("blocks", []):
        if block.get("type") == "eyebrow":
            continue
        parts.append(_slide_text({"blocks": [block]}))
    return " ".join(p for p in parts if p)


def _values_in_text(text):
    """{значение: авторское написание с хвостом}. Хвост — единица или слово автора.

    Голое короткое число без единицы в кандидаты не берём: «4» и «01» встречаются
    на любом экране, и подтверждать ими нечего. Длинные суммы и дробные значения
    самодостаточны — их случайное совпадение практически исключено.
    """
    values = {}
    for digits, raw, unit, prefix in _scan(text):
        if any(prefix.startswith(word) for word in _ORDINAL_BEFORE):
            continue
        phrase = re.sub(r"\s+", " ", f"{raw} {unit}").strip()
        values.setdefault(digits, (phrase, unit))
    return values


def _scan(text):
    """(значение, авторское написание, хвост) для каждого числа в строке."""
    for match in _VALUE.finditer(text or ""):
        raw = match.group(0).strip(" .,")
        if not raw:
            continue
        tail = _TAIL.match(text, match.start() + len(match.group(0)))
        unit = (tail.group(0).strip() if tail else "")
        before = text[:match.start()].rstrip().split()[-1:] if match.start() else []
        prefix = (before[0].lower().strip("«»\"'.,:;") if before else "")
        for digits in _normalize(raw):
            yield digits, raw, unit, prefix


# Слова, после которых число — ПОРЯДКОВОЕ, а не данные. Экран показывает счётчики
# голыми числами, поэтому отличить «60 зависших» от «шага 4» по самому числу нельзя —
# отличается то, что стоит ПЕРЕД ним.
_ORDINAL_BEFORE = ("шаг", "пункт", "этап", "слайд", "раздел", "версия", "№", "часть")


def _same_unit(left, right):
    """Хвосты значат одно и то же: «дн» и «дней», «₽» и «₽».

    Полное совпадение требовать нельзя (экран пишет «11.5 дн», автор — «11,5 дней»),
    поэтому сравниваем начало слова. Символы валюты и процента сравниваются как есть.
    """
    left, right = (left or "").lower(), (right or "").lower()
    if not left or not right:
        return False
    if left in "₽%" or right in "₽%":
        return left == right
    return left[:2] == right[:2]


def numbers_on_shot(analysis):
    """Числа, которые зрение увидело на картинке. Пусто — если картинка не распознана."""
    if not analysis or analysis.get("kind") == "unrecognized":
        return []
    return [str(n) for n in analysis.get("numbers", []) if str(n).strip()]


def candidates_for_slide(slide, analyses):
    """Числа слайда, подтверждённые скриншотом.

    Возвращает список записей `{"value", "digits", "source"}`:
      - `value`  — как это написано В ТЕКСТЕ СОТРУДНИКА (не как на скрине);
      - `digits` — нормализованный прогон цифр, по которому шло сравнение;
      - `source` — файл скриншота, который это число подтверждает.

    Значение берётся ИЗ ТЕКСТА, а не из разбора картинки: на скрине «12 992 031 ₽» может
    быть написано «12 992 031 р», и подставить в слайд надо авторское написание.
    """
    text_values = _values_in_text(_data_text(slide))

    found = []
    seen = set()
    for block in slide.get("blocks", []):
        if block.get("type") not in ("shot", "image", "callout"):
            continue
        source = block.get("source")
        for raw in numbers_on_shot(analyses.get(source)):
            for digits, _raw, shot_unit, _prefix in _scan(raw):
                if digits not in text_values or digits in seen:
                    continue
                phrase, text_unit = text_values[digits]
                # Короткое целое подтверждается, только если единица совпала: «4 дня»
                # в тексте и «4 дн» на экране — это одно, а «Шаг 4» и «4 дн» — разное.
                # Короткое целое подтверждается, если единица совпала («4 дня» ↔ «4 дн»)
                # ИЛИ если у автора при числе стоит своё слово-счётчик: экран часто
                # показывает счётчики голой цифрой, единица живёт в заголовке ячейки.
                number = float(digits)
                if number < 1000 and number == int(number)                         and not (_same_unit(text_unit, shot_unit) or text_unit):
                    continue
                seen.add(digits)
                found.append({"value": phrase, "digits": digits, "source": source})
    return found


def deck_candidates(spec, analyses):
    """То же по всей колоде: {номер слайда: [числа-кандидаты]}."""
    out = {}
    for index, slide in enumerate(spec.get("slides", []), 1):
        found = candidates_for_slide(slide, analyses)
        if found:
            out[index] = found
    return out


def as_prompt_hint(found):
    """Подсказка композитору — перечнем, без указаний что делать.

    Формулировка намеренно сухая: решение «поднять число в KPI или оставить в тексте» —
    смысловое, оно за моделью. Наше дело — сказать, какие числа ПОДТВЕРЖДЕНЫ уликой.
    """
    if not found:
        return ""
    values = ", ".join(item["value"] for item in found)
    return f"Числа этого слайда, подтверждённые приложенным скриншотом: {values}."


def confirmed_in_text(text, analyses):
    """Числа, подтверждённые скриншотами, по ВСЕМУ тексту сотрудника.

    На этапе компоновки слайдов ещё нет — есть текст целиком и разбор картинок. Правило
    то же: в перечень попадает только число, которое есть и в тексте, и на каком-то экране.
    Возвращает [{"value", "source"}] в порядке появления в тексте.
    """
    text_values = _values_in_text(text)
    found, seen = [], set()
    for source, analysis in (analyses or {}).items():
        for raw in numbers_on_shot(analysis):
            for digits, _raw, shot_unit, _prefix in _scan(raw):
                if digits not in text_values or digits in seen:
                    continue
                phrase, text_unit = text_values[digits]
                number = float(digits)
                if number < 1000 and number == int(number)                         and not (_same_unit(text_unit, shot_unit) or text_unit):
                    continue
                seen.add(digits)
                found.append({"value": phrase, "source": source})
    return found
