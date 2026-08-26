"""CC-12 Ф2: реестр архетипов, контракт слотов и новые проверки.

Тесты формулируются как «проверка ЛОВИТ дефект», а не «валидное проходит»: второе
слабее и проходит даже у отключённой проверки.
"""
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine import layout, measure as render_mod  # noqa: E402
from engine.brand import CHROME_RECTS, MARGIN, SLIDE_H, SLIDE_W  # noqa: E402

SCHEMA = json.loads((_ROOT / "schema" / "spec.schema.json").read_text(encoding="utf-8"))


def _slide(*blocks, bg="light", anchor="top", **extra):
    return {"bg": bg, "anchor": anchor, "blocks": list(blocks), **extra}


TEXT = {"type": "text", "role": "body", "content": "Текст блока."}


# ------------------------------------------------------- голден-геометрия слотов

# Ф3 — КАЛИБРОВКА ПРОТИВ РУЧНОГО РЯДА B. Четыре зоны сдвинуты осознанно, каждая потому,
# что в прежних габаритах эталонный слайд НЕ ВОСПРОИЗВОДИЛСЯ (см. комментарии в реестре):
#   hero.main            900x432 -> 1000x474  титульный display ломался в три строки;
#   kpi-band.foot        y595 h53 -> y544 h104  подвалу негде было держать волосяную линию
#                        и вторую строку вывода: реальный вывод упирался в нижнее поле;
#   backdrop-number.main y250 h330 -> y200 h380  стек раздела 363px не влезал в 330;
#   panel.plate          548 -> 552 и следует за ratio  плита была константой и при
#                        `ratio:45` контент вылезал за собственную подложку.
GOLDEN = {
    "flow": {"main": (72, 72, 1136, 576)},
    "hero": {"main": (72, 144, 1000, 474)},
    "split": {"main": (72, 72, 487, 576), "aside": (655, 120, 553, 480)},
    "panel": {"plate": (0, 0, 552, 720), "main": (72, 72, 404, 576),
              "aside": (600, 120, 608, 480)},
    "kpi-band": {"head": (72, 113, 1136, 155), "kpi": (72, 313, 1136, 180),
                 "foot": (72, 544, 1136, 104)},
    # Раздел БЕЗ перечня тем: правой колонки нет, основная во всю ширину (как до CC-36).
    "backdrop-number": {"glyph": (726, -27, 634, 546), "main": (72, 200, 736, 380)},
    "full-number": {"main": (72, 200, 1136, 320)},
}


# Раздел С перечнем тем главы (CC-36): основная колонка уступает место правой.
GOLDEN_WITH_AGENDA = {
    "backdrop-number": {"glyph": (726, -27, 634, 546), "main": (72, 200, 640, 380),
                        "agenda": (760, 200, 448, 380)},
    "full-number": {"main": (72, 200, 700, 320), "agenda": (820, 200, 388, 320)},
}


@pytest.mark.parametrize("archetype", sorted(GOLDEN_WITH_AGENDA))
def test_golden_zone_geometry_with_agenda(archetype):
    """Перечень тем на разделе забирает правую колонку, и это зафиксировано числами.

    Зона появляется ТОЛЬКО когда перечень есть: раздел без него не должен сужаться —
    крупная цифра в узкой колонке переносится и вылезает за слот (поймано демо-спекой).
    """
    slide = _slide(TEXT, {"type": "list", "role": "body", "slot": "agenda",
                          "items": ["Первая тема", "Вторая тема"]}, layout=archetype)
    zones = layout.resolve_zones(slide)
    assert set(zones) == set(GOLDEN_WITH_AGENDA[archetype])
    for slot, expected in GOLDEN_WITH_AGENDA[archetype].items():
        z = zones[slot]
        assert (z.x, z.y, z.w, z.h) == pytest.approx(expected), f"{archetype}.{slot}"


@pytest.mark.parametrize("archetype", sorted(GOLDEN))
def test_golden_zone_geometry(archetype):
    """Геометрия каждого слота зафиксирована числами из ручного ряда B. Сдвиг
    реестра — осознанная правка голдена, а не случайность."""
    zones = layout.resolve_zones(_slide(TEXT, layout=archetype))
    assert set(zones) == set(GOLDEN[archetype]), f"состав слотов {archetype} изменился"
    for slot, expected in GOLDEN[archetype].items():
        z = zones[slot]
        assert (z.x, z.y, z.w, z.h) == pytest.approx(expected), f"{archetype}.{slot}"


