#!/usr/bin/env python3
"""
ДИНАЛ · спека -> HTML-страница колоды (CC-21 Ф3).

Раскладка перестала быть кодом рисования и стала шаблоном: зоны архетипа — CSS-правила,
блок спеки — элемент с классом своей ступени типошкалы и цветовой роли. Композитор всё так
же присылает СМЫСЛ (тип блока, ступень, акцент, слот), а величины берутся из движка.

Зоны НЕ переписаны руками: правила генерируются из того же реестра `layout.ARCHETYPES`,
по которому живёт старый путь. Иначе к моменту первой правки у нас снова было бы две
геометрии — одна в питоне, другая в стилях.

Что здесь принципиально иначе, чем в старом рендере:
  - высоту строки считает браузер, а не оценка через Pillow;
  - медиа-слот подгоняется под пропорцию картинки САМ: высота задаётся зоной, ширину
    берёт `width: fit-content` от вписанной картинки. Пустых полей внутри рамки не бывает
    (замечание владельца по CC-20: чужой интерфейс не должен болтаться в чужой коробке);
  - вертикальное распределение — flex-якорь зоны, а не двухпроходная укладка.
"""
import html as _html
from pathlib import Path

from . import layout
from .brand import COLUMNS, GUTTER, LOGO_CLEAR, LOGO_H, MARGIN, SLIDE_H, SLIDE_W
from .css import stylesheet

# Ступень этих блоков назначает ФОРМА по замеру: своей у них нет и быть не может.
# Подставить здесь «разумный дефолт» — значит молча сверстать слайд не тем кеглем и
# спрятать то, что спека не прошла форму (ровно так пряталась причина падения CC-26).
_FORM_ROLE_BLOCKS = ('heading', 'text', 'number', 'list')

# Тип блока -> ступень типошкалы по умолчанию для блоков, чья ступень не обсуждается.
_DEFAULT_ROLE = {'eyebrow': 'eyebrow', 'card': 'body'}

# Тип блока -> цветовая роль по умолчанию. Тот же словарь, что у старого рендера.
_DEFAULT_COLOR = {'eyebrow': 'accent', 'heading': 'strong', 'number': 'strong',
                  'text': 'body', 'list': 'body', 'card': 'body', 'kpi_row': 'strong'}


def esc(value):
    return _html.escape(str(value), quote=True)


def _paras(content):
    """paragraphContent: строка или список строк -> список абзацев."""
    if isinstance(content, (list, tuple)):
        return [str(p) for p in content]
    return [str(content)]


def _mark_unused(block):
    """Пометка типа блока в разметке.

    Проверкам нужно знать не только кегль, но и РОЛЬ элемента: «заголовок не крупнее
    тела» — дефект, а «мелкая подпись мельче другой мелкой подписи» — норма. Без пометки
    проверка иерархии сравнивает два самых крупных кегля и на плоском слайде честно
    рапортует «доминанта 2.0», хотя заголовок там размером с текст (CC-21в).
    """
    return f' data-block="{block["type"]}"'


def _classes(block, extra=()):
    if block['type'] in _FORM_ROLE_BLOCKS:
        role = layout.role_of(block)
    else:
        role = block.get('role') or _DEFAULT_ROLE.get(block['type'])
    color = block.get('color') or _DEFAULT_COLOR.get(block['type'], 'body')
    names = [f'b-{block["type"]}']
    if role:
        names.append(f't-{role}')
    names.append(f'c-{color}')
    names.extend(extra)
    return ' '.join(names)


def _heading_html(block):
    """Заголовок с акцент-словом: акцент — начертание ВНУТРИ надписи, не отдельный блок."""
    text = block['text']
    accent = block.get('accent')
    if accent and accent in text:
        head, _, tail = text.partition(accent)
        inner = f'{esc(head)}<span class="accent">{esc(accent)}</span>{esc(tail)}'
    else:
        inner = esc(text)
    return f'<div class="{_classes(block)}">{inner}</div>'


def _image_ratio(source, photos_dir):
    """Пропорция картинки — чтобы слот обхватил её, а не наоборот."""
    path = Path(photos_dir) / source
    if not path.exists():
        return None
    from PIL import Image
    with Image.open(path) as im:
        return im.width / im.height if im.height else None


def _src(source, photos_dir):
    """Путь для браузера. Страница живёт в папке со скриншотами — путь остаётся относительным."""
    return esc(source)


def _block_html(block, photos_dir, missing, zone_w=None):
    """Разметка блока. Тип блока проставляется ОДНИМ местом — на выходе.

    Проверкам нужно знать не только кегль, но и роль элемента: «заголовок не крупнее
    тела» — дефект, «подпись мельче другой подписи» — норма. Расставлять пометку в
    каждой ветке значило бы забыть её ровно там, где она понадобится (CC-21в).
    """
    return _with_attr(_block_markup(block, photos_dir, missing, zone_w),
                      'data-block', block['type'])


