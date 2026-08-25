#!/usr/bin/env python3
"""Сквозные свойства нового пути рендера (CC-21 Ф3–Ф4).

Проверяется не «функция вернула словарь», а то, ради чего затевался переезд:
раскладка живёт в ОДНОМ реестре с движком, дословность цела, служебный слой не
конфликтует с содержанием, а претензии считаются по РЕАЛЬНОЙ раскладке браузера.
"""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine import layout  # noqa: E402
from engine.capture import Capture  # noqa: E402
from engine.css import tokens  # noqa: E402
from engine.domcheck import Snapshot, hard_issues, issues, soft_issues  # noqa: E402
from engine.html import LAYOUT_CSS, deck_html, group_blocks  # noqa: E402


def _spec(*slides):
    return {'slides': list(slides)}


SIMPLE = _spec({
    'archetype': 'flow', 'background': 'light',
    'blocks': [
        {'type': 'eyebrow', 'text': 'ГДЕ УТЕКАЮТ ДЕНЬГИ', 'gap': 16},
        {'type': 'heading', 'role': 'h2', 'text': 'Дело не в том, что менеджеры мало продают.',
         'accent': 'мало продают', 'gap': 40},
        {'type': 'text', 'role': 'body', 'content': 'Дело в том, что потери не видно.'},
    ],
})


@pytest.fixture(scope='module')
def browser():
    with Capture() as cap:
        yield cap


def _shot(browser, spec, index=1):
    browser.open(deck_html(spec, embed_fonts=False))
    return Snapshot(browser.geometry(f'#s{index}'), index, len(spec['slides']))


# ------------------------------------------------------------------ раскладка из реестра

def test_zone_geometry_is_asked_from_the_engine(browser):
    """Зоны берутся у движка вместе с параметрами архетипа, а не из статичных правил.

    `split` с ratio 40 и с ratio 50 обязаны отличаться: геометрию считает
    `layout.resolve_zones`, который знает и про ratio, и про сторону.
    """
    widths = []
    for ratio in (40, 50):
        spec = _spec({'layout': 'split', 'bg': 'light', 'params': {'ratio': ratio},
                      'blocks': [{'type': 'heading', 'role': 'h2', 'text': 'Заголовок'},
                                 {'type': 'text', 'role': 'body', 'content': 'Текст',
                                  'slot': 'aside'}]})
        browser.open(deck_html(spec, embed_fonts=False))
        widths.append(browser.evaluate(
            '() => document.querySelector(".zone--main").getBoundingClientRect().width'))
    assert widths[0] != widths[1], 'параметры архетипа не доехали до раскладки'
    zones = layout.resolve_zones({'layout': 'split', 'params': {'ratio': 40}, 'blocks': []})
    assert abs(widths[0] - zones['main'].w) < 1


def test_engine_decisions_reach_the_page(browser):
    """Решения движка едут в разметку: фон из `bg`, архетип из `layout`, знак из `mark`.

    Ровно здесь новый путь терял всю форму: шаблон читал собственные имена полей
    (`background`, `archetype`), которых в живой спеке нет, и каждый слайд рисовался
    белым потоком без мотива (CC-21в).
    """
    spec = _spec({'layout': 'backdrop-number', 'bg': 'dark', 'mark': 'corner',
                  'params': {'glyph': '03'},
                  'blocks': [{'type': 'heading', 'role': 'h1', 'text': 'Тонус'},
                             {'type': 'text', 'role': 'lead', 'content': 'Учить менеджеров.'}]})
    html = deck_html(spec, embed_fonts=False)
    assert 'data-bg="dark"' in html, 'фон, назначенный формой, не доехал'
    assert 'data-archetype="backdrop-number"' in html, 'архетип не доехал'
    assert 'decor-glyph' in html and 'decor-mark' in html, 'декор архетипа не доехал'


