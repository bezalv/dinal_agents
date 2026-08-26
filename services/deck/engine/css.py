#!/usr/bin/env python3
"""
ДИНАЛ · дизайн-код в виде CSS-переменных (CC-21 Ф1).

Зачем. Рендер переезжает в браузер, и вёрстке нужны те же величины, что знает движок:
кегли, цвета, поля, ритм. Написать их вторым списком в .css означало бы завести вторую
модель мира — она разойдётся с первой ровно в тот день, когда никто не будет смотреть.
Поэтому таблицы стилей здесь НЕТ: CSS собирается из `brand.py` и `layout.py` на лету.

Имена переменных — имена контракта бренда (`contract.py`): ступени типошкалы и цветовые
роли называются в CSS ровно так же, как их видит модель и как их проверяет движок.

Цвет зависит от фона слайда: `resolve_color(role, bg)`. В CSS это выражено переопределением
тех же переменных внутри `[data-bg="dark"]` — то есть роль остаётся ролью, а конкретный
RGB подставляет фон, как и в старом рендере.

Шрифты вшиваются в CSS как data-URI: страница открывается из временного файла, а Chromium
не отдаёт локальные шрифты по file:// (CORS). Вшитый шрифт снимает и это, и вопрос путей.
"""
import base64
from pathlib import Path

from . import brand, layout
from .brand import TYPE

# Веса движка -> числовые веса CSS. Единственное место, где эти два мира встречаются;
# полнота покрытия проверяется тестом (каждый вес типошкалы обязан иметь число).
CSS_WEIGHT = {
    'light': 300,
    'regular': 400,
    'medium': 500,
    'bold': 700,
    'extrabold': 800,
}

# Начертания для @font-face: файл -> (вес, курсив). Источник имён файлов — движок.
_FACE_FILES = [
    ('light', False, 'CoreSansM-35Light.otf'),
    ('light', True, 'CoreSansM-35LightItalic.otf'),
    ('regular', False, 'CoreSansM-45Regular.otf'),
    ('medium', False, 'CoreSansM-55Medium.otf'),
    ('bold', False, 'CoreSansM-65Bold.otf'),
    ('extrabold', False, 'CoreSansM-75ExtraBold.otf'),
]

_FONT_DIR = Path(__file__).parent / 'fonts'


def _hex(color):
    """RGBColor -> #RRGGBB. Величины цвета живут в brand.py и только там."""
    return '#' + str(color)


def _px(value):
    """Целые px без хвоста: 72.0 -> 72px. В CSS дробные пиксели дают полупиксельные швы."""
    return f'{value:g}px'


def _tracking_em(style):
    """Трекинг pptx (1/100 pt на символ) -> em. Кегль движка в px, pt = px * 0.75."""
    if not style['spc']:
        return '0'
    return f"{(style['spc'] / 100) / (style['size'] * 0.75):.4f}em"


def type_tokens():
    """Типошкала: по переменной на каждое свойство ступени.

    Ступень целиком (`font: ...`) не годится: шаблоны переопределяют кегль отдельно от
    межстрочного (узкая колонка, длинное русское слово), а сокращённая запись сбрасывает
    всё остальное молча.
    """
    out = {}
    for role, style in TYPE.items():
        out[f'--type-{role}-size'] = _px(style['size'])
        out[f'--type-{role}-lh'] = f"{style['lh']:g}"
        out[f'--type-{role}-weight'] = str(CSS_WEIGHT[style['weight']])
        out[f'--type-{role}-tracking'] = _tracking_em(style)
        out[f'--type-{role}-caps'] = 'uppercase' if style['caps'] else 'none'
    return out


def color_tokens(bg):
    """Цветовые роли под конкретный фон — через ту же функцию, что красит старый рендер."""
    from .measure import resolve_color
    from .contract import color_roles
    return {f'--color-{role}': _hex(resolve_color(role, bg)) for role in color_roles()}


