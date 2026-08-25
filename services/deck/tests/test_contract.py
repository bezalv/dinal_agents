#!/usr/bin/env python3
"""Машинный контракт бренда (CC-18 Ф2).

Смысл этих тестов — не «функция что-то возвращает», а инвариант: перечень допустимых
имён и реализация не имеют права разойтись. Разошлись однажды — и бренд снова
превращается в просьбу, которую модель нарушает молча.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.brand import TYPE  # noqa: E402
from engine.contract import (  # noqa: E402
    as_prompt, assert_known_color, block_types, color_roles, contract, role_enums,
    type_roles,
)
from engine.measure import resolve_color  # noqa: E402


def test_every_color_role_is_actually_paintable():
    """Каждое имя из перечня движок умеет покрасить — на обоих фонах."""
    for role in color_roles():
        for bg in ("light", "dark"):
            assert resolve_color(role, bg) is not None


def test_unknown_color_is_rejected_not_silently_fixed():
    """Выдуманный оттенок обязан назваться ошибкой, а не подмениться дефолтом.

    Ровно этот класс мы видели живьём: осветлённый логотип и цвета, которых в палитре
    нет. Молчаливая подмена скрывает нарушение — тогда бренд не ограничение, а пожелание.
    """
    with pytest.raises(ValueError) as err:
        assert_known_color("салатовый-посветлее")
    assert "контракт бренда" in str(err.value)
    with pytest.raises(ValueError):
        resolve_color("bright-green", "light")


def test_type_scale_comes_from_the_engine_not_a_copy():
    """Шкала в контракте — та же, что рисует движок, а не второй список рядом."""
    assert type_roles() == {name: style["size"] for name, style in TYPE.items()}
    assert type_roles()["hero"] > type_roles()["body"]


def test_role_enums_cover_every_block_that_has_a_role():
    """Каждой ролевой шкале из схемы есть ступени, и все они существуют в типошкале."""
    enums = role_enums()
    assert {"headingRole", "textRole", "numberRole", "listRole"} <= set(enums)
    for field, roles in enums.items():
        assert roles, field
        for role in roles:
            assert role in TYPE, f"{field}: ступень {role} не существует в типошкале"


def test_block_types_include_the_ones_the_engine_draws():
    types = block_types()
    for expected in ("heading", "text", "shot", "kpi_row", "cta", "callout"):
        assert expected in types, expected


def test_prompt_lists_names_and_hides_values():
    """Модели даётся ПЕРЕЧЕНЬ, а не палитра.

    Величины (RGB, пиксели) — не её решение: показать их значит пригласить их назначать,
    а потом ловить «почти брендовый» оттенок глазами.
    """
    text = as_prompt()
    for role in color_roles():
        assert role in text
    assert "#" not in text, "RGB в перечне быть не должно"
    assert "72D32C" not in text.upper()


def test_contract_is_one_object_without_handwritten_duplicates():
    data = contract()
    assert set(data) == {"block_types", "color_roles", "type_scale", "roles_by_field"}
    assert data["color_roles"] == color_roles()
    assert data["block_types"] == block_types()