def test_layout_rules_have_no_literal_values():
    """В правилах раскладки нет ни цветов, ни размеров — только переменные движка."""
    assert not re.search(r'#[0-9A-Fa-f]{3,8}\b', LAYOUT_CSS)
    assert not re.search(r'(?<![\w-])\d+(\.\d+)?(px|pt|em|rem)\b', LAYOUT_CSS)
    declared = set(tokens()['root']) | set(tokens()['dark'])
    used = set(re.findall(r'var\((--[a-z0-9-]+)', LAYOUT_CSS))
    # `--plate-ratio` и `--media-*` приходят инлайном из спеки, их в токенах нет.
    inline = {'--plate-ratio', '--media-ar', '--media-h'}
    assert used - inline <= declared, sorted(used - inline - declared)


# ------------------------------------------------------------------ смысл не теряется

def test_every_word_of_the_author_reaches_the_page(browser):
    """Дословность: текст спеки уезжает в разметку целиком и без правок."""
    shot = _shot(browser, SIMPLE)
    # Run'ы одной надписи склеиваются БЕЗ разделителя: это одна строка, разбитая
    # по начертаниям. Вставишь пробел — проверка начнёт врать про собственный текст.
    page_text = ' '.join(''.join(r['text'] for r in n['runs']) for n in shot.texts)
    for expected in ('ГДЕ УТЕКАЮТ ДЕНЬГИ', 'Дело не в том, что менеджеры мало продают.',
                     'Дело в том, что потери не видно.'):
        assert expected.lower() in page_text.lower(), expected


def test_accent_word_keeps_its_face_and_stays_inside_the_heading(browser):
    """Акцент-слово — начертание ВНУТРИ заголовка: отдельной надписью оно рвёт строку."""
    shot = _shot(browser, SIMPLE)
    heading = [n for n in shot.texts if 'менеджеры' in ''.join(r['text'] for r in n['runs'])]
    assert len(heading) == 1
    runs = heading[0]['runs']
    assert len(runs) >= 2
    accent = [r for r in runs if r['italic']]
    assert accent and accent[0]['weight'] == 300, 'акцент обязан быть Light Italic'
    assert accent[0]['color'] != runs[0]['color']


def test_decor_and_chrome_are_not_counted_as_content(browser):
    """Бледный знак и номер страницы не считаются содержанием.

    Иначе декор «съедает» воздух, а номер страницы попадает в иерархию кеглей и
    ломает проверку доминанты.
    """
    spec = _spec({
        'archetype': 'backdrop-number', 'background': 'dark',
        'params': {'glyph': '03', 'mark': 'corner'},
        'blocks': [{'type': 'heading', 'role': 'h1', 'text': 'Тонус'},
                   {'type': 'text', 'role': 'lead', 'content': 'Учить менеджеров.'}],
    })
    shot = _shot(browser, spec)
    layers = {n.get('layer') for n in shot.nodes}
    assert 'backdrop' in layers and 'chrome' in layers
    assert all(n.get('layer') == 'content' for n in shot.content)
    assert '03' not in ' '.join(r['text'] for n in shot.texts for r in n['runs'])


# ------------------------------------------------------------------ проверки формы

def test_clean_slide_has_no_claims(browser):
    assert issues(_shot(browser, SIMPLE)) == []


def test_content_over_the_field_is_caught(browser):
    """Стена текста, вылезшая за поле, обязана называться дефектом, а не молча срезаться."""
    spec = _spec({
        'archetype': 'flow', 'background': 'light',
        'blocks': [{'type': 'text', 'role': 'lead', 'content': ['Очень длинный текст. ' * 60]}],
    })
    problems = issues(_shot(browser, spec))
    assert any('поле' in p or 'воздух' in p for p in problems), problems


def test_word_wider_than_its_column_is_caught(browser):
    """«Робот-звониль»: слово шире колонки — дефект набора, который глаз видит сразу."""
    spec = _spec({
        'archetype': 'flow', 'background': 'light',
        'blocks': [{'type': 'heading', 'role': 'hero', 'text': 'Робот-звонильщик',
                    'col': 0, 'span': 3}],
    })
    problems = issues(_shot(browser, spec))
    assert any('не помещается' in p for p in problems), problems


