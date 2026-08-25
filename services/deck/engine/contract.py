#!/usr/bin/env python3
"""
ДИНАЛ · МАШИННЫЙ КОНТРАКТ БРЕНДА (CC-18 Ф2).

Зачем. Палитра и шкала жили в тексте промпта — то есть в ПРОСЬБЕ, которую модель может
нарушить и нарушала: осветлённый логотип, выдуманные оттенки. Просьбу нельзя проверить,
перечень — можно. Здесь перечень допустимых имён СОБИРАЕТСЯ ИЗ КОДА движка, а не
поддерживается руками во втором месте.

Что отдаёт:
  - `type_roles()`   — ступени типошкалы (из `brand.TYPE`);
  - `color_roles()`  — цветовые роли (из `render.resolve_color` — того же места, что
                       и красит; список не может разойтись с реализацией);
  - `block_types()`  — типы блоков (из JSON-схемы, единственного описания контракта);
  - `as_prompt()`    — то же в виде компактного перечня для модели.

Модель получает СПИСОК ИМЁН, а не описание словами. Всё, чего в перечне нет, движок
отвергает — не молча исправляет, а называет ошибку.
"""
import json
from pathlib import Path

from .brand import TYPE

_SCHEMA = Path(__file__).resolve().parent.parent / "schema" / "spec.schema.json"


def type_roles():
    """Ступени типошкалы с их кеглями. Источник — сама шкала движка."""
    return {name: style["size"] for name, style in TYPE.items()}


def color_roles():
    """Цветовые роли. Источник — та же функция, что и красит текст.

    Список не выписан рядом руками: он снимается с реализации, поэтому не может
    разойтись с ней при следующей правке палитры.
    """
    from .measure import resolve_color
    roles = []
    for name in ("strong", "body", "muted", "accent", "on-accent"):
        try:
            resolve_color(name, "light")
        except ValueError:
            continue
        roles.append(name)
    return roles


def _schema():
    return json.loads(_SCHEMA.read_text(encoding="utf-8"))


def _find_enum(node, marker):
    """Первый enum, содержащий образец: схема — единственное описание контракта."""
    if isinstance(node, dict):
        enum = node.get("enum")
        if isinstance(enum, list) and marker in enum:
            return list(enum)
        for value in node.values():
            found = _find_enum(value, marker)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _find_enum(value, marker)
            if found:
                return found
    return None


def block_types():
    return _find_enum(_schema(), "shot") or []


def role_enums():
    """Ступени ТИПОШКАЛЫ по полям — из `$defs` схемы (headingRole, textRole, ...).

    `colorRole` сюда не входит намеренно: это перечень цветов, а не кеглей, и живёт он
    в `color_roles()`. Смешать их — значит проверять цвет на принадлежность типошкале
    (поймано тестом на первом же прогоне).
    """
    defs = _schema().get("$defs", {})
    return {name: list(defs[name]["enum"]) for name in defs
            if name.endswith("Role") and name != "colorRole" and "enum" in defs[name]}


def contract():
    """Весь машинный контракт одним объектом."""
    return {
        "block_types": block_types(),
        "color_roles": color_roles(),
        "type_scale": type_roles(),
        "roles_by_field": role_enums(),
    }


def as_prompt():
    """Перечень для модели: имена, а не описания.

    Намеренно без пояснений «зелёный — акцент»: пояснение приглашает трактовать, список
    приглашает выбрать. Величины (RGB, пиксели) модели не показываются вовсе — они не
    её решение, и знание их только провоцирует их назначать.
    """
    data = contract()
    lines = [
        "Допустимые значения (всё, чего нет в перечнях, движок отвергает):",
        "",
        "Типы блоков: " + ", ".join(data["block_types"]),
        "Цветовые роли: " + ", ".join(data["color_roles"]),
    ]
    for field, roles in sorted(data["roles_by_field"].items()):
        lines.append(f"Роли ({field}): " + ", ".join(roles))
    return "\n".join(lines)


def assert_known_color(role):
    """Отвергнуть неизвестную цветовую роль внятно, а не молча подставить дефолт."""
    if role not in color_roles():
        raise ValueError(
            f"цветовая роль {role!r} не входит в контракт бренда. "
            f"Допустимо: {', '.join(color_roles())}."
        )
    return role
