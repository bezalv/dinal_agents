"""Контракт спеки (schema/spec.schema.json) — jsonschema-сторона.

Зеркалит packages/contracts/src/deck.ts (Zod). Здесь проверяем ТОЛЬКО принятие/отказ
формы схемой (`validate_spec` = чистый jsonschema, без рендера). Отрисовка/замер блока
`shot` покрыты в test_render.py (Фаза 1). Держать синхронным с deck.test.ts.
"""
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine import measure as render_mod  # noqa: E402


def _spec_with(block):
    return {"slides": [{"bg": "dark", "anchor": "top", "blocks": [block]}]}


def test_jsonschema_accepts_a_full_shot_block():
    render_mod.validate_spec(
        _spec_with(
            {
                "type": "shot",
                "source": "IMG_2026.png",
                "caption": "дашборд «Реанимировано» — 1,13 млн ₽",
                "region": "right",
                "height": 360,
                "col": 6,
                "span": 6,
            }
        )
    )


def test_jsonschema_accepts_a_minimal_shot_block():
    render_mod.validate_spec(_spec_with({"type": "shot", "source": "снимок.jpg"}))


def test_jsonschema_rejects_a_shot_without_source():
    with pytest.raises(ValueError):
        render_mod.validate_spec(_spec_with({"type": "shot", "caption": "нет источника"}))


def test_jsonschema_rejects_a_shot_with_unknown_property():
    # additionalProperties:false — цветовой роли у нейтральной рамки нет
    with pytest.raises(ValueError):
        render_mod.validate_spec(_spec_with({"type": "shot", "source": "x.png", "color": "accent"}))


def test_jsonschema_rejects_a_shot_region_outside_the_set():
    with pytest.raises(ValueError):
        render_mod.validate_spec(_spec_with({"type": "shot", "source": "x.png", "region": "left"}))