def test_logo_clearance_is_enforced_by_the_layout(browser):
    """Место под знак резервирует раскладка — «лого на кнопке» повториться не может."""
    spec = _spec({
        'archetype': 'flow', 'background': 'light',
        'blocks': [{'type': 'heading', 'role': 'h2', 'text': 'Хотите, чтобы так было у вас?',
                    'gap': 40},
                   {'type': 'cta', 'text': 'Разобрать вашу воронку'}],
    })
    shot = _shot(browser, spec)
    assert not [p for p in issues(shot) if 'знак' in p], issues(shot)


def test_media_slot_hugs_the_picture(browser, tmp_path):
    """Рамка обхватывает скриншот: пустых полей внутри неё быть не должно."""
    from PIL import Image
    Image.new('RGB', (1600, 500), 'white').save(tmp_path / 'wide.png')
    spec = _spec({
        'archetype': 'board', 'background': 'light',
        'blocks': [{'type': 'heading', 'role': 'h2', 'text': 'Дашборд', 'slot': 'head'},
                   {'type': 'shot', 'source': 'wide.png', 'slot': 'media'}],
    })
    browser.open(deck_html(spec, photos_dir=str(tmp_path), embed_fonts=False), base_dir=tmp_path)
    shot = Snapshot(browser.geometry('#s1'), 1, 1)
    assert not [p for p in issues(shot) if 'слот шире' in p]
    image = shot.images[0]
    assert image['drawn'] is not None
    slack = (image['rect']['w'] - image['drawn']['w']) / 2
    assert slack <= 12, f'по бокам картинки {slack:.0f}px пустоты'


# ------------------------------------------------------- уроки разбора CC-21в

def test_flat_slide_is_rejected(browser):
    """Слайд, где заголовок размером с текст, обязан падать.

    Именно этот случай проверки пропускали: сравнение «двух самых крупных кеглей» на
    паре h3 (28) + small (17) даёт ровно 2.0 и проходит, хотя точки входа на слайде нет.
    Отчёт «0 претензий» по такой колоде и был главным дефектом CC-21.
    """
    flat = _spec({'layout': 'flow', 'bg': 'light', 'blocks': [
        {'type': 'eyebrow', 'text': 'ДИНАЛ · ДЛЯ СОБСТВЕННИКОВ БИЗНЕСА', 'gap': 16},
        {'type': 'heading', 'role': 'h3', 'text': 'Ваш отдел продаж уже теряет миллионы.',
         'gap': 60},
        {'type': 'text', 'role': 'small', 'content': 'Четыре инструмента.'}]})
    problems = hard_issues(_shot(browser, flat))
    assert any('точка входа' in p for p in problems), problems


def test_number_counts_as_the_entry_point(browser):
    """На слайде-доказательстве точка входа — ЦИФРА, и заголовок ей не обязан быть равным.

    Обратная сторона того же правила: требовать «заголовок вдвое крупнее тела» на слайде
    с рядом цифр значит ронять законную композицию.
    """
    proof = _spec({'layout': 'flow', 'bg': 'light', 'blocks': [
        {'type': 'heading', 'role': 'h3', 'text': 'Каждый третий отказ на деле не отказ.',
         'gap': 40},
        {'type': 'kpi_row', 'items': [
            {'value': '108 сделок', 'label': 'закрыты преждевременно'},
            {'value': '106 сделок', 'label': 'менеджер бросил'}], 'gap': 40},
        {'type': 'text', 'role': 'body', 'content': 'Клиент был готов. Не дожали.'}]})
    assert not [p for p in hard_issues(_shot(browser, proof)) if 'точка входа' in p]


