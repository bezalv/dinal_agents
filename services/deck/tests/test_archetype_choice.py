"""CC-12 Ф4: автовыбор архетипа по форме контента.

Тесты закрывают дефекты, которые вскрыл офлайн-прогон на замороженных спеках, а не
придуманные случаи: сетка из чужой зоны, легаси-region в обход слота, монотонность,
выбор зоны, в которую контент не влезает.
"""
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine.layout import resolve_layout, resolve_zones  # noqa: E402
from pipeline import archetype as arch  # noqa: E402


def _slide(*blocks, bg="light", anchor="top", **extra):
    return {"bg": bg, "anchor": anchor, "blocks": list(blocks), **extra}


HEAD = {"type": "heading", "role": "h2", "text": "Заголовок слайда"}
BODY = {"type": "text", "role": "body", "content": "Короткий пояснительный абзац."}
FIELDS = {"type": "fields", "items": [{"label": "Цель", "text": "Понять, где теряются деньги"},
                                      {"label": "Проверка", "text": "Выгрузка из воронки"}]}
SHOT = {"type": "shot", "source": "x.png", "caption": "панель"}


# --------------------------------------------------------- выбор идёт от ФОРМЫ

def test_navigation_number_becomes_a_backdrop_not_a_line_of_text():
    """«01» — это про «где мы в рассказе», а не величина. Его место — подложка раздела."""
    shape = arch.Shape(_slide({"type": "number", "role": "hero", "text": "03"}, HEAD, BODY), 5, 12)
    assert shape.nav_number == "03" and shape.big_value is None
    candidates, why = arch.candidates_for(shape)
    assert candidates[0] == "backdrop-number"
    assert "03" in why and "разделител" in why

    applied = arch.apply_archetype(_slide({"type": "number", "role": "hero", "text": "03"},
                                          HEAD, BODY), "backdrop-number", shape)
    assert applied["params"]["glyph"] == "03", "номер обязан уехать в подложку"


def test_amount_is_not_mistaken_for_a_section_number():
    shape = arch.Shape(_slide({"type": "number", "role": "display", "text": "1 132 269 ₽"},
                              BODY, SHOT), 6, 12)
    assert shape.nav_number is None
    assert shape.big_value.startswith("1")
    candidates, why = arch.candidates_for(shape)
    assert candidates[0] == "panel", "величина + пруф = доказательство"
    assert "₽" in why, "причина обязана называть саму величину, а не абстракцию"


def test_cta_slide_gets_full_height_not_the_hero_zone():
    """Ф3 показала: плашка в узкой зоне героя упирается в логотип."""
    shape = arch.Shape(_slide(HEAD, {"type": "cta", "text": "Разобрать вашу воронку"}), 9, 9)
    assert arch.candidates_for(shape)[0] == ["flow"]


# ------------------------------------------------- сетка и легаси при смене зоны

def test_grid_from_another_zone_is_dropped():
    """`span: 6` композитор ставил для рабочей области (558px). В зоне split это 233px —
    половина и без того узкой колонки; слайд разъезжался по высоте и вылетал за поля."""
    wide = {**HEAD, "span": 6}
    shape = arch.Shape(_slide(wide, SHOT), 3, 9)
    applied = arch.apply_archetype(_slide(wide, SHOT), "split", shape)
    head = next(b for b in applied["blocks"] if b["type"] == "heading")
    assert "span" not in head and "col" not in head

    # А в потоке контекст не менялся — сетку трогать не за что.
    kept = arch.apply_archetype(_slide(wide, SHOT), "flow", shape)
    assert next(b for b in kept["blocks"] if b["type"] == "heading")["span"] == 6


def test_legacy_right_region_does_not_bypass_the_media_slot():
    """`region: right` (CC-06) выносит рамку МИМО потока по своим координатам. Вместе со
    слотом это давало скрин, нарисованный в обход зоны, — два механизма на одну задачу."""
    legacy = {**SHOT, "region": "right"}
    shape = arch.Shape(_slide(HEAD, BODY, legacy), 4, 9)
    applied = arch.apply_archetype(_slide(HEAD, BODY, legacy), "split", shape)
    shot = next(b for b in applied["blocks"] if b["type"] == "shot")
    assert shot["slot"] == "aside" and "region" not in shot

    item = next(it for it in resolve_layout(applied) if it.block["type"] == "shot")
    assert item.kind == "flow", "рамка обязана лечь в зону, а не мимо потока"
    aside = resolve_zones(applied)["aside"]
    assert item.x == pytest.approx(aside.x)
    assert item.h <= aside.h, "рамка живёт внутри зоны (высоту диктует пропорция скрина)"


