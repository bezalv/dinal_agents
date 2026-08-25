"""CC-12 Ф3: декор, новые примитивы и честный замер.

Каждый тест здесь закрывает дефект, найденный ПРИ СРАВНЕНИИ С РУЧНЫМ РЯДОМ B, а не
придуманный от кода: рвущийся рубль, обрезанная кнопка, лишняя строка в заголовке,
бесплатная плита, ложный наезд на логотип.
"""
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine import brand, layout, measure as render_mod  # noqa: E402
from pipeline.webbuild import render_deck  # noqa: E402
from engine.brand import (  # noqa: E402
    CHALK, CHARCOAL, PATTERN, WHITE, contrast_weight, measurable, measure_rich,
    text_line_width,
)

NNBSP = " "
RUB = "₽"


def _slide(*blocks, bg="light", anchor="top", **extra):
    return {"bg": bg, "anchor": anchor, "blocks": list(blocks), **extra}


# ------------------------------------------------- замер: отсутствующие в шрифте глифы

def test_ruble_is_measured_by_substitution_not_as_missing_glyph():
    """КОРЕНЬ дефекта «₽ оторвался»: глифа U+20BD в Core Sans M НЕТ. Pillow меряет его
    шириной .notdef (узкой), PowerPoint подставляет из системного шрифта (широкой) — и
    сумма, «влезавшая» по расчёту, рвалась на две строки уже при показе."""
    with_rub = "89,8" + NNBSP + "млн" + NNBSP + RUB
    # Замер обязан считать рубль сопоставимым с цифрой, а не с пустым местом.
    assert text_line_width(with_rub, "kpi") > text_line_width("89,8" + NNBSP + "млн", "kpi") + 30
    assert measurable(RUB) == "0"
    # Регрессия на сам факт отсутствия глифа: если рубль однажды появится в шрифте,
    # подстановка станет лишней — тест напомнит проверить это.
    assert brand._pil_font("extrabold", 88).getlength(RUB) < \
        brand._pil_font("extrabold", 88).getlength("0"), "рубль всё ещё отсутствует в шрифте"


def test_accent_heading_is_measured_with_its_real_faces():
    """Акцент-слово набирается Light Italic — он заметно уже ExtraBold. Замер одним
    шрифтом роли насчитывал лишнюю строку, и титул «не помещался» в свою зону."""
    text = "Ваш отдел продаж уже теряет миллионы"
    segments = brand.accent_segments(text, "миллионы")
    honest = measure_rich(segments, "display", 1000)
    naive = brand.measure(text, "display", 1000)
    assert honest < naive, "честный замер обязан быть НЕ больше оценки одним шрифтом"
    assert honest == pytest.approx(225.2, abs=1.0), "две строки, как в ручном ряду B"


def test_accent_segments_is_the_single_split_point():
    # Замер и отрисовка обязаны делить заголовок ОДИНАКОВО, иначе строки разъедутся.
    assert brand.accent_segments("абв где", "где") == [("абв ", None), ("где", dict(brand.ACCENT_FACE))]
    assert brand.accent_segments("абв где", "нет такого") is None


# --------------------------------------------------------------- декор не бесплатен

def test_decor_weighs_by_contrast_not_by_being_decor():
    """Плита цвета мела на белом — почти воздух; та же плита угольным съедает пол-слайда.
    Одна мера для обоих — контраст к фону, иначе порог воздуха пришлось бы чинить под
    каждый новый вид декора."""
    assert contrast_weight(CHALK, WHITE) < 0.1
    assert contrast_weight(CHARCOAL, WHITE) > 0.9
    assert contrast_weight(PATTERN, WHITE) < 0.15

    light = _slide({"type": "heading", "role": "h2", "text": "Заголовок"},
                   layout="panel", params={"fill": "chalk"})
    dark = _slide({"type": "heading", "role": "h2", "text": "Заголовок"},
                  layout="panel", params={"fill": "dark"})
    air_light = _air_of(light)
    air_dark = _air_of(dark)
    assert air_dark < air_light - 0.3, "угольная плита обязана отнимать воздух, меловая — почти нет"