def test_advice_never_rejects_a_variant(browser):
    """Совет не выбрасывает вариант из перебора.

    Титул с крупным заголовком и воздухом внизу — законная композиция. Пока «пустая
    нижняя полоса» стояла в общей отбраковке, перебор выкидывал ВСЕ крупные варианты
    и оставлял единственный плоский: проверка отбирала кандидатов под себя.
    """
    filler = {'layout': 'flow', 'bg': 'light',
              'blocks': [{'type': 'heading', 'role': 'h2', 'text': 'Соседний слайд'}]}
    title = {'layout': 'flow', 'bg': 'light',
             'blocks': [{'type': 'heading', 'role': 'display',
                         'text': 'Хотите, чтобы так было у вас?'}]}
    # Середина колоды: на первом и последнем слайде низ занимает знак, и «пустой низ»
    # там не срабатывает by design.
    shot = _shot(browser, _spec(filler, title, filler), index=2)
    assert soft_issues(shot), 'фикстура бессмысленна: низ обязан быть пустым'
    assert hard_issues(shot) == [], hard_issues(shot)


# ------------------------------------------------------- разворот и роли скрина (CC-23)

def test_pair_of_slides_reads_as_a_spread(browser):
    """Разрезанный надвое раздел читается как пара, а не как два случайных соседа.

    Признак пары — общий кикер: на продолжении он приглушён и отбит чертой связки,
    вместо того чтобы во второй раз кричать то же название раздела.
    """
    from engine.html import _spread_flags
    pair = _spec(
        {'layout': 'flow', 'bg': 'light', 'blocks': [
            {'type': 'eyebrow', 'text': '01 · ДАШБОРДЫ CRM', 'gap': 16},
            {'type': 'heading', 'role': 'h2', 'text': 'Вы узнаёте о провале плана поздно.'}]},
        {'layout': 'flow', 'bg': 'light', 'blocks': [
            {'type': 'eyebrow', 'text': '01 · ДАШБОРДЫ CRM', 'gap': 16},
            {'type': 'heading', 'role': 'h2', 'text': 'Живая панель показывает план и прогноз.'}]})
    assert _spread_flags(pair['slides']) == [False, True]
    # Считаем только разметку: в стилях класс тоже упоминается, и его вхождения не в счёт.
    markup = deck_html(pair, embed_fonts=False).split('</style>', 1)[1]
    assert markup.count('slide--continued') == 1


def test_showcase_takes_the_whole_zone(browser, tmp_path):
    """У скриншота две роли: улика при цифре и витрина — когда слайд ровно про интерфейс."""
    from PIL import Image
    Image.new('RGB', (1600, 900), 'white').save(tmp_path / 'panel.png')
    widths = {}
    for role in ('evidence', 'showcase'):
        spec = _spec({'layout': 'board', 'bg': 'light', 'blocks': [
            {'type': 'heading', 'role': 'h2', 'text': 'Панель', 'slot': 'head'},
            {'type': 'shot', 'source': 'panel.png', 'role': role, 'slot': 'media',
             'caption': 'Дашборд продаж'}]})
        browser.open(deck_html(spec, photos_dir=str(tmp_path), embed_fonts=False),
                     base_dir=tmp_path)
        widths[role] = browser.evaluate(
            '() => document.querySelector(".b-shot__frame").getBoundingClientRect().width')
    # Витрина ограничена высотой зоны, поэтому «во всю ширину» — не всегда буквально.
    # Требование содержательное: она заметно крупнее улики и обнимает картинку без полей.
    assert widths['showcase'] > widths['evidence'] * 1.1, widths


def test_shot_role_survives_the_form_step():
    """Форма снимает ступени кегля, но роль скриншота — не ступень: она обязана дожить.

    Оба поля называются `role`, и на этом мы уже обожглись: витрина превращалась
    в улику по дороге через форму.
    """
    from pipeline.form import strip_form_fields
    spec = {'slides': [{'blocks': [
        {'type': 'shot', 'source': 'a.png', 'role': 'showcase'},
        {'type': 'text', 'role': 'lead', 'content': 'текст'}]}]}
    stripped, _counter = strip_form_fields(spec)
    blocks = stripped['slides'][0]['blocks']
    assert blocks[0].get('role') == 'showcase', 'роль скриншота снята формой'
    assert 'role' not in blocks[1], 'ступень кегля обязана сниматься'