def _with_attr(tag_html, name, value):
    close = tag_html.index('>')
    return f'{tag_html[:close]} {name}="{esc(value)}"{tag_html[close:]}'


def _table_basis(share, columns):
    """Ширина колонки для CSS: доля от строки БЕЗ зазоров между колонками.

    `flex-basis` в процентах считается от всей ширины контейнера, а `gap` добавляется
    сверх неё — строка выходила за поле ровно на сумму зазоров (поймано на смете КП).
    """
    gaps = layout.TABLE_COL_GAP * (columns - 1)
    return f'calc({share * 100:.2f}% - {share * gaps:.1f}px)'


def _block_markup(block, photos_dir, missing, zone_w=None):
    kind = block['type']

    if kind in ('eyebrow', 'number'):
        return f'<div class="{_classes(block)}">{esc(block["text"])}</div>'

    if kind == 'heading':
        return _heading_html(block)

    if kind == 'text':
        paras = ''.join(f'<p>{esc(p)}</p>' for p in _paras(block['content']))
        return f'<div class="{_classes(block)}">{paras}</div>'

    if kind == 'list':
        items = ''.join(
            f'<li><span class="marker">—</span>{esc(item)}</li>' for item in block['items'])
        return f'<ul class="{_classes(block)}">{items}</ul>'

    if kind == 'steps':
        items = ''.join(
            f'<div class="step"><div class="step__n" data-block="step-num">{esc(item["num"])}</div>'
            f'<div class="step__t t-body">{esc(item["text"])}</div></div>'
            for item in block['items'])
        return f'<div class="{_classes(block)}">{items}</div>'

    if kind == 'card':
        paras = ''.join(f'<p>{esc(p)}</p>' for p in block['paras'])
        return f'<div class="{_classes(block)}">{paras}</div>'

    if kind == 'bars':
        # Доли и акцент спрашиваем у движка: композитор объявляет только подписи и
        # авторские величины. Ширина полосы — следствие чисел, а не отдельное решение.
        accent = layout.bars_accent_index(block)
        rows = []
        for i, (item, share) in enumerate(layout.bars_shares(block)):
            fill = 'bar__fill bar__fill--accent' if i == accent else 'bar__fill'
            rows.append(
                f'<div class="bar">'
                f'<div class="bar__label t-{layout.BARS_LABEL_ROLE} c-muted">{esc(item["label"])}</div>'
                f'<div class="bar__track"><div class="{fill}" style="width:{share * 100:.1f}%"></div></div>'
                f'<div class="bar__value t-{layout.BARS_VALUE_ROLE} c-strong">{esc(item["value"])}</div>'
                f'</div>')
        return f'<div class="{_classes(block)}">{"".join(rows)}</div>'

    if kind == 'progress':
        share = layout.progress_share(block)
        label = (f'<div class="prg__label t-{layout.PROGRESS_LABEL_ROLE} c-muted">'
                 f'{esc(block["label"])}</div>') if block.get('label') else ''
        note = (f'<div class="prg__note t-{layout.PROGRESS_NOTE_ROLE} c-muted">'
                f'{esc(block["note"])}</div>') if block.get('note') else ''
        return (f'<div class="{_classes(block)}">{label}'
                f'<div class="prg__numbers">'
                f'<span class="t-{layout.PROGRESS_VALUE_ROLE} c-accent">{esc(block["value"])}</span>'
                f'<span class="prg__cap t-{layout.PROGRESS_CAP_ROLE} c-muted">из {esc(block["cap"])}</span>'
                f'</div>'
                f'<div class="prg__track"><div class="prg__fill" style="width:{share * 100:.1f}%"></div></div>'
                f'{note}</div>')

    if kind == 'table':
        shares = layout.table_shares(block)
        head = ''
        if block.get('head'):
            cells = ''.join(
                f'<div class="tbl__cell t-{layout.TABLE_HEAD_ROLE} c-muted"'
                f' style="flex-basis:{_table_basis(share, len(shares))}">{esc(title)}</div>'
                for title, share in zip(block['head'], shares))
            head = f'<div class="tbl__row tbl__row--head">{cells}</div>'
        rows = []
        for row in block.get('rows', []):
            role = layout.table_row_role(row)
            tone = 'c-strong' if row.get('total') else 'c-body'
            cells = ''.join(
                f'<div class="tbl__cell t-{role} {tone}"'
                f' style="flex-basis:{_table_basis(share, len(shares))}">{esc(cell)}</div>'
                for cell, share in zip(row.get('cells', []), shares))
            mark = ' tbl__row--total' if row.get('total') else ''
            rows.append(f'<div class="tbl__row{mark}">{cells}</div>')
        return f'<div class="{_classes(block)}">{head}{"".join(rows)}</div>'

    if kind == 'fields':
        items = ''.join(
            f'<div class="field"><div class="field__label t-small c-muted">{esc(item["label"])}</div>'
            f'<div class="field__text t-body">{esc(item["text"])}</div></div>'
            for item in block['items'])
        return f'<div class="{_classes(block)}">{items}</div>'

    if kind == 'kpi_row':
        # Ступень цифры подбирает движок: крупная предпочтительна, мельче — только если
        # ряд иначе не влезает. Слова автора при этом не режутся никогда.
        # `_kpi_role` — уточнение по ФАКТУ раскладки (см. pipeline/webbuild.fit_rhythm):
        # замер по ширине зоны не знает про перенос ряда и про реальную ширину ячейки.
        role = block.get('_kpi_role') or layout.kpi_role(block, zone_w)
        cells = ''.join(
            f'<div class="kpi-cell">'
            f'<div class="kpi-cell__value t-{role} c-{item.get("color", "strong")}">{esc(item["value"])}</div>'
            f'<div class="kpi-cell__label t-small c-muted">{esc(item["label"])}</div></div>'
            for item in block['items'])
        return f'<div class="{_classes(block)}">{cells}</div>'

    if kind == 'rule':
        width = block.get('width') or 64
        return f'<div class="b-rule" style="width:{width:g}px"></div>'

    if kind == 'hairline':
        return '<div class="b-hairline"></div>'

    if kind == 'cta':
        return f'<div class="b-cta-row"><span class="b-cta t-lead">{esc(block["text"])}</span></div>'

    if kind in ('shot', 'image', 'callout'):
        return _media_html(block, photos_dir, missing)

    raise ValueError(f'неизвестный тип блока: {kind!r}')


