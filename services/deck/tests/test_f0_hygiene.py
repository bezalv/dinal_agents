"""CC-12 Фаза 0: гигиена движка — существующие дефекты, найденные при проектировании.

Эти тесты не про свободные композиции: они фиксируют баги, которые живут в движке
СЕЙЧАС и которые absolute-зоны сделали бы массовыми. Каждый тест назван от дефекта.
"""
import sys
from collections import Counter
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

from engine import brand  # noqa: E402
from engine.brand import split_words, wrap_lines  # noqa: E402
from pipeline.repair import _split_in_two  # noqa: E402
from pipeline.verbatim import collect_author_text, verbatim_diff  # noqa: E402

NNBSP = " "
NBSP = " "
MONEY = f"1{NNBSP}132{NNBSP}269{NNBSP}₽"


# ------------------------------------------------- Ф0.4: перенос по неразрывным пробелам

def test_narrow_nbsp_is_not_a_break_opportunity():
    # numfmt клеит разряды и валюту U+202F; str.split() рвал это на 4 «слова»
    assert split_words(f"возврат {MONEY} за год") == ["возврат", MONEY, "за", "год"]


def test_nbsp_is_not_a_break_opportunity():
    assert split_words(f"до{NBSP}100 сделок") == [f"до{NBSP}100", "сделок"]


def test_money_never_wraps_inside_itself():
    # узкая колонка: число обязано остаться ОДНОЙ строкой, а не разъехаться на 4
    assert len(wrap_lines(MONEY, "kpi", 300)) == 1


def test_ordinary_spaces_still_wrap():
    assert len(wrap_lines("Дело не в том, что менеджеры мало продают", "h2", 300)) > 1


# ---------------------------- Ф0.5: разбивка слайда — дубль заголовка и потеря slide-полей

def _slide_with_trailing_heading():
    return {
        "bg": "light", "anchor": "top", "mark": True,
        "blocks": [
            {"type": "eyebrow", "text": "КИКЕР РАЗДЕЛА"},
            {"type": "list", "role": "body", "items": ["раз", "два", "три", "четыре"]},
            {"type": "heading", "role": "h2", "text": "Заголовок в хвосте"},
        ],
    }


def test_split_does_not_duplicate_a_trailing_heading():
    # Заголовок ПОСЛЕ контейнера попадал и в якорь, и в хвост — слова автора дублировались,
    # и страж дословности этого не видел (missing/fabricated — вычитание Counter'ов).
    slide = _slide_with_trailing_heading()
    a, b = _split_in_two(slide)
    words = Counter(collect_author_text({"slides": [a, b]}).split())
    assert words["Заголовок"] == 1, "заголовок продублирован при разбивке"


def test_split_preserves_slide_level_fields():
    # Вторая половина собиралась литералом {bg, anchor} — `mark` терялся уже сегодня,
    # а с приходом layout/params половина уехала бы в другую раскладку.
    slide = _slide_with_trailing_heading()
    _a, b = _split_in_two(slide)
    assert b.get("mark") is True
    assert b["bg"] == slide["bg"] and b["anchor"] == slide["anchor"]


def test_split_keeps_verbatim_intact():
    slide = _slide_with_trailing_heading()
    before = collect_author_text({"slides": [slide]})
    a, b = _split_in_two(slide)
    missing, fabricated = verbatim_diff(before, {"slides": [a, b]})
    assert not missing and not fabricated


# --------------------------- Ф0.2: ось X в bounds + containment по объявленной геометрии

def test_bounds_catch_overflow_past_right_margin():
    # col:8 + span:12 -> правый край 1978px при холсте 1280. Ось X не проверялась ВООБЩЕ.
    from engine.measure import validate_slide
    from engine.brand import CompositionError
    slide = {"bg": "light", "anchor": "top", "blocks": [
        {"type": "heading", "role": "h2", "text": "Короткий", "col": 8, "span": 12}]}
    with pytest.raises(CompositionError, match="за правое поле"):
        validate_slide(slide, 1, 3, ".")


def test_short_string_does_not_mask_a_box_overflow():
    # Инк идёт по РЕАЛЬНОЙ ширине строки: короткое слово в вылезающем боксе раньше
    # проходило незамеченным. Containment считается по ОБЪЯВЛЕННОЙ ширине.
    from engine.measure import validate_slide
    from engine.brand import CompositionError
    with pytest.raises(CompositionError, match="за правое поле"):
        validate_slide({"bg": "light", "anchor": "top", "blocks": [
            {"type": "text", "role": "small", "content": "и", "col": 10, "span": 12}]}, 1, 3, ".")


