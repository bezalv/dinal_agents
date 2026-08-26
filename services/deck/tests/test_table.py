#!/usr/bin/env python3
"""Блок `table` (CC-30): перечень позиций, у каждой величина.

Тип, которого у нас не было в принципе: смета КП «Ханты-Мансийск» просила его прямо, а
раскладывалась то в `fields`, то в разрезанный на слайды текст — и сумма отрывалась от
своей строки (CC-26).
"""
import sys
import zipfile
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

from engine import layout  # noqa: E402
from engine.measure import validate_spec  # noqa: E402
from pipeline.numfmt import format_numbers_in_spec  # noqa: E402
from pipeline.verbatim import collect_author_text, verbatim_diff  # noqa: E402
from pipeline.webbuild import render_deck  # noqa: E402

ESTIMATE = {"type": "table",
            "head": ["Наименование", "Стоимость, руб"],
            "rows": [
                {"cells": ["Витражи и двери, стеклопакеты, фурнитура", "4 015 635"]},
                {"cells": ["Доставка с учетом разгрузки", "245 000"]},
                {"cells": ["Услуга монтажа", "1 312 590"]},
                {"cells": ["Итого с изготовлением, доставкой и монтажом", "6 945 025 руб"],
                 "total": True},
            ]}


def _slide(*blocks):
    return {"bg": "light", "blocks": [dict(b) for b in blocks]}


def test_value_column_keeps_its_share_on_any_width():
    """Столбик сумм читают сверху вниз: его доля не зависит от ширины зоны."""
    shares = layout.table_shares(ESTIMATE)
    assert len(shares) == 2 and abs(sum(shares) - 1.0) < 1e-9
    assert shares[-1] == layout.TABLE_VALUE_SHARE
    # Замер в пикселях считает от той же доли, за вычетом зазора между колонками.
    wide = layout.table_columns(ESTIMATE, 1136)
    narrow = layout.table_columns(ESTIMATE, 700)
    assert sum(wide) + layout.TABLE_COL_GAP == pytest.approx(1136)
    assert sum(narrow) + layout.TABLE_COL_GAP == pytest.approx(700)


def test_total_row_is_set_apart():
    """Итог — то, ради чего таблицу читают: он крупнее позиций."""
    total = next(r for r in ESTIMATE["rows"] if r.get("total"))
    assert layout.table_row_role(total) == layout.TABLE_TOTAL_ROLE
    assert layout.table_row_role(ESTIMATE["rows"][0]) == layout.TABLE_CELL_ROLE


def test_long_estimate_does_not_shrink_but_splits():
    """Восемь строк — потолок: длинный перечень едет на второй слайд, а не мельчится."""
    rows = [{"cells": [f"Позиция {i}", str(1000 + i)]} for i in range(9)]
    with pytest.raises(ValueError, match="контракт"):
        validate_spec({"slides": [_slide({"type": "table", "rows": rows})]})


def test_every_cell_is_under_verbatim():
    """Ячейки и заголовки колонок — формулировки автора, а не наше оформление."""
    author = collect_author_text({"slides": [_slide(ESTIMATE)]})
    assert "Витражи" in author and "Наименование" in author and "6 945 025" in author

    without_delivery = {"slides": [_slide({**ESTIMATE, "rows": [
        r for r in ESTIMATE["rows"] if "Доставка" not in r["cells"][0]]})]}
    missing, _fabricated = verbatim_diff(author, without_delivery)
    assert "доставка" in missing, missing


def test_numbers_in_cells_get_the_same_typography():
    spec = format_numbers_in_spec({"slides": [_slide(ESTIMATE)]})
    cells = [c for row in spec["slides"][0]["blocks"][0]["rows"] for c in row["cells"]]
    assert any(" " in c for c in cells), cells


def test_estimate_fits_the_slide_and_reaches_the_pptx(tmp_path):
    """Смета укладывается в поле и едет в .pptx текстом.

    Ширины колонок держатся долями: строка сжимается вместе с зоной и вместе с выемкой
    под фирменный знак. В пикселях она вылезала за поле ровно на сумму зазоров.
    """
    out = tmp_path / "table.pptx"
    report = render_deck({"slides": [_slide(
        {"type": "heading", "role": "h2", "text": "Из чего складывается сумма"}, ESTIMATE)]},
        out, photos_dir=".")
    assert report["issues"] == {}, report["issues"]

    with zipfile.ZipFile(out) as archive:
        xml = archive.read("ppt/slides/slide1.xml").decode("utf-8")
    assert "Витражи" in xml and "Командировочные" not in xml
    assert "945" in xml