def tokens():
    """Все переменные: общие (`root`) и переопределяемые тёмным фоном (`dark`)."""
    root = {
        # холст и сетка
        '--slide-w': _px(brand.SLIDE_W),
        '--slide-h': _px(brand.SLIDE_H),
        '--margin': _px(brand.MARGIN),
        '--gutter': _px(brand.GUTTER),
        '--col-w': _px(round(brand.COL_W, 2)),
        '--content-w': _px(brand.CONTENT_W),
        '--work-h': _px(brand.SLIDE_H - 2 * brand.MARGIN),
        '--columns': str(brand.COLUMNS),

        '--font': f'"{brand.FONT}"',
        # Начертание акцент-слова берётся из движка, а не назначается вёрсткой.
        '--accent-weight': str(CSS_WEIGHT[brand.ACCENT_FACE['weight']]),
        # Фон СТОЛА вокруг слайда — не бренд, но и не литерал в правилах: иначе появляется
        # величина, которой нет в токенах, и проверка «нет второго списка» теряет смысл.
        '--workbench': '#2B2B2B',

        # поверхности и декор: фон слайда и бледные элементы фирменного слоя
        '--surface-light': _hex(brand.WHITE),
        '--surface-chalk': _hex(brand.CHALK),
        '--surface-dark': _hex(brand.CHARCOAL),
        '--decor-pattern': _hex(brand.PATTERN),
        '--decor-line': _hex(brand.CHALK_LINE),
        '--decor-accent': _hex(brand.SALAT),

        # знак и его защитное поле
        '--logo-h': _px(brand.LOGO_H),
        '--logo-w': _px(round(brand.LOGO_W, 2)),
        '--logo-clear': _px(brand.LOGO_CLEAR),
        # Насколько зона обязана отступить от низа на слайде со знаком: знак с защитным
        # полем заходит в рабочую область, и место под него резервирует РАСКЛАДКА,
        # а не удача. Без этого титул и финал стабильно ловят «текст прилип к знаку».
        '--logo-reserve': _px(brand.LOGO_H + brand.LOGO_CLEAR),
        # Насколько блок отступает вправо, чтобы обойти знак: его ширина плюс защитное поле.
        '--logo-notch': _px(brand.LOGO_W + brand.LOGO_CLEAR),
        '--mark-w': _px(layout.MARK_WIDTH),
        '--mark-corner-w': _px(layout.MARK_CORNER_WIDTH),
        '--mark-corner-inset': _px(layout.MARK_CORNER_INSET),

        # ритм: те же величины, по которым старый путь мерил высоту блоков
        '--para-gap': _px(layout.PARA_GAP),
        # Колонка номера шага — две колонки сетки рабочей области: та же геометрия,
        # по которой шаги считает старый путь (`layout.steps_geometry`).
        '--step-num-w': _px(round(layout.steps_geometry(0, brand.CONTENT_W)[2], 2)),
        '--step-gap': _px(layout.STEP_ROW_GAP),
        '--card-pad': _px(layout.CARD_PAD),
        '--kpi-gutter': _px(layout.KPI_COL_GUTTER),
        '--kpi-gutter-max': _px(layout.KPI_COL_GUTTER_MAX),
        '--kpi-label-gap': _px(layout.KPI_LABEL_GAP),
        '--gap-kpi-row': _px(layout.STEP_ROW_GAP),
        '--kpi-min-col': _px(layout.KPI_MIN_COL),
        '--hairline': _px(layout.HAIRLINE_H),

        # подпись презентации в подвале (CC-36): зазор до номера страницы
        '--deck-title-gap': _px(layout.DECK_TITLE_GAP),

        # расход из потолка (CC-30)
        '--progress-bar-h': _px(layout.PROGRESS_BAR_H),
        '--progress-gap': _px(layout.PROGRESS_GAP),
        '--progress-radius': _px(layout.PROGRESS_RADIUS),

        # таблица (CC-30)
        '--table-row-pad': _px(layout.TABLE_ROW_PAD),
        '--table-col-gap': _px(layout.TABLE_COL_GAP),

        # полосы (CC-30): те же величины, по которым считается высота блока в замере
        '--bars-row-h': _px(layout.BARS_ROW_H),
        '--bars-row-gap': _px(layout.BARS_ROW_GAP),
        '--bars-label-w': _px(layout.BARS_LABEL_W),
        '--bars-value-w': _px(layout.BARS_VALUE_W),
        '--bars-gap': _px(layout.BARS_GAP),
        '--bars-radius': _px(layout.BARS_RADIUS),
        '--cta-pad-x': _px(layout.CTA_PAD_X),
        '--cta-pad-y': _px(layout.CTA_PAD_Y),
        '--field-label-gap': _px(layout.FIELD_LABEL_GAP),
        '--field-row-gap': _px(layout.FIELD_ROW_GAP),

        # медиа-слот: воздух вокруг чужого интерфейса и скругление подложки
        '--shot-pad': _px(layout.SHOT_PAD),
        # Рамка-пруф стремится к своей естественной высоте, а не довольствуется остатком:
        # скриншот в 160 px — это уже не доказательство, а марка на конверте.
        '--shot-default-h': _px(layout.SHOT_DEFAULT_H),
        '--shot-evidence-w': _px(layout.SHOT_EVIDENCE_W),
        '--shot-caption-gap': _px(layout.SHOT_CAPTION_GAP),
        '--shot-radius': _px(layout.SHOT_RADIUS),
        '--shot-min-h': _px(layout.SHOT_MIN_H),
    }
    root.update(type_tokens())
    root.update(color_tokens('light'))
    return {'root': root, 'dark': color_tokens('dark')}