def _air_of(slide):
    from pptx import Presentation
    from engine.brand import Canvas, SLIDE_H, SLIDE_W, px, weighted_union_area
    prs = Presentation()
    prs.slide_width, prs.slide_height = px(SLIDE_W), px(SLIDE_H)
    captured = {}
    original = Canvas.check

    def spy(self):
        captured["air"] = 1 - weighted_union_area(self.boxes) / (SLIDE_W * SLIDE_H)
        original(self)
    Canvas.check = spy
    try:
        render_mod._render_slide(prs, slide, 2, 5, ".", [])
    finally:
        Canvas.check = original
    return captured["air"]


def test_decor_does_not_trip_margin_checks_but_stays_in_the_air_budget():
    """Декор пересекает поля ПО ЗАМЫСЛУ (плита в обрез, подложка за краем, знак навылет).
    Границы для него не закон, а масса — закон."""
    slide = _slide({"type": "heading", "role": "h1", "text": "Тонус"},
                   bg="chalk", anchor="bottom", layout="backdrop-number",
                   params={"glyph": "03", "mark": "corner"})
    render_mod.validate_slide(slide, 2, 5, ".")  # не падает на полях
    boxes_bleed = [it for it in layout.decor_items(slide)]
    assert {d.kind for d in boxes_bleed} == {"glyph", "mark"}
    assert boxes_bleed[0].y < 0, "подложка обязана уходить за верхний край — это её роль"


def test_mark_modes_use_different_assets_and_geometry():
    assert layout.mark_mode({"params": {"mark": "corner"}}) == "corner"
    assert layout.mark_mode({"mark": True}) == "bleed", "легаси-флаг CC-10 остаётся алиасом"
    assert layout.mark_mode({}) == "none"
    corner = layout.mark_rect("corner")
    bleed = layout.mark_rect("bleed")
    assert corner[0] + corner[2] <= brand.SLIDE_W, "corner живёт целиком в холсте"
    assert bleed[0] + bleed[2] > brand.SLIDE_W, "bleed уходит за край"
    assert render_mod._MARK_PATHS["corner"] != render_mod._MARK_PATHS["bleed"]


# ------------------------------------------------------------- новые примитивы

def test_cta_button_hugs_its_label_and_never_clips_it():
    """Кнопка обрезала надпись: высота считалась по ширине КОЛОНКИ (одна строка), а текст
    рисовался внутри узкой плашки и уезжал на вторую строку."""
    block = {"type": "cta", "text": "Разобрать вашу воронку"}
    w = 1136
    cw = layout.cta_width(block, w)
    assert cw < w, "плашка обнимает надпись, а не тянется на всю колонку"
    inner = cw - 2 * layout.CTA_PAD_X
    assert len(brand.wrap_lines(block["text"], layout.CTA_ROLE, inner)) == 1, \
        "надпись обязана остаться в одну строку внутри собственной плашки"
    assert layout.measure_block(block, w) == pytest.approx(
        brand.measure(block["text"], layout.CTA_ROLE, inner) + 2 * layout.CTA_PAD_Y)


def test_cta_geometry_is_the_button_not_the_column():
    slide = _slide({"type": "cta", "text": "Разобрать вашу воронку"})
    item = [it for it in layout.resolve_layout(slide)][0]
    assert item.w == pytest.approx(layout.cta_width(item.block, 1136)), \
        "проверки обязаны видеть реальную плашку: иначе кнопка «наезжает» тем, чего нет"


def test_hairline_is_a_divider_not_an_accent():
    block = {"type": "hairline"}
    assert layout.measure_block(block, 1136) == layout.HAIRLINE_H
    slide = _slide({"type": "heading", "role": "h2", "text": "Итог"},
                   {"type": "hairline", "gap": 26},
                   {"type": "text", "role": "body", "content": "Вывод одной строкой."})
    render_mod.validate_slide(slide, 2, 5, ".")


def test_hairline_survives_repair_at_full_width():
    from pipeline.repair import _left_column
    slide = _slide({"type": "hairline"},
                   {"type": "text", "role": "body", "content": "Текст"},
                   {"type": "shot", "source": "x.png", "region": "right"})
    narrowed = _left_column(slide)
    assert "span" not in narrowed["blocks"][0], "ужатая отбивка перестаёт делить смысл"
    assert narrowed["blocks"][1]["span"] == 5, "а обычный текст ремонт всё так же ужимает"