def _media_html(block, photos_dir, missing):
    source = block['source']
    ratio = _image_ratio(source, photos_dir)
    if ratio is None:
        missing.append(source)
        return f'<div class="b-shot b-shot--missing"><div class="t-small c-muted">{esc(source)}</div></div>'

    style = f'--media-ar:{ratio:.4f}'
    if block.get('height'):
        style += f'; --media-h:{block["height"]:g}px'

    if block['type'] == 'image' and block.get('mode') == 'cover':
        # `cover` — картинка заполняет зону и обрезается ею: рамки и воздуха здесь нет,
        # это фон, а не пруф.
        return (f'<div class="b-image b-image--cover" style="{style}">'
                f'<img src="{_src(source, photos_dir)}" alt=""></div>')

    # Роль скриншота (CC-23 Ф3). `evidence` — улика при цифре, умеренная ширина.
    # `showcase` — витрина: слайд ровно про интерфейс, и тогда экран занимает всю зону.
    role = block.get('role') or 'evidence'
    caption = block.get('caption')
    caption_html = f'<div class="shot-caption t-small c-muted">{esc(caption)}</div>' if caption else ''
    value = block.get('value')
    value_html = f'<div class="callout-value t-h2 c-accent">{esc(value)}</div>' if value else ''
    return (f'<figure class="b-shot b-shot--{esc(role)}" style="{style}">'
            f'<div class="b-shot__frame"><img src="{_src(source, photos_dir)}" alt=""></div>'
            f'{value_html}{caption_html}</figure>')


def _box_style(block, zone_w, is_last):
    """Место блока в зоне: колонка сетки по горизонтали, назначенный ритм по вертикали.

    И `col/span`, и `gap` приходят из спеки — их ставит форма движка, а не вёрстка.
    Придумывать здесь свои интервалы значит завести третью модель ритма.
    """
    parts = []
    col_i = block.get('col', 0)
    span = block.get('span')
    if col_i or span:
        local = layout.zone_grid(zone_w)
        span = span if span is not None else COLUMNS - col_i
        width = span * local + (span - 1) * GUTTER
        parts.append(f'width:{width:.2f}px')
        if col_i:
            parts.append(f'margin-left:{col_i * (local + GUTTER):.2f}px')
    gap = block.get('gap')
    if gap and not is_last:
        parts.append(f'margin-bottom:{gap:g}px')
    return ';'.join(parts)


_ANCHOR = {'top': 'flex-start', 'center': 'center', 'bottom': 'flex-end'}