def test_ink_defaults_keep_todays_behaviour():
    c = brand.Canvas(None, "тест")
    c.ink(10, 20, 30, 40)
    box = c.boxes[0]
    assert (box.layer, box.weight, box.group) == ("content", 1.0, None)
    assert box.declared == (10, 20, 30, 40), "объявленная геометрия по умолчанию = инк"


# ------------------------------------------- Ф0.3: воздух — объединение, а не сумма

def test_union_area_equals_sum_on_disjoint_boxes():
    # Гейт CC-12: на дизъюнктных боксах новая формула ТОЖДЕСТВЕННА старой sum(w*h),
    # поэтому MIN_AIR не требует перекалибровки.
    boxes = [brand.Box(0, 0, 100, 50, False, None, "content", 1.0, None, (0, 0, 100, 50)),
             brand.Box(200, 200, 40, 40, False, None, "content", 1.0, None, (200, 200, 40, 40))]
    assert brand.weighted_union_area(boxes) == 100 * 50 + 40 * 40


def test_union_area_counts_overlap_once():
    # Два одинаковых бокса — это одна закрашенная площадь, а не две.
    b = brand.Box(0, 0, 100, 100, False, None, "content", 1.0, None, (0, 0, 100, 100))
    assert brand.weighted_union_area([b, b]) == 100 * 100


def test_union_area_takes_max_weight_in_a_cell():
    # Текст (вес 1.0) поверх бледной подложки (вес 0.1) не удваивает плотность.
    backdrop = brand.Box(0, 0, 100, 100, False, None, "backdrop", 0.1, None, (0, 0, 100, 100))
    text = brand.Box(0, 0, 50, 100, False, None, "content", 1.0, None, (0, 0, 50, 100))
    assert brand.weighted_union_area([backdrop, text]) == pytest.approx(50 * 100 + 50 * 100 * 0.1)


# ------------------------------------- Ф0.7: schema salvage — ошибка в блоке не убивает job

def test_schema_salvage_saves_the_deck_instead_of_killing_the_job(monkeypatch):
    import json as _json
    from pipeline import compose as compose_mod

    bad = {"slides": [{"bg": "light", "anchor": "top", "blocks": [
        {"type": "heading", "role": "h2", "text": "Заголовок", "col": 99},  # col вне 0..11
        {"type": "text", "role": "body", "content": "Тело слайда."},
    ]}]}
    payload = _json.dumps(bad, ensure_ascii=False)

    class _Resp:
        def __init__(self):
            self.choices = [type("C", (), {"message": type("M", (), {"content": payload})()})()]

        def model_dump(self):
            return {"usage": {}}

    class _Client:
        class chat:
            class completions:
                @staticmethod
                def create(model, messages, temperature):
                    return _Resp()

    monkeypatch.setattr(compose_mod, "_client", lambda: _Client())
    spec = compose_mod.compose("Заголовок Тело слайда.", mode="live")
    assert spec["slides"][0]["blocks"][0].get("col") is None, "невалидное поле снято"
    assert spec["slides"][0]["blocks"][0]["text"] == "Заголовок", "слова автора целы"


def test_schema_salvage_gives_up_on_unfixable_spec(monkeypatch):
    import json as _json
    from pipeline import compose as compose_mod

    # bg невалиден и НЕ входит в снимаемые поля — спасать нечем, падаем честно
    payload = _json.dumps({"slides": [{"bg": "purple", "anchor": "top", "blocks": [
        {"type": "text", "role": "body", "content": "текст"}]}]}, ensure_ascii=False)

    class _Resp:
        def __init__(self):
            self.choices = [type("C", (), {"message": type("M", (), {"content": payload})()})()]

        def model_dump(self):
            return {"usage": {}}

    class _Client:
        class chat:
            class completions:
                @staticmethod
                def create(model, messages, temperature):
                    return _Resp()

    monkeypatch.setattr(compose_mod, "_client", lambda: _Client())
    with pytest.raises(RuntimeError, match="невалидный JSON дважды"):
        compose_mod.compose("текст", mode="live")


# --------------- Ф0.8: страж — новый тип блока обязан быть заведён во ВСЕХ обходчиках

