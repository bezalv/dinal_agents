"""CC-10 Фаза 2: рендер новых примитивов светлого языка — accent-заголовок, kpi_row,
watermark-знак, переосмысленные акцент-массы."""
import sys
from pathlib import Path

import pytest
from pptx import Presentation

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine import measure as render_mod  # noqa: E402
from pipeline.webbuild import render_deck  # noqa: E402
from engine.brand import CompositionError, GREEN_DARK, SALAT, TYPE  # noqa: E402


def _slide(*blocks, bg="light", anchor="top", mark=False):
    s = {"bg": bg, "anchor": anchor, "blocks": list(blocks)}
    if mark:
        s["mark"] = True
    return s


# ------------------------------------------------------------ accent-заголовок

def test_accent_heading_renders_mixed_runs(tmp_path):
    spec = {"slides": [_slide(
        {"type": "eyebrow", "text": "МАРКЕТИНГ-КИТ", "gap": 24},
        {"type": "heading", "role": "display", "text": "ИИ-контур управления продажами",
         "accent": "продажами", "span": 10},
    )]}
    out = tmp_path / "accent.pptx"
    render_deck(spec, out)
    prs = Presentation(str(out))
    runs = [r for sh in prs.slides[0].shapes if sh.has_text_frame
            for p in sh.text_frame.paragraphs for r in p.runs]
    italic_runs = [r for r in runs if r.font.italic]
    assert len(italic_runs) == 1 and italic_runs[0].text == "продажами"
    assert not italic_runs[0].font.bold, "акцент-слово — Light Italic, не bold"


def test_accent_must_be_substring_of_heading():
    slide = _slide({"type": "heading", "role": "h2", "text": "Заголовок слайда",
                    "accent": "другие слова", "span": 8})
    with pytest.raises(CompositionError, match="подстрокой"):
        render_mod.validate_slide(slide, 2, 5, ".")


# ------------------------------------------------------------------- kpi_row

def _kpi(*pairs):
    return {"type": "kpi_row", "items": [{"value": v, "label": l} for v, l in pairs]}


def test_kpi_row_renders_and_glued_currency_does_not_wrap(tmp_path):
    # «6,56 млн ₽» со склейкой numfmt (узкие шпации) — одна строка, ряд собирается.
    spec = {"slides": [_slide(
        {"type": "heading", "role": "h2", "text": "Каждый восьмой отказ преждевременный",
         "span": 10, "gap": 48},
        _kpi(("95", "сделок закрыты преждевременно"),
             ("13%", "доля от всех отказов"),
             ("6,56 млн ₽", "сумма найденных потерь")),
    )]}
    result = render_deck(spec, tmp_path / "kpi.pptx")
    assert result["slides"] == 1


def test_kpi_row_wider_than_block_falls_with_reason():
    slide = _slide(
        {"type": "heading", "role": "h2", "text": "Ряд не влезает", "span": 6, "gap": 48},
        {**_kpi(("12 992 031 ₽", "заморожено"),
                ("73,59 млн ₽", "сумма отказов"),
                ("1 132 269 ₽", "возвращено")), "span": 6},
    )
    with pytest.raises(CompositionError, match="шире блока"):
        render_mod.validate_slide(slide, 2, 5, ".")


# ----------------------------------------------------------------- watermark

def test_mark_draws_pale_sign_without_eating_air(tmp_path):
    lean = _slide(
        {"type": "heading", "role": "hero", "text": "03", "color": "accent", "gap": 24},
        {"type": "heading", "role": "h2", "text": "Тонус"},
    )
    with_mark = {**lean, "mark": True}
    # знак — текстура: слайд с ним проходит те же проверки (воздух не съеден)
    render_mod.validate_slide(with_mark, 2, 5, ".")
    prs_path_a = tmp_path / "a.pptx"
    prs_path_b = tmp_path / "b.pptx"
    render_deck({"slides": [lean]}, prs_path_a)
    render_deck({"slides": [with_mark]}, prs_path_b)
    pics_a = sum(1 for sh in Presentation(str(prs_path_a)).slides[0].shapes if sh.shape_type == 13)
    pics_b = sum(1 for sh in Presentation(str(prs_path_b)).slides[0].shapes if sh.shape_type == 13)
    assert pics_b == pics_a + 1, "mark:true добавляет ровно одну картинку-знак"


# --------------------------------------------------- акцент-массы (правка Сани №2)

def test_small_green_text_is_language_not_accent():
    # зелёный eyebrow + зелёные подписи (мелочь) НЕ съедают бюджет акцентов
    slide = _slide(
        {"type": "eyebrow", "text": "КЕЙС · ЗАВОД", "color": "accent", "gap": 24},
        {"type": "heading", "role": "h2", "text": "Заголовок слайда с акцентом",
         "accent": "акцентом", "span": 9, "gap": 32},
        {"type": "text", "role": "small", "content": "мелкая зелёная подпись", "color": "accent"},
        {"type": "rule"},
    )
    # массы: accent-слово в h2 (44 ≥ 40) + rule = 2 ≤ MAX_ACCENTS — проходит
    render_mod.validate_slide(slide, 2, 5, ".")


def test_three_green_masses_still_fall():
    slide = _slide(
        {"type": "heading", "role": "h2", "text": "Первая зелёная масса", "color": "accent",
         "span": 8, "gap": 24},
        {"type": "number", "role": "display", "text": "42", "color": "accent", "gap": 24},
        {"type": "rule"},
    )
    with pytest.raises(CompositionError, match="акцент"):
        render_mod.validate_slide(slide, 2, 5, ".")