def test_fields_fill_the_media_zone_when_there_is_no_media():
    """Без этого `split` был живым вариантом только для слайдов со скриншотом, и главная
    форма методички (десятки слайдов подряд) не имела ни одной альтернативы потоку."""
    shape = arch.Shape(_slide(HEAD, BODY, FIELDS), 7, 19)
    applied = arch.apply_archetype(_slide(HEAD, BODY, FIELDS), "split", shape)
    assert next(b for b in applied["blocks"] if b["type"] == "fields")["slot"] == "aside"
    assert next(b for b in applied["blocks"] if b["type"] == "heading").get("slot") is None


# ------------------------------------------------------------- анти-монотонность

def test_monotony_is_broken_by_a_SUITABLE_archetype_not_a_random_one():
    history = ["flow"] * arch.MAX_RUN
    candidates, _ = arch.candidates_for(arch.Shape(_slide(HEAD, BODY, FIELDS), 8, 19))
    picked, note = arch._pick(candidates, history)
    assert picked != "flow" and picked in candidates, "замена берётся из УМЕСТНЫХ"
    assert "подряд" in note, "причина смены обязана попасть в отчёт"


def test_monotony_never_forces_a_meaningless_layout():
    """Когда замены по смыслу нет, честный повтор лучше композиции не по смыслу."""
    picked, note = arch._pick(["flow"], ["flow"] * 5)
    assert picked == "flow"
    assert "замены по смыслу нет" in note


def test_run_length_counts_archetypes_not_backgrounds():
    """Ловушка: если считать серию по паре «архетип+фон», чередование фонов вечно
    обрывает серию и анти-монотонность не срабатывает ни разу."""
    assert arch._run_length(["split", "split", "split"], "split") == 3
    assert arch._run_length(["split", "flow", "split"], "split") == 1


def test_diversity_report_shows_both_runs():
    choices = [arch.Choice(i, "split", None, "x", "код") for i in range(1, 5)]
    slides = [{"bg": "light"}, {"bg": "dark"}, {"bg": "light"}, {"bg": "dark"}]
    rep = arch.diversity_report(choices, slides)
    assert rep["longest_run"] == 4, "по архетипу — четыре подряд"
    assert rep["longest_visual_run"] == 1, "но глазом фоны чередуются"


# --------------------------------------------------- выбор не может сломать слайд

def test_choice_never_leaves_a_slide_worse_than_the_plain_flow():
    """Тяжёлый слайд, который не лежит нигде, обязан остаться в сегодняшнем потоке —
    архетип не имеет права ухудшить результат."""
    heavy = _slide(HEAD, {"type": "text", "role": "body",
                          "content": ["длинный абзац " * 14] * 5}, FIELDS)
    spec, choices = arch.assign_archetypes({"slides": [heavy]})
    assert choices[0].archetype == "flow"
    assert spec["slides"][0]["layout"] == "flow"


def test_choice_rejects_a_zone_the_content_does_not_fit():
    """Главная защита от «метрики зелёные, глазами ерунда»: архетип, в зонах которого
    контент не помещается, не предлагается вовсе."""
    bulky = _slide(HEAD, {"type": "fields", "items": [
        {"label": f"Поле {i}", "text": "довольно длинный служебный текст поля " * 2}
        for i in range(6)]})
    shape = arch.Shape(bulky, 4, 9)
    assert not arch._fits(bulky, "split", shape, 4, 9, "."), \
        "в узкую медиа-зону шесть полей не влезают — значит split тут не вариант"


def test_explicit_layout_in_spec_wins_over_the_module():
    spec, choices = arch.assign_archetypes({"slides": [_slide(HEAD, BODY, layout="kpi-band")]})
    assert choices[0].archetype == "kpi-band"
    assert choices[0].source == "спека"