def test_backdrop_number_anchors_content_to_the_bottom():
    zones = layout.resolve_zones(_slide(TEXT, layout="backdrop-number"))
    assert zones["main"].anchor == "bottom"
    assert zones["glyph"].layer == "backdrop"


def test_ratio_and_side_are_the_only_geometry_knobs():
    wide = layout.resolve_zones(_slide(TEXT, layout="split", params={"ratio": 50}))
    narrow = layout.resolve_zones(_slide(TEXT, layout="split", params={"ratio": 40}))
    assert wide["main"].w > narrow["main"].w
    mirrored = layout.resolve_zones(_slide(TEXT, layout="split", params={"side": "left"}))
    normal = layout.resolve_zones(_slide(TEXT, layout="split"))
    assert mirrored["main"].x > normal["main"].x, "side:left зеркалит стороны"


# ============================================================================
# ГРАНЬ НАМЕРЕННОГО ОВЕРЛАПА — оба утверждения РЯДОМ, в одном тесте.
# «Слишком строго» и «слишком мягко» здесь одинаково убивают результат, поэтому
# видно должно быть сразу, где именно проходит граница.
# ============================================================================

def test_intentional_overlap_passes_and_stray_overlap_is_caught():
    """ГРАНЬ. Оба случая специально рядом: через месяц должно быть видно, где именно
    проходит черта между «задумано» и «дефект». Слишком строгая проверка убивает
    архетип-подложку, слишком мягкая пропускает наезд — цена ошибки одинакова."""

    # (1) НАМЕРЕННО: гигантский глиф-подложка ПОД текстом — сам смысл backdrop-number.
    #     Пара (glyph, agenda) объявлена в ALLOWED_OVERLAP, слои разные -> претензий нет.
    #     Перечень тем главы (CC-36) лежит в правой колонке прямо поверх подложки; левая
    #     колонка `main` с подложкой больше не пересекается — её сузили под эту колонку.
    intended = _slide(
        {"type": "heading", "role": "h2", "text": "Тонус"},
        {"type": "text", "role": "body", "content": "Учить менеджеров."},
        {"type": "list", "role": "body", "slot": "agenda", "items": ["Разбор реплик", "Оценка навыка"]},
        layout="backdrop-number", params={"glyph": "03"},
    )
    z = layout.resolve_zones(intended)
    assert layout._rects_overlap(
        (z["glyph"].x, z["glyph"].y, z["glyph"].w, z["glyph"].h),
        (z["agenda"].x, z["agenda"].y, z["agenda"].w, z["agenda"].h),
    ), "фикстура бессмысленна: подложка и перечень обязаны пересекаться"
    assert layout.layout_issues(intended) == [], \
        "намеренная подложка НЕ должна считаться дефектом"

    # (2) СЛУЧАЙНО: контент заехал на служебный слой — тот самый «лого на кнопке» из
    #     HTML-спайка, который браузер не поймал. Разрешения на это не существует:
    #     chrome не в словаре модели, объявить «намеренность» нечем.
    stray = _slide(
        {"type": "text", "role": "body", "content": ["строка " * 12] * 16, "span": 12},
        layout="flow",
    )
    stray_issues = layout.layout_issues(stray)
    assert any("служебный слой" in i for i in stray_issues), stray_issues

    # И главное различие: разрешение живёт в ТАБЛИЦЕ КОДА, а не в спеке.
    assert layout.overlap_allowed("backdrop-number", "glyph", "main")
    assert not layout.overlap_allowed("split", "main", "aside")
    assert not any(pair for pairs in layout.ALLOWED_OVERLAP.values() for pair in pairs
                   if "chrome" in pair), "chrome не может быть разрешён к перекрытию"


def test_content_over_chrome_is_reported():
    # Блок, доходящий до низа слайда, заезжает на логотип/номер — претензия обязана быть.
    tall = _slide(
        {"type": "text", "role": "body",
         "content": ["строка " * 12] * 16, "span": 12},
        layout="flow",
    )
    items = [it for it in layout.resolve_layout(tall) if it.kind == "flow"]
    assert items[0].y + items[0].h > CHROME_RECTS["logo"][1], \
        "фикстура бессмысленна: блок обязан доходить до зоны логотипа"
    issues = layout.layout_issues(tall)
    assert any("служебный слой" in i for i in issues), issues