def test_number_broken_by_a_line_wrap_is_rejected(browser):
    """Число, разорванное переносом, — дефект, а не мелочь оформления.

    «12 992 031 ₽» переносится по обычному пробелу между разрядами: проверка «слово шире
    колонки» этого не видит (слово-то короткое), и на лист CC-23 сумма уехала двумя
    строками. Ловим по факту раскладки — высотой блока против высоты строки.
    """
    spec = _spec({'layout': 'flow', 'bg': 'light', 'blocks': [
        {'type': 'number', 'role': 'display', 'text': '12 992 031 ₽',
         'col': 0, 'span': 4}]})
    problems = hard_issues(_shot(browser, spec))
    assert any('число разорвано' in p for p in problems), problems


def test_number_bound_by_thin_spaces_survives(browser):
    """С неразрывными шпациями между разрядами то же число живёт одной строкой."""
    from pipeline.numfmt import format_number_text
    spec = _spec({'layout': 'flow', 'bg': 'light', 'blocks': [
        {'type': 'number', 'role': 'display', 'text': format_number_text('12 992 031 ₽'),
         'col': 0, 'span': 6}]})
    assert not [p for p in hard_issues(_shot(browser, spec)) if 'число разорвано' in p]


# ------------------------------------------------- уроки разбора CC-24б

def test_number_does_not_excuse_a_missing_heading(browser):
    """Цифра — точка входа только там, где заголовка нет вовсе.

    На слайде-доказательстве число И ЕСТЬ высказывание. Но если заголовок в спеке был
    и потерялся по дороге, число не имеет права его оправдывать: ровно так слайд без
    заголовка и кикера прошёл все проверки в CC-24.
    """
    # Слайд БЕЗ заголовка, но спека его требовала: ровно то состояние, в котором колода
    # CC-24 доехала до владельца.
    spec = _spec({'layout': 'flow', 'bg': 'light', 'blocks': [
        {'type': 'kpi_row', 'items': [{'value': '108 сделок', 'label': 'закрыты рано'},
                                      {'value': '214 сделок', 'label': 'ушли к конкуренту'}],
         'gap': 40},
        {'type': 'text', 'role': 'body', 'content': 'Клиент был готов. Не дожали.'}]})
    browser.open(deck_html(spec, embed_fonts=False))
    from engine.domcheck import Snapshot as _S
    shot = _S(browser.geometry('#s1'), 1, 1, ['eyebrow', 'heading', 'kpi_row', 'text'])
    problems = hard_issues(shot)
    assert any('не доехал' in p for p in problems), problems
    assert any('без точки входа' in p for p in problems), problems


def test_empty_top_band_is_caught():
    """Содержание, начинающееся сильно ниже своей зоны, — дефект: обычно так выглядит
    потерянный заголовок. Мерим от ЗОНЫ: у раздела она сама начинается с середины слайда.

    Снимок собран руками — браузер такую раскладку больше не производит (блоки в зоне
    не сжимаются), а правило проверять всё равно нужно.
    """
    geometry = {
        'width': 1280, 'height': 720,
        'zones': [{'x': 72, 'y': 72, 'w': 1136, 'h': 576, 'anchor': 'flex-start'}],
        'nodes': [{
            'kind': 'text', 'layer': 'content', 'block': 'kpi_row',
            'rect': {'x': 72, 'y': 320, 'w': 400, 'h': 58},
            'ink': {'x': 72, 'y': 320, 'w': 380, 'h': 58},
            'lineHeight': 58,
            'runs': [{'text': '89,8 млн ₽', 'size': 43.5, 'color': '111C24',
                      'weight': 800, 'italic': False}],
        }],
    }
    problems = hard_issues(Snapshot(geometry, 2, 3, ['kpi_row']))
    assert any('верхняя полоса' in p for p in problems), problems




# ------------------------------------------- CC-27: перебор меряет то, что выбирает