def _zone_html(slide, slot, blocks, zone, photos_dir, missing):
    spread = ' zone--spread' if slot in (slide.get('_spread') or ()) else ''
    notched = {tuple(m) for m in (slide.get('_notch') or ())}
    inner = ''
    for i, block in enumerate(blocks):
        style = _box_style(block, zone.w, i == len(blocks) - 1)
        piece = _block_html(block, photos_dir, missing, zone.w)
        if (slot, i) in notched:
            # Блок обходит знак: выемка вместо полосы-резерва.
            piece = piece.replace('class="', 'class="notch ', 1)
        if style:
            # Стиль вешается на сам блок: обёртка добавила бы в снятую геометрию
            # пустой прямоугольник, который потом ищи в проверках.
            piece = _with_style(piece, style)
        inner += piece
    # Геометрия зоны — из движка (`resolve_zones` знает про ratio, сторону и якорь),
    # а не из статичного правила: иначе `panel` с ratio 40 и с ratio 50 неотличимы.
    anchor = _ANCHOR.get(zone.anchor or 'top', 'flex-start')
    box = (f'left:{zone.x:.2f}px; top:{zone.y:.2f}px; width:{zone.w:.2f}px; '
           f'height:{zone.h:.2f}px; justify-content:{anchor}')
    return f'<div class="zone zone--{slot}{spread}" style="{box}">{inner}</div>'


def _with_style(tag_html, extra):
    """Дописать инлайновый стиль первому тегу фрагмента."""
    close = tag_html.index('>')
    head = tag_html[:close]
    if 'style="' in head:
        head = head.replace('style="', f'style="{extra};', 1)
    else:
        head += f' style="{extra}"'
    return head + tag_html[close:]


def _decor_html(slide):
    """Декоративный слой — из `layout.decor_items`: плита, цифра-подложка, знак.

    Композитор про декор не знает и объявить его не может; геометрию и кегль подложки
    считает движок. Прежняя версия читала `params` руками и не видела ни знака, который
    движок кладёт в поле `mark`, ни рассчитанного кегля глифа.
    """
    parts = []
    for item in layout.decor_items(slide):
        box = f'left:{item.x:.2f}px; top:{item.y:.2f}px; width:{item.w:.2f}px; height:{item.h:.2f}px'
        if item.kind == 'plate':
            parts.append(f'<div class="decor-plate decor-plate--{esc(item.payload)}"'
                         f' style="{box}"></div>')
        elif item.kind == 'glyph':
            parts.append(f'<div class="decor-glyph" style="{box}; '
                         f'font-size:{item.size:.0f}px">{esc(item.payload)}</div>')
        elif item.kind == 'mark':
            parts.append(f'<img class="decor-mark" style="{box}"'
                         f' src="{asset_uri("mark_pale.png")}" alt="">')
    return ''.join(parts)


def group_blocks(slide):
    """Блоки по зонам — ТЕМИ ЖЕ функциями движка, что и у старого пути.

    Раньше здесь разбиралась спека вручную: `slide.get('archetype')`, `block.get('slot')`.
    Движок же хранит архетип в поле `layout` и раздаёт слоты через `slot_of` — поля с
    такими именами шаблон просто не видел, и КАЖДЫЙ слайд рисовался потоком `flow`
    (CC-21в). Спрашивать движок — единственный способ не разойтись с ним снова.
    """
    archetype = layout.archetype_of(slide)
    zones = layout.resolve_zones(slide)
    slots = [name for name in layout.ARCHETYPE_SLOTS[archetype] if name in zones]
    grouped = {slot: [] for slot in slots}
    for block in slide.get('blocks', []):
        grouped[layout.slot_of(block, archetype, zones)].append(block)
    return slots, grouped


def _is_chapter_edge(slide, index, total):
    """Обложка, слайд-раздел или финал — границы главы.

    Титул и финал определяются позицией, раздел — навигационным номером в заголовке
    («01 Дашборды CRM»): тем же разбором, которым его узнаёт форма.
    """
    if index == 1 or index == total:
        return True
    for block in slide.get('blocks', []):
        if block.get('type') in ('heading', 'number') and layout.nav_number_of(block.get('text') or ''):
            return True
    return False