def test_every_block_type_is_known_to_every_consumer():
    """Тихая дыра: добавили блок в контракт — забыли в verbatim/numfmt/placement.
    Слова автора молча выпадут из сверки дословности или из типографики чисел."""
    import inspect
    import json as _json
    from pipeline import numfmt, placement, verbatim

    schema = _json.loads((_ROOT / "schema" / "spec.schema.json").read_text(encoding="utf-8"))
    types = set()
    for name, node in schema["$defs"].items():
        if name.endswith("Block"):
            const = node.get("properties", {}).get("type", {}).get("const")
            assert const, f"{name}: у блока нет type.const"
            types.add(const)

    # Блоки БЕЗ слов автора: движковая навигация и графика. Список явный — чтобы
    # добавление нового блока требовало осознанного решения, а не молчания.
    # `hairline` (CC-12) — чистая графика: отбивка, в которой нет ни одного слова.
    NO_AUTHOR_WORDS = {"eyebrow", "rule", "image", "shot", "hairline"}

    missing_verbatim = types - NO_AUTHOR_WORDS - set(verbatim._CONTENT_EXTRACTORS)
    assert not missing_verbatim, f"нет экстрактора дословности: {missing_verbatim}"

    numfmt_src = inspect.getsource(numfmt._fmt_block)
    missing_numfmt = {t for t in types - NO_AUTHOR_WORDS if f'"{t}"' not in numfmt_src}
    assert not missing_numfmt, f"numfmt не форматирует числа в блоках: {missing_numfmt}"

    placement_src = inspect.getsource(placement._slide_text)
    missing_placement = {t for t in types - {"rule", "image", "shot", "hairline"}
                         if f'"{t}"' not in placement_src}
    assert not missing_placement, f"placement не собирает текст блоков: {missing_placement}"


def test_split_anchor_repeats_only_leading_headings():
    slide = {
        "bg": "dark", "anchor": "center",
        "blocks": [
            {"type": "heading", "role": "h2", "text": "Ведущий заголовок"},
            {"type": "list", "role": "body", "items": ["a", "b", "c", "d"]},
        ],
    }
    _a, b = _split_in_two(slide)
    assert [x["type"] for x in b["blocks"]] == ["heading", "list"], "якорь-заголовок повторён"


def test_every_block_type_survives_the_cpu_measure():
    """Каждый тип блока обязан проходить CPU-замер, а не только вёрстку в браузере.

    Живой прогон CC-32: композитор впервые взял `table`, и сборка упала с
    `ValueError: неизвестный тип блока` — блок был подключён к шаблону, схеме и трём
    интеграциям, но не к замерному ядру, на котором стоят форма и ремонт. Тесты блока
    этого не поймали: они шли по HTML-пути, где ветка `table` есть.

    Здесь проверяется именно ЗАМЕР — тот путь, которым идут `assign_roles`,
    `assign_archetypes` и `repair_slide`.
    """
    import json as _json
    from engine.brand import CompositionError
    from engine.measure import slide_sizes

    schema = _json.loads((_ROOT / "schema" / "spec.schema.json").read_text(encoding="utf-8"))
    types = set(schema["$defs"]["block"]["properties"]["type"]["enum"])

    # Минимальный образец каждого типа: важно, что ветка замера существует, а не как
    # именно блок выглядит.
    sample = {
        "eyebrow": {"type": "eyebrow", "text": "РАЗДЕЛ"},
        "heading": {"type": "heading", "role": "h2", "text": "Заголовок"},
        "text": {"type": "text", "role": "body", "content": "Абзац."},
        "number": {"type": "number", "role": "display", "text": "42"},
        "rule": {"type": "rule"},
        "list": {"type": "list", "role": "body", "items": ["раз", "два"]},
        "steps": {"type": "steps", "items": [{"num": "1", "text": "Шаг"}]},
        "card": {"type": "card", "paras": ["Текст карточки"]},
        "fields": {"type": "fields", "items": [{"label": "Метка", "text": "Значение"}]},
        "image": {"type": "image", "source": "нет.png", "height": 200},
        "shot": {"type": "shot", "source": "нет.png"},
        "kpi_row": {"type": "kpi_row", "items": [{"value": "10", "label": "раз"},
                                                 {"value": "20", "label": "два"}]},
        "hairline": {"type": "hairline"},
        "cta": {"type": "cta", "text": "Оставить заявку"},
        "callout": {"type": "callout", "source": "нет.png", "value": "42", "caption": "подпись"},
        "bars": {"type": "bars", "items": [{"label": "Раз", "value": "100"},
                                           {"label": "Два", "value": "50"}]},
        "table": {"type": "table", "rows": [{"cells": ["Позиция", "100"]},
                                            {"cells": ["Другая", "50"]}]},
        "progress": {"type": "progress", "label": "Расход", "value": "70", "cap": "100"},
    }
    assert types <= set(sample), f"нет образца для замера: {types - set(sample)}"

    for kind in sorted(types):
        slide = {"bg": "light", "layout": "flow", "blocks": [
            {"type": "heading", "role": "h3", "text": "Заголовок"}, sample[kind]]}
        try:
            slide_sizes(slide, 1, 3, ".")
        except CompositionError:
            pass          # не влез — это законный ответ замера, ветка существует
        except ValueError as exc:
            raise AssertionError(f"замер не знает блок {kind!r}: {exc}") from exc