def test_candidates_on_one_page_are_distinguishable():
    """Каждый вариант обязан иметь свой id в DOM.

    Страница перебора рисует варианты «в одной позиции колоды» (as_position), и id
    слайда собирался из НОМЕРА позиции — то есть у всех вариантов был один и тот же.
    Геометрия снимается по id, поэтому все варианты возвращали геометрию ПЕРВОГО:
    отбраковка и оценка сравнивали вариант сам с собой, а колода получала случайного
    победителя. Нашлось при разборе колоды КП (слайд сроков уехал в половину холста).
    """
    slides = [
        {"bg": "light", "layout": "flow", "blocks": [
            {"type": "heading", "role": "h2", "text": "Один"}]},
        {"bg": "light", "layout": "split", "params": {"ratio": 40}, "blocks": [
            {"type": "heading", "role": "h2", "text": "Два"}]},
    ]
    html = deck_html({"slides": slides}, embed_fonts=False, as_position=(7, 12))
    ids = re.findall(r'<section class="slide[^"]*" id="([^"]+)"', html)
    assert len(set(ids)) == len(slides), f"варианты неразличимы по id: {ids}"
    # Позиция в колоде при этом у всех одна — ради неё as_position и существует.
    assert html.count("07 / 12") == len(slides)


def test_empty_zone_is_a_hard_claim(browser):
    """Раскладка на две колонки с одной пустой колонкой — брак, а не вариант.

    Формально такой слайд безупречен: поля целы, воздух есть, блоки на месте. Фактически
    содержание съехало в половину холста (КП «Ханты-Мансийск», слайд со сроками).
    """
    slide = {"bg": "light", "layout": "split", "params": {"ratio": 40}, "blocks": [
        {"type": "steps", "items": [{"num": str(i), "text": f"Шаг номер {i}"}
                                    for i in range(1, 5)]},
    ]}
    claims = hard_issues(_shot(browser, {"slides": [slide]}))
    assert any("зона раскладки пуста" in c for c in claims), claims


def test_candidates_are_measured_each_by_itself(browser):
    """Снятая геометрия РАЗНЫХ кандидатов обязана различаться.

    Самый дорогой из известных нам дефектов: страница перебора рисует варианты «в одной
    позиции колоды», id слайда собирался из номера позиции — и все варианты возвращали
    геометрию первого. Отбраковка и оценка при этом честно работали: они сравнивали
    вариант сам с собой. Дефект прожил четыре задачи (CC-23в … CC-27) и не ловился ничем:
    колода собиралась, проверки молчали, победитель был случайным.

    Тест дешёвый и держит весь класс: если снимок кандидатов снова начнёт сливаться,
    он падает здесь, а не через месяц на листе у владельца.
    """
    variants = [
        {"bg": "light", "layout": "flow", "blocks": [
            {"type": "heading", "role": "h3", "text": "Заголовок потоком"},
            {"type": "text", "role": "body", "content": "Абзац под ним."}]},
        {"bg": "light", "layout": "split", "params": {"ratio": 40}, "blocks": [
            {"type": "heading", "role": "hero", "text": "Заголовок колонкой"},
            {"type": "text", "role": "lead", "content": "Абзац сбоку."}]},
        {"bg": "dark", "layout": "flow", "blocks": [
            {"type": "number", "role": "display", "text": "1 132 269 ₽"}]},
    ]
    # Именно страница ПЕРЕБОРА: все варианты стоят «в одной позиции колоды». Без
    # as_position id раздавались бы по порядку, и тест не проверял бы того случая,
    # ради которого написан.
    browser.open(deck_html({"slides": variants}, embed_fonts=False, as_position=(7, 12)),
                 base_dir=None)
    ids = browser.slide_ids()
    assert len(set(ids)) == len(variants), f"варианты неразличимы по id: {ids}"

    snapshots = [Snapshot(g, 1, 1) for g in browser.deck_geometry()]
    fingerprints = [
        (tuple(sorted(round(size) for size in snap.sizes)),
         tuple(sorted((round(b.x), round(b.y), round(b.w)) for b in snap.boxes)))
        for snap in snapshots
    ]
    assert len(set(fingerprints)) == len(variants), (
        "кандидаты сняты одинаково — геометрия берётся не у своего варианта")