def test_content_outside_its_slot_is_reported():
    # kpi-band.head — полоса высотой 155px; тяжёлый блок обязан из неё вывалиться.
    overflowing = _slide(
        {"type": "text", "role": "body", "content": ["абзац " * 14] * 4, "slot": "head"},
        layout="kpi-band",
    )
    issues = layout.layout_issues(overflowing)
    assert any("выходит за границы слота" in i for i in issues), issues


def test_registry_with_undeclared_overlap_is_reported():
    # Регрессия на правку реестра: новый архетип не может втихую создать
    # пересекающиеся контентные зоны.
    layout.ARCHETYPES["_broken"] = {
        "slots": [("main", (72, 72, 600, 400), "content"),
                  ("aside", (300, 100, 600, 400), "content")],
        "anchor": "top",
    }
    layout.ARCHETYPE_SLOTS["_broken"] = ["main", "aside"]
    try:
        issues = layout.layout_issues(_slide(TEXT, layout="_broken"))
        assert any("ALLOWED_OVERLAP" in i for i in issues), issues
    finally:
        del layout.ARCHETYPES["_broken"]
        del layout.ARCHETYPE_SLOTS["_broken"]


# ---------------------------------------------------- advisory-режим и деградация

def test_new_checks_are_advisory_not_fatal():
    """Пока архетипы не откалиброваны, геометрия предупреждает, а не роняет: иначе
    Ф2 утонет в ложных срабатываниях на голых слотах."""
    broken = _slide(
        {"type": "text", "role": "body", "content": ["абзац " * 14] * 4, "slot": "head"},
        layout="kpi-band",
    )
    render_mod.validate_slide(broken, 1, 3, ".")  # НЕ падает
    assert render_mod.deck_warnings({"slides": [broken]}), "но предупреждение обязано быть"


def test_every_archetype_degrades_to_flow():
    """Дно лестницы — сегодняшний движок: худший исход свободных композиций обязан
    равняться текущему качеству."""
    for name in layout.ARCHETYPES:
        seen, cur = set(), name
        while cur is not None:
            assert cur not in seen, f"цикл деградации у {name}"
            seen.add(cur)
            cur = layout.ARCHETYPE_FALLBACK[cur]
        assert "flow" in seen, f"{name} не деградирует в flow"


# ------------------------------------------------------- паритет трёх зеркал реестра

def test_registry_matches_json_schema():
    schema_archetypes = set(SCHEMA["$defs"]["archetype"]["enum"])
    assert schema_archetypes == set(layout.ARCHETYPES), "реестр и схема разошлись"
    schema_slots = set(SCHEMA["$defs"]["slot"]["enum"])
    engine_slots = {s for slots in layout.ARCHETYPE_SLOTS.values() for s in slots}
    assert engine_slots <= schema_slots, f"слоты движка вне схемы: {engine_slots - schema_slots}"


def test_slot_is_declared_once_for_all_blocks():
    # Ф0.6: общие поля сетки собраны в gridFields — добавление поля больше не значит
    # 12 одинаковых правок.
    assert "slot" in SCHEMA["$defs"]["gridFields"]["properties"]
    for name, node in SCHEMA["$defs"].items():
        if name.endswith("Block"):
            assert node.get("unevaluatedProperties") is False, name
            assert any("$ref" in a for a in node.get("allOf", [])), f"{name}: нет allOf gridFields"


def test_unknown_slot_and_archetype_are_rejected_by_schema():
    with pytest.raises(ValueError):
        render_mod.validate_spec({"slides": [_slide(TEXT, layout="диагональ")]})
    with pytest.raises(ValueError):
        render_mod.validate_spec({"slides": [_slide({**TEXT, "slot": "подвал"})]})


def test_legacy_spec_without_layout_still_flows():
    trakt = json.loads((_ROOT / "specs" / "trakt.json").read_text(encoding="utf-8"))
    render_mod.validate_spec(trakt)
    assert layout.archetype_of(trakt["slides"][0]) == "flow"