def slide_html(slide, index, total, photos_dir='.', missing=None, continued=False,
               dom_id=None, deck_title=None):
    """Один слайд: декор, зоны с блоками, служебный слой.

    `dom_id` — идентификатор элемента на странице. По умолчанию он совпадает с позицией
    в колоде, но на странице ПЕРЕБОРА все варианты стоят «в одной позиции», и общий id
    делал их неразличимыми: геометрия снималась по `#s10` и четырежды возвращала первый
    вариант. Перебор при этом честно рапортовал об оценках — чужих (CC-27).
    """
    missing = missing if missing is not None else []
    archetype = layout.archetype_of(slide)
    # Фон живёт в поле `bg` — так его назначает форма и так его читает старый рендер.
    bg = slide.get('bg') or 'light'
    slots, grouped = group_blocks(slide)
    zone_by_slot = layout.resolve_zones(slide)

    # Зоны рисуются ВСЕ, включая пустые. Пустая зона ничего не показывает (она абсолютно
    # спозиционирована и не влияет на соседей), но обязана быть видна проверкам: раскладка
    # на две колонки с одной пустой колонкой формально безупречна и фактически — слайд,
    # съехавший в половину холста. Пока пустые зоны не попадали в DOM, проверять было
    # нечего (КП «Ханты-Мансийск», слайд сроков — CC-27).
    zones = ''.join(
        _zone_html(slide, slot, grouped[slot], zone_by_slot[slot], photos_dir, missing)
        for slot in slots)

    chrome = f'<div class="chrome-page t-small c-muted">{index:02d} / {total:02d}</div>'
    # Подпись презентации в подвале (CC-36, приём чужой системы). Клиент возвращается к
    # файлу через неделю и должен понимать, что перед ним, не листая к обложке. Не ставим
    # её на слайдах, где название и так стоит крупно: обложка, разделы, финал — их движок
    # узнаёт по служебному номеру и по тому, что подвал там не нужен.
    if deck_title and not _is_chapter_edge(slide, index, total):
        chrome += (f'<div class="chrome-deck t-small c-muted" data-block="deck-title">'
                   f'{esc(deck_title)}</div>')
    # Источник данных — подвал, а не абзац (CC-33). Пока он был текстом, модель «экономила»
    # на нём при длинном материале: на аналитике О.К.Н.А. атрибуция уцелела на 18 слайдах
    # из 33. Поле спеки рисует движок, и потерять его больше нельзя.
    if slide.get('source'):
        chrome += (f'<div class="chrome-source t-small c-muted" data-block="source">'
                   f'{esc(slide["source"])}</div>')
    if index == 1 or index == total:
        variant = 'white' if bg == 'dark' else 'color'
        chrome += (f'<img class="chrome-logo" src="{asset_uri(f"logo_{variant}.png")}"'
                   f' alt="ДИНАЛ">')

    with_logo = ' slide--with-logo' if (index == 1 or index == total) else ''
    # Второй слайд разворота: кикер приглушён и отбит чертой связки — «это продолжение»,
    # а не новый раздел с тем же названием.
    spread = ' slide--continued' if continued else ''
    return (f'<section class="slide a-{archetype}{with_logo}{spread}" id="{dom_id or f"s{index}"}"'
            f' data-bg="{bg}" data-archetype="{archetype}">'
            f'{_decor_html(slide)}{zones}{chrome}</section>')


def _spread_flags(slides):
    """Какие слайды — ПРОДОЛЖЕНИЕ предыдущего (разворот).

    Разрезанный надвое раздел обязан читаться как пара, а не как два случайных соседа.
    Признак пары — общий кикер: композитор ставит его одинаковым, когда слайды об одном.
    Изобретать новое поле не нужно, признак уже есть в спеке.
    """
    flags = []
    previous = None
    for slide in slides:
        kicker = next((b.get('text') for b in slide.get('blocks', [])
                       if b.get('type') == 'eyebrow'), None)
        flags.append(bool(kicker) and kicker == previous)
        previous = kicker or previous
    return flags