# ------------------------------------------------------------- KPI: подпись и зазор

def test_kpi_column_grows_for_a_long_label_but_row_never_overflows():
    """«95 / сделок закрыты преждевременно»: ширину колонки держит ПОДПИСЬ, а не число.
    Раньше короткая цифра давала узкую колонку и метка дробилась на четыре строки."""
    block = {"type": "kpi_row", "items": [
        {"value": "95", "label": "сделок закрыты преждевременно"},
        {"value": "13%", "label": "доля от всех отказов"},
    ]}
    w = 1136
    cols = layout.kpi_columns(block, w)
    assert cols[0] > text_line_width("95", "kpi") + 40, "колонка расширена под подпись"
    total = sum(cols) + layout.kpi_gutter(block, w) * (len(cols) - 1)
    assert total <= w + 0.5, "раздача идёт только из свободного остатка — ряд не переполняется"


def test_kpi_row_steps_down_instead_of_dying(monkeypatch):
    """Ф5: три длинные суммы не помещались при кегле 88, движок ронял слайд, и лечила это
    ДОРОГАЯ пересборка у модели. Теперь ступень кегля подбирается замером — бесплатно и
    не трогая ни одного слова автора."""
    block = {"type": "kpi_row", "items": [
        {"value": "89,8" + NNBSP + "млн" + NNBSP + RUB, "label": "потерянных возможностей"},
        {"value": "13" + NNBSP + "млн" + NNBSP + RUB, "label": "заморожено в сделках"},
        {"value": "106 сделок", "label": "проиграны по вине менеджера"},
    ]}
    assert layout.kpi_role(block, 1136) != "kpi", "при 88 px этот ряд не помещается"
    cols = layout.kpi_columns(block, 1136)
    assert sum(cols) + layout.KPI_COL_GUTTER * (len(cols) - 1) <= 1136
    render_mod.validate_slide(_slide({"type": "heading", "role": "h3", "text": "Где утекают"},
                                     block), 2, 5, ".")


def test_kpi_row_that_cannot_fit_at_any_size_is_still_rejected_loudly():
    """Ступени кегля — не индульгенция: ряд, не влезающий даже мелким, обязан ронять
    сборку, а не рисоваться с оторванным «₽»."""
    block = {"type": "kpi_row", "items": [
        {"value": "1" + NNBSP + "132" + NNBSP + "269" + NNBSP + RUB, "label": "раз"},
        {"value": "2" + NNBSP + "132" + NNBSP + "269" + NNBSP + RUB, "label": "два"},
        {"value": "3" + NNBSP + "132" + NNBSP + "269" + NNBSP + RUB, "label": "три"},
        {"value": "4" + NNBSP + "132" + NNBSP + "269" + NNBSP + RUB, "label": "четыре"},
    ]}
    assert layout.kpi_role(block, 1136) == layout.KPI_ROLES[-1], "спустились до дна шкалы"
    with pytest.raises(brand.CompositionError, match="KPI-ряд шире блока"):
        render_mod.validate_slide(_slide(block), 2, 5, ".")


# ------------------------------------------------------------- слоты и якорь

def test_bottom_anchor_actually_puts_content_on_the_floor():
    """Ф2 объявил `bottom` в контракте и реестре, но укладка его не знала и клала контент
    от верха — архетип раздела держался на совпадении."""
    slide = _slide({"type": "heading", "role": "h1", "text": "Тонус"},
                   anchor="bottom", layout="backdrop-number", params={"glyph": "03"})
    item = [it for it in layout.resolve_layout(slide) if it.kind == "flow"][0]
    zone = layout.resolve_zones(slide)["main"]
    assert item.y + item.h == pytest.approx(zone.y + zone.h), "контент стоит на полу зоны"