def test_every_choice_carries_a_human_reason():
    """Разнообразие можно набрать механическим чередованием и получить зелёный счётчик
    при бессмысленной колоде. Причина словами — то, чем это различается."""
    spec = {"slides": [_slide(HEAD, BODY), _slide(HEAD, BODY, FIELDS),
                       _slide({"type": "number", "role": "hero", "text": "02"}, HEAD, BODY)]}
    _, choices = arch.assign_archetypes(spec)
    for ch in choices:
        assert ch.reason and len(ch.reason) > 20, ch.reason
        assert ch.as_row()["why"], "строка отчёта обязана быть заполнена"


# ------------------------------------------------------------- ремонт по лестнице

def test_repair_tries_a_simpler_archetype_before_cutting_the_text():
    """Если сложная композиция не сошлась, честнее отдать тот же контент простой
    раскладке, чем ужимать кегль или делить мысль надвое."""
    from pipeline.repair import _simpler_archetypes
    slide = _slide(HEAD, BODY, layout="panel", params={"fill": "chalk"})
    slide["blocks"][0]["slot"] = "main"
    chain = list(_simpler_archetypes(slide))
    assert [v["layout"] for v in chain] == ["split", "flow"], "лестница ведёт вниз до потока"
    assert "params" not in chain[-1], "параметры чужой зоны не переезжают в поток"
    assert list(_simpler_archetypes(_slide(HEAD, layout="flow"))) == [], "дну падать некуда"


def test_repair_does_not_squeeze_air_it_did_not_have_to(tmp_path):
    """CC-13 Ф0: понижение роли и урезание воздуха — ДВЕ ручки, а не одна ступень.

    Раньше они были связаны: слайду, которому хватало понижения заголовка, доставался
    заодно gap 12, и он выходил заметно плотнее, чем та же починка у модели. Сверка
    гейта Ф0 поймала это на всех восьми починенных слайдах.
    """
    from pipeline.repair import repair_slide

    slide = _slide(
        {"type": "heading", "role": "hero", "text": "Крупный заголовок слайда", "gap": 40},
        {"type": "text", "role": "body",
         "content": "Пояснительный абзац, который вместе с гигантским заголовком "
                    "выталкивает слайд за нижнее поле.", "gap": 40},
        {"type": "text", "role": "body", "content": "И ещё один короткий абзац."},
    )
    fixed = repair_slide(slide, 2, 5, ".")[0]
    gaps = [b.get("gap") for b in fixed["blocks"] if "gap" in b]
    assert fixed["blocks"][0]["role"] != "hero", "роль заголовка обязана понизиться"
    assert min(gaps) >= 20, \
        f"воздух не должен резаться до предела, когда хватило понижения роли: {gaps}"


def test_pipeline_applies_archetypes_after_number_typography():
    """Порядок важен: выбор смотрит на финальный текст и его РЕАЛЬНУЮ ширину (у сумм
    она меняется после типографики чисел)."""
    import inspect
    from pipeline import build
    src = inspect.getsource(build.prepare_spec)
    assert src.index("format_numbers_in_spec") < src.index("apply_form")
    assert src.index("apply_form") < src.index("assign_archetypes")
    assert inspect.getsource(build.compose_spec).index("prepare_spec") \
        < inspect.getsource(build.compose_spec).index("validate_spec")


def test_render_path_prepares_the_spec_too():
    """Подтверждённая раскладка идёт в рендер ТЕМ ЖЕ путём подготовки.

    После CC-13 Ф2 модель не присылает `role` — его назначает движок. Путь `/render`
    подготовку пропускал, и живая колода из 18 слайдов падала с `KeyError: 'role'` уже
    после оплаченного планирования. Проверяем сам факт вызова: без него спека неполна.
    """
    import inspect
    from pathlib import Path
    src = Path(inspect.getfile(__import__('pipeline.build', fromlist=['build']))).parent.parent
    app_src = (src / "app.py").read_text(encoding="utf-8")
    render_part = app_src[app_src.index("async def render_confirmed"):]
    assert "prepare_spec(" in render_part, "рендер обязан готовить спеку перед сборкой"
