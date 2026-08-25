#!/usr/bin/env python3
"""Дизайн-код в CSS не имеет права разойтись с движком (CC-21 Ф1).

Смысл этих тестов не «функция что-то вернула», а инвариант: величина бренда существует
в ОДНОМ месте. Второй список появляется незаметно — кто-то правит кегль в .css, потому что
«так виднее», и колода начинает верстаться по одной модели мира, а проверяться по другой.
Здесь такое падает сразу.
"""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine import brand, layout  # noqa: E402
from engine.brand import TYPE  # noqa: E402
from engine.contract import color_roles, type_roles  # noqa: E402
from engine.css import CSS_WEIGHT, _FACE_FILES, stylesheet, tokens  # noqa: E402
from engine.measure import resolve_color  # noqa: E402


def _root():
    return tokens()['root']


def test_every_type_step_is_present_with_engine_values():
    """Каждая ступень типошкалы приезжает в CSS со своим кеглем, межстрочным и весом."""
    root = _root()
    for role, style in TYPE.items():
        assert root[f'--type-{role}-size'] == f"{style['size']:g}px"
        assert root[f'--type-{role}-lh'] == f"{style['lh']:g}"
        assert root[f'--type-{role}-weight'] == str(CSS_WEIGHT[style['weight']])
        assert root[f'--type-{role}-caps'] == ('uppercase' if style['caps'] else 'none')
    # Обратная сторона: в CSS нет ступеней, которых нет в движке.
    css_roles = {m.group(1) for m in re.finditer(r'--type-([a-z0-9-]+)-size', ' '.join(root))}
    assert css_roles == set(type_roles())


def test_color_roles_match_the_function_that_paints():
    """Цвет роли в CSS равен тому, что вернёт `resolve_color` — на обоих фонах."""
    data = tokens()
    for role in color_roles():
        assert data['root'][f'--color-{role}'] == '#' + str(resolve_color(role, 'light'))
        assert data['dark'][f'--color-{role}'] == '#' + str(resolve_color(role, 'dark'))
    assert set(data['dark']) == {f'--color-{role}' for role in color_roles()}


def test_geometry_and_rhythm_come_from_the_engine():
    """Сетка и ритм — те же величины, по которым старый путь считал высоты."""
    root = _root()
    expected = {
        '--slide-w': brand.SLIDE_W, '--slide-h': brand.SLIDE_H,
        '--margin': brand.MARGIN, '--gutter': brand.GUTTER,
        '--content-w': brand.CONTENT_W, '--work-h': brand.SLIDE_H - 2 * brand.MARGIN,
        '--logo-h': brand.LOGO_H, '--logo-clear': brand.LOGO_CLEAR,
        '--para-gap': layout.PARA_GAP, '--card-pad': layout.CARD_PAD,
        '--step-gap': layout.STEP_ROW_GAP, '--kpi-gutter': layout.KPI_COL_GUTTER,
        '--kpi-label-gap': layout.KPI_LABEL_GAP, '--hairline': layout.HAIRLINE_H,
        '--cta-pad-x': layout.CTA_PAD_X, '--cta-pad-y': layout.CTA_PAD_Y,
        '--shot-pad': layout.SHOT_PAD, '--shot-radius': layout.SHOT_RADIUS,
        '--shot-min-h': layout.SHOT_MIN_H, '--mark-w': layout.MARK_WIDTH,
    }
    for name, value in expected.items():
        assert root[name] == f'{value:g}px', name


def test_no_literal_values_outside_the_token_block():
    """В правилах нет ни цветов, ни размеров — только ссылки на переменные.

    Это и есть «второго списка не существует»: литерал в правиле означает величину,
    которую движок не знает и проверить не может.
    """
    css = stylesheet(embed_fonts=False)
    rules = css.split('.slide[data-bg="dark"] {', 1)[1].split('}', 1)[1]
    assert not re.search(r'#[0-9A-Fa-f]{3,8}\b', rules), 'цвет-литерал в правилах'
    assert not re.search(r'(?<![\w-])\d+(\.\d+)?(px|pt|em|rem)\b', rules), 'размер-литерал в правилах'


def test_every_variable_used_in_rules_is_declared():
    """Каждая `var(--x)` в правилах объявлена. Опечатка в имени = молча пустое свойство."""
    css = stylesheet(embed_fonts=False)
    declared = set(_root()) | set(tokens()['dark'])
    used = set(re.findall(r'var\((--[a-z0-9-]+)', css))
    assert used <= declared, f'необъявленные переменные: {sorted(used - declared)}'


def test_every_weight_of_the_scale_has_a_css_number_and_a_face_file():
    """Вес ступени обязан иметь и число для CSS, и файл начертания.

    Иначе браузер синтезирует жирность сам («фальшивый bold»), и снятая геометрия
    разойдётся с тем, что покажет PowerPoint.
    """
    scale_weights = {style['weight'] for style in TYPE.values()}
    assert scale_weights <= set(CSS_WEIGHT)
    face_weights = {weight for weight, _, _ in _FACE_FILES}
    assert scale_weights <= face_weights
    for _, _, filename in _FACE_FILES:
        assert (Path(brand.__file__).parent / 'fonts' / filename).exists(), filename


def test_tracking_is_converted_not_copied():
    """Трекинг из мира pptx (1/100 pt) переводится в em, а не переписывается числом."""
    root = _root()
    style = TYPE['eyebrow']
    expected = (style['spc'] / 100) / (style['size'] * 0.75)
    assert abs(float(root['--type-eyebrow-tracking'].rstrip('em')) - expected) < 1e-4
    assert root['--type-body-tracking'] == '0'


@pytest.mark.parametrize('embed', [True, False])
def test_stylesheet_is_self_contained(embed):
    """Со вшитыми шрифтами таблица стилей не зависит ни от путей, ни от сети."""
    css = stylesheet(embed_fonts=embed)
    assert (':root' in css) and ('.slide' in css)
    assert ('data:font/otf;base64,' in css) == embed
    assert 'http' not in css