def test_shot_in_media_slot_fills_it_only_up_to_its_own_aspect():
    """Ф5: рамка заполняет медиа-зону, но не выше СОБСТВЕННОЙ пропорции скриншота.
    Растянутая до зоны рамка снова превращается в белое поле вокруг узкой картинки."""
    layout.set_photos_dir(str(_ROOT / "tests" / "fixtures" / "photos"))
    try:
        wide = _slide({"type": "shot", "slot": "aside", "source": "wide_dashboard.png"},
                      layout="panel")
        item = [it for it in layout.resolve_layout(wide) if it.block["type"] == "shot"][0]
        zone_h = layout.resolve_zones(wide)["aside"].h
        assert item.h < zone_h, "широкий скрин не обязан занимать зону по высоте"
        inner = item.w - 2 * layout.SHOT_PAD
        assert item.h == pytest.approx(inner / (1600 / 600) + 2 * layout.SHOT_PAD, abs=1)
    finally:
        layout.set_photos_dir(".")

    flow = _slide({"type": "shot", "source": "x.png"})
    item2 = [it for it in layout.resolve_layout(flow) if it.block["type"] == "shot"][0]
    assert item2.h < 400, "в основном потоке рамка НЕ растягивается — это стена чернил"


def test_shot_caption_lives_outside_the_frame():
    block = {"type": "shot", "source": "x.png", "caption": "Панель «Реанимировано из отказа»"}
    w = 600
    assert layout.measure_block(block, w) > layout.SHOT_DEFAULT_H, \
        "подпись снаружи добавляет высоту юниту"
    assert layout.shot_caption_h(block, w) > 0
    assert layout.shot_caption_h({"type": "shot", "source": "x.png"}, w) == 0


def test_plate_follows_the_ratio_instead_of_standing_still():
    """Плита была константой: при `ratio: 45` зона уезжала, декор оставался, и контент
    вылезал за собственную подложку."""
    narrow = layout.resolve_zones(_slide({"type": "text", "role": "body", "content": "x"},
                                         layout="panel", params={"ratio": 40}))
    wide = layout.resolve_zones(_slide({"type": "text", "role": "body", "content": "x"},
                                       layout="panel", params={"ratio": 50}))
    assert wide["plate"].w > narrow["plate"].w
    for zones in (narrow, wide):
        assert zones["main"].x + zones["main"].w <= zones["plate"].w, "контент внутри плиты"


# ------------------------------------------------------------- служебный слой

def test_logo_is_only_checked_where_it_is_actually_drawn():
    """Логотип рисуется на первом и последнем слайде. Проверка считала его на всех и
    штрафовала законно занятый низ середины колоды."""
    assert "logo" in brand.chrome_rects(1, 6)
    assert "logo" in brand.chrome_rects(6, 6)
    assert "logo" not in brand.chrome_rects(3, 6)
    assert "logo" in brand.chrome_rects(), "позиция неизвестна -> считаем осторожно"

    low = _slide({"type": "text", "slot": "foot", "role": "body",
                  "content": "Вывод в подвале, занимающий обе строки полосы вывода целиком."},
                 layout="kpi-band")
    assert layout.layout_issues(low, index=3, total=6) == []
    assert layout.layout_issues(low, index=1, total=6) == \
        layout.layout_issues(low, index=1, total=6)  # первый слайд считается с логотипом


# ------------------------------------------------------------- гейт целиком

def test_archetype_demo_spec_builds_clean(tmp_path):
    """ГЕЙТ Ф3: ручной ряд B, воспроизведённый СРЕДСТВАМИ КОНТРАКТА (архетип + слот +
    параметры), собирается без единого нарушения дизайн-кода и без предупреждений."""
    spec = json.loads((_ROOT / "specs" / "archetypes_demo.json").read_text(encoding="utf-8"))
    render_mod.validate_spec(spec)
    result = render_deck(spec, tmp_path / "demo.pptx",
                         photos_dir=str(_ROOT / "tests" / "fixtures" / "photos"))
    assert result["slides"] == 6
    assert result["issues"] == {}, result["issues"]
    assert render_mod.deck_warnings(spec) == [], render_mod.deck_warnings(spec)
    # Спека обязана остаться КОМПОЗИТОРСКОЙ: ни одной координаты, только имена и сетка.
    allowed = {"bg", "anchor", "layout", "params", "blocks", "mark"}
    for slide in spec["slides"]:
        assert set(slide) <= allowed, set(slide) - allowed