def deck_html(spec, photos_dir='.', embed_fonts=True, missing=None, as_position=None):
    """Вся колода одной страницей: один браузер, один проход, одна съёмка геометрии.

    `as_position=(index, total)` — нарисовать ВСЕ слайды страницы так, будто каждый стоит
    на этом месте колоды. Нужно перебору: кандидаты одного слайда живут на общей странице,
    и без этого они проверялись без знака, а на колоду ехали со знаком — вариант проходил
    отбраковку и приезжал с нарушением защитного поля (CC-23в, финал живого прогона).
    """
    missing = missing if missing is not None else []
    slides = spec['slides']
    continued = _spread_flags(slides)
    body = ''.join(slide_html(s, *(as_position or (i, len(slides))), photos_dir, missing,
                              continued=continued[i - 1], dom_id=f's{i}',
                              deck_title=spec.get('title'))
                   for i, s in enumerate(slides, 1))
    css = stylesheet(embed_fonts=embed_fonts) + chr(10) + LAYOUT_CSS
    return ('<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            f'<title>ДИНАЛ</title><style>{css}</style></head><body>{body}</body></html>')


# --------------------------------------------------------------------- правила раскладки
# Ни одной величины литералом: всё, что имеет размер или цвет, приходит переменной из
# движка (`css.py`). Проверяется тестом — это тот же инвариант, что и в Ф1.
LAYOUT_CSS = '''
/* ---- зона архетипа: колонка блоков с якорем по вертикали.
   `zone--spread` — когда даже растянутый ритм оставляет дыру внизу: блоки расходятся
   по всей зоне, и слайд перестаёт «висеть в верхней трети». Решение принимается по
   ФАКТИЧЕСКОЙ раскладке (см. pipeline/webbuild.fit_rhythm), а не на глаз. */
.zone { position: absolute; display: flex; flex-direction: column; }
/* Сжиматься имеет право ТОЛЬКО медиа: у картинки есть чем жертвовать — она уменьшится
   и останется собой. Текст жертвовать нечем: `min-height: 0` вместе с flex-shrink ужал
   заголовок и кикер слайда 2 РОВНО В НОЛЬ — блоки исчезли со слайда, хотя в спеке были
   (CC-24б). Перегруженная зона обязана вылезти за поле и попасться проверке, а не
   молча схлопнуть содержание. */
.zone > * { flex-shrink: 0; }
.zone > .b-shot { flex-shrink: 1; min-height: 0; }
.zone--spread { justify-content: space-between; }
/* Вертикальный ритм НЕ придумывается здесь: интервал каждого блока приходит из спеки
   (его назначает форма движка). Свои margin'ы между блоками были бы третьей моделью
   ритма — после формы и после проверок. */

.b-text p + p, .b-card p + p { margin-top: var(--para-gap); }

/* ---- расход из потолка (CC-30): число, полоса, пояснение.
   Потолок набран тише израсходованного и стоит рядом с ним, а не подписью к полосе:
   читатель сравнивает два числа, а полоса лишь показывает отношение между ними. */
.b-progress { display: flex; flex-direction: column; gap: var(--progress-gap); }
.prg__numbers { display: flex; align-items: baseline; gap: var(--progress-gap); }
.prg__track {
  height: var(--progress-bar-h);
  background: var(--surface-chalk);
  border-radius: var(--progress-radius);
}
.prg__fill { height: 100%; border-radius: var(--progress-radius); background: var(--decor-accent); }

/* ---- таблица (CC-30): перечень позиций, последняя колонка — величина.
   Черта между строками волосяная и служебная: она ведёт глаз, а не рисует сетку.
   Полноценной рамки нет намеренно — на слайде она читается как таблица из документа. */
.b-table { display: flex; flex-direction: column; }
.tbl__row {
  display: flex;
  gap: var(--table-col-gap);
  padding: var(--table-row-pad) 0;
  border-bottom: var(--hairline) solid var(--decor-line);
}
.tbl__row--head { padding-top: 0; }
/* Итог отбивается не только чертой, но и воздухом: ради него таблицу и читают. */
.tbl__row--total { border-bottom: none; border-top: var(--hairline) solid var(--color-strong); }
/* Ширина колонки задана числом из движка — по нему же считается высота блока в замере.
   `min-width: 0` запрещает ячейке РАСТИ от своего содержимого: у flex-элемента минимум
   по умолчанию равен ширине содержимого, и длинная позиция сметы раздвигала строку за
   поле слайда. Схлопнуться ячейка при этом не может — ширина у неё явная. */
.tbl__cell { flex: 0 0 auto; min-width: 0; overflow-wrap: anywhere; }
/* Колонка величин — столбик цифр, который читают сверху вниз: он выравнен вправо. */
.tbl__cell:last-child { text-align: right; }

/* ---- полосы (CC-30): подпись — дорожка — величина. Ни одной величины литералом:
   высота строки, зазоры и колонки приходят переменными из движка, потому что по ним
   же считается высота блока в замере. */
.b-bars { display: flex; flex-direction: column; gap: var(--bars-row-gap); }
.bar { display: flex; align-items: center; gap: var(--bars-gap); min-height: var(--bars-row-h); }
.bar__label { width: var(--bars-label-w); flex: none; }
.bar__value { width: var(--bars-value-w); flex: none; text-align: right; }
.bar__track {
  flex: 1;
  height: var(--bars-row-h);
  background: var(--surface-chalk);
  border-radius: var(--bars-radius);
}
/* Приглушённая полоса обязана читаться КАК ПОЛОСА: её длина — это тоже величина, и
   если она сливается с пустой дорожкой, слайд показывает одно значение вместо ряда.
   Отсюда угольный цвет с прозрачностью, а не бледная линия декора. */
.bar__fill { height: 100%; border-radius: var(--bars-radius); background: var(--color-muted); }
.bar__fill--accent { background: var(--decor-accent); }

/* ---- списки: тире стоит СВОИМ объектом слева, а не в строке текста */
.b-list { list-style: none; }
.b-list li { position: relative; padding-left: var(--card-pad); }
.b-list li + li { margin-top: var(--kpi-label-gap); }
.b-list .marker { position: absolute; left: 0; top: 0; width: var(--card-pad);
  color: var(--color-accent); }

/* ---- шаги и поля */
/* Шаги занимают отведённую высоту и расходятся по ней: плотная колонка шагов
   в верхней трети зоны — это не воздух, а брошенный слайд. */
.b-steps { display: flex; flex-direction: column; justify-content: space-between;
  flex: 1 1 auto; row-gap: var(--step-gap); }
/* Номер шага — своя колонка, а не абсолютный ярлык: вынутый из потока номер крупнее
   текста и выпирает за нижнее поле, оставаясь невидимым для высоты строки. */
.b-steps .step { display: flex; align-items: baseline; }
.b-steps .step__n { width: var(--step-num-w); flex: none; color: var(--color-accent);
  font-size: var(--type-h3-size); font-weight: var(--type-h3-weight);
  line-height: var(--type-h3-lh); }
.b-steps .step__t { flex: 1 1 auto; }
/* Служебные поля растягиваются вниз — то же правило, что в старом пути: метка липнет
   к своему тексту, а разные поля разводит свободная высота зоны. */
.b-fields { display: flex; flex-direction: column; justify-content: space-between;
  flex: 1 1 auto; row-gap: var(--field-row-gap); }
.b-fields .field__label { margin-bottom: var(--field-label-gap); }

/* ---- ряд цифр: колонки равной доли, зазор из движка */
/* Ряд цифр переносится: в узкой колонке три числа в строку не живут, а сетка 2x2 —
   законная композиция (так же поступает эталон). Зазор один и тот же по обеим осям. */
.b-kpi_row { display: flex; align-items: flex-start; flex-wrap: wrap;
  gap: var(--gap-kpi-row) var(--kpi-gutter); }
.b-kpi_row .kpi-cell { flex: 0 1 auto; min-width: var(--kpi-min-col); max-width: 100%; }
/* Число НИКОГДА не переносится: «12 992 031» и «₽» на разных строках — это уже не сумма,
   а две строки цифр. Ячейка берёт ширину своего числа, ряд переносится целиком. */
.b-kpi_row .kpi-cell__value { white-space: nowrap; }
.b-kpi_row .kpi-cell__label { margin-top: var(--kpi-label-gap); }

/* ---- полосы */
.b-rule { height: var(--cta-pad-y); background: var(--decor-accent); }
.b-hairline { height: var(--hairline); background: var(--decor-line); align-self: stretch; }

/* ---- кнопка: фигура И надпись одновременно */
.b-cta { display: inline-block; background: var(--decor-accent); color: var(--color-on-accent);
  padding: var(--cta-pad-y) var(--cta-pad-x); border-radius: var(--shot-radius); }

/* ---- медиа-слот: скриншот как УЛИКА (CC-22).
   Он доказывает, что цифры на слайде настоящие, и не претендует на читаемость: важное
   уже вынесено в типографику. Отсюда умеренная ширина (доля холста), мягкая подложка,
   скругление и обязательная подпись. Прежняя погоня за максимальной высотой делала
   ровно обратное — заставляла зрителя щуриться в чужой интерфейс. */
.b-shot { display: flex; flex-direction: column; align-items: flex-start;
  flex: 0 1 auto; max-width: 100%; max-height: 100%; }
/* Витрина: слайд про сам интерфейс — экран становится героем и берёт зону ПЛОТНО.
   Не «ширина 100%»: при широкой зоне и невысоком скриншоте это давало рамку с пустыми
   полями по бокам — картинка в коробке, ровно то, от чего мы уходили. Рамка обнимает
   картинку, растянутую по высоте зоны, и встаёт по центру: пустота работает рамой. */
/* Витрина — единый блок «экран + подпись»: подпись липнет к рамке, а не уезжает к низу
   зоны. Растянутый по высоте блок отрывал её от картинки на две сотни пикселей. */
.b-shot--showcase { align-self: stretch; width: 100%; flex: 0 1 auto; min-height: 0; }
/* Рамка забирает ОСТАТОК высоты, а не всю: подписи нужно место, иначе она наезжает
   на картинку (замер: наезд 746x53 на кульминации). */
.b-shot--showcase .b-shot__frame { width: fit-content; max-width: 100%;
  flex: 1 1 auto; min-height: 0; margin-inline: auto; }
.b-shot--showcase .shot-caption { flex: 0 0 auto; }
.b-shot--showcase .b-shot__frame img { height: 100%; width: auto; max-width: 100%;
  aspect-ratio: auto; }
.b-shot--showcase .shot-caption { align-self: center; }
/* Улика не имеет права вылезти за зону: если высоты не хватает, рамка сжимается вместе
   с картинкой (пропорция держит `aspect-ratio`), а не рисуется своим размером поверх поля.
   Ровно этим слайд 13 живого прогона уехал за нижнее поле на 17 px. */
.b-shot__frame { display: flex; width: var(--shot-evidence-w); max-width: 100%;
  height: auto; max-height: 100%; min-height: 0; padding: var(--shot-pad);
  background: var(--surface-chalk); border-radius: var(--shot-radius); }
/* Подложка контрастна фону: улика лежит НА поверхности, а не растворяется в ней. */
.slide[data-bg="chalk"] .b-shot__frame { background: var(--surface-light); }
.slide[data-bg="dark"] .b-shot__frame { background: var(--surface-dark); }
/* Пропорция живёт на самой картинке: у рамки её нельзя — `aspect-ratio` считается по
   border-box, и padding рамки перекашивает соотношение (тест ловит поля по бокам). */
.b-shot__frame img { display: block; width: 100%; height: auto; max-height: 100%;
  aspect-ratio: var(--media-ar); object-fit: contain; }
.b-shot .shot-caption, .b-shot .callout-value { margin-top: var(--shot-caption-gap);
  align-self: flex-start; }
.b-shot--missing { border: var(--hairline) dashed var(--decor-line);
  padding: var(--card-pad); }

.b-image--cover { flex: 1 1 auto; overflow: hidden; align-self: stretch; }
.b-image--cover img { width: 100%; height: 100%; object-fit: cover; display: block; }

/* ---- декор: подложка-цифра, знак, плита */
.decor-glyph { position: absolute; right: var(--margin); top: var(--margin);
  color: var(--decor-pattern); font-size: var(--type-hero-size);
  font-weight: var(--type-hero-weight); line-height: 1; }
.slide[data-bg="dark"] .decor-glyph { color: var(--surface-chalk); opacity: 0.06; }
.decor-mark { position: absolute; }
.decor-mark--bleed { right: 0; bottom: 0; width: var(--mark-w); }
.decor-mark--corner { right: var(--mark-corner-inset); bottom: var(--mark-corner-inset);
  width: var(--mark-corner-w); }
.decor-plate { position: absolute; top: 0; height: var(--slide-h); width: var(--plate-ratio); }
.decor-plate--left { left: 0; }
.decor-plate--right { right: 0; }
.decor-plate--chalk { background: var(--surface-chalk); }
.decor-plate--dark { background: var(--surface-dark); }

/* ---- разворот: пара слайдов об одном.
   На продолжении кикер не кричит второй раз — он приглушён и отбит чертой связки. */
.slide--continued .b-eyebrow { color: var(--color-muted); position: relative;
  padding-left: var(--card-pad); }
.slide--continued .b-eyebrow::before { content: ""; position: absolute; left: 0;
  top: 50%; width: var(--kpi-label-gap); height: var(--hairline);
  background: var(--color-muted); }

/* ---- служебный слой: знак и номер.
   Знак стоит в рабочей области, поэтому зоны слайда со знаком отступают снизу на его
   высоту с защитным полем. Номер живёт в НИЖНЕМ ПОЛЕ, ниже рабочей зоны: иначе он
   оказывается под последней строкой содержания. */
.chrome-logo { position: absolute; left: var(--margin); bottom: var(--margin);
  height: var(--logo-h); width: auto; }
/* Источник стоит слева в подвале, на одной линии с номером страницы: это выходные
   данные слайда, а не примечание к тексту. Ширину ограничиваем, чтобы длинная строка
   не наехала на номер. */
.chrome-source { position: absolute; left: var(--margin); max-width: 70%;
  bottom: calc((var(--margin) - var(--type-small-size) * var(--type-small-lh)) / 2); }
/* Подпись презентации стоит справа, ПЕРЕД номером страницы: вместе они читаются как
   выходные данные листа. Источник (CC-33) живёт слева — так подвал делится на «чьи
   данные» и «что за документ», и две подписи не спорят за одно место. */
.chrome-deck { position: absolute; right: calc(var(--margin) + var(--deck-title-gap));
  max-width: 45%; text-align: right;
  bottom: calc((var(--margin) - var(--type-small-size) * var(--type-small-lh)) / 2); }
.chrome-page { position: absolute; right: var(--margin);
  bottom: calc((var(--margin) - var(--type-small-size) * var(--type-small-lh)) / 2); }
/* Знак занимает ЛЕВЫЙ нижний угол — 102 px из 1136. Полоса-резерв во всю ширину зоны
   отнимала у слайда 135 px по всей строке: титул и финал переставали складываться вовсе
   (ни одного выжившего кандидата на 30 и 90 вариантов). Резерв стал ВЫЕМКОЙ: блок,
   который реально заходит в угол знака, отступает вправо и обтекает его, остальная
   ширина возвращается содержанию. Какие блоки отступают — решает замер (fit_logo_notch). */
.slide--with-logo .zone > .notch { margin-left: var(--logo-notch); }
'''


_ASSET_CACHE = {}


def asset_uri(name):
    """Ассет служебного слоя как data-URI.

    Знак и логотип вшиваются в страницу, а не тянутся путём: страница собирается во
    временной папке рядом со скриншотами, и относительный путь до ассетов движка оттуда
    не ведёт. Файлы мелкие, это дешевле любой возни с путями.
    """
    if name not in _ASSET_CACHE:
        import base64

        from .brand import ASSETS
        data = base64.b64encode((ASSETS / name).read_bytes()).decode('ascii')
        _ASSET_CACHE[name] = f'data:image/png;base64,{data}'
    return _ASSET_CACHE[name]