def _font_face_rules():
    rules = []
    for weight, italic, filename in _FACE_FILES:
        data = base64.b64encode((_FONT_DIR / filename).read_bytes()).decode('ascii')
        rules.append(
            f'@font-face {{ font-family: "{brand.FONT}"; '
            f'font-weight: {CSS_WEIGHT[weight]}; '
            f'font-style: {"italic" if italic else "normal"}; '
            f'src: url(data:font/otf;base64,{data}) format("opentype"); }}'
        )
    return '\n'.join(rules)


def _block(selector, values):
    body = '\n'.join(f'  {name}: {value};' for name, value in values.items())
    return f'{selector} {{\n{body}\n}}'


def stylesheet(embed_fonts=True):
    """Дизайн-код одной строкой CSS: переменные + базовые правила слайда.

    Здесь только то, что верно для ЛЮБОГО слайда: холст, фон по роли, семейство шрифта,
    ступени типошкалы. Раскладки живут в шаблонах архетипов и берут отсюда переменные.
    """
    data = tokens()
    parts = []
    if embed_fonts:
        parts.append(_font_face_rules())
    parts.append(_block(':root', data['root']))
    parts.append(_block('.slide[data-bg="dark"]', data['dark']))
    parts.append(_BASE_RULES)
    return '\n\n'.join(parts) + '\n'


# Базовые правила. Намеренно короткие: всё, что можно выразить переменной, выражено ею.
_BASE_RULES = '''* { margin: 0; padding: 0; box-sizing: border-box; }

body { background: var(--workbench); font-family: var(--font), sans-serif; }

.slide {
  position: relative;
  width: var(--slide-w);
  height: var(--slide-h);
  overflow: hidden;
  background: var(--surface-light);
  color: var(--color-body);
}
.slide[data-bg="chalk"] { background: var(--surface-chalk); }
.slide[data-bg="dark"]  { background: var(--surface-dark); }

/* Рабочая зона: поле слайда со всех сторон. Всё содержание живёт внутри неё. */
.frame {
  position: absolute;
  left: var(--margin);
  top: var(--margin);
  width: var(--content-w);
  height: var(--work-h);
}

/* Ступени типошкалы: имя класса = имя роли в контракте бренда. */
''' + '\n'.join(
    f'.t-{role} {{ font-size: var(--type-{role}-size); line-height: var(--type-{role}-lh);\n'
    f'  font-weight: var(--type-{role}-weight); letter-spacing: var(--type-{role}-tracking);\n'
    f'  text-transform: var(--type-{role}-caps); }}'
    for role in TYPE
) + '''

/* Акцент-слово заголовка: тот же кегль, Light Italic, цветом акцента. Это НАЧЕРТАНИЕ
   внутри надписи, а не отдельная роль — конвертер отдаёт его отдельным run'ом. */
.accent { font-weight: var(--accent-weight); font-style: italic; color: var(--color-accent); }

/* Цветовые роли: имя класса = имя роли. Конкретный RGB подставляет фон слайда. */
.c-strong { color: var(--color-strong); }
.c-body   { color: var(--color-body); }
.c-muted  { color: var(--color-muted); }
.c-accent { color: var(--color-accent); }
'''


if __name__ == '__main__':
    print(stylesheet(embed_fonts=False))
