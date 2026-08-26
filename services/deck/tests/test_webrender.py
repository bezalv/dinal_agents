#!/usr/bin/env python3
"""Грабли конвертера вёрстки в .pptx (CC-21 Ф2).

Каждый тест здесь — не «функция работает», а конкретная ошибка, на которую уже наступали:
в спайке CC-17, в замере CC-18 и на полной колоде CC-20. Дважды пойманная ошибка обязана
быть закрыта тестом, иначе она вернётся третий раз — молча и в чужой презентации.
"""
import sys
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.capture import Capture  # noqa: E402
from engine.css import stylesheet  # noqa: E402
from engine.webrender import BOLD_FROM, build_pptx, face_name  # noqa: E402


def _page(body, extra_css=''):
    return (f'<!doctype html><meta charset="utf-8"><style>{stylesheet(embed_fonts=False)}'
            f'{extra_css}</style><section class="slide" id="s1">{body}</section>')


@pytest.fixture(scope='module')
def browser():
    """Один браузер на весь модуль: его запуск дороже всех тестов вместе взятых."""
    with Capture() as cap:
        yield cap


def geometry(browser, body, extra_css=''):
    browser.open(_page(body, extra_css))
    return browser.geometry('#s1')


def _wide_png(width, height):
    """Картинка как data-URI: страница из `set_content` живёт на about:blank и файлы
    с диска подтянуть не может — тест бы измерял не то, что думает."""
    import base64
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (width, height), 'white').save(buf, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')


def kinds(geo, kind):
    return [n for n in geo['nodes'] if n['kind'] == kind]


# ------------------------------------------------------------------ съёмка геометрии

def test_heading_with_accent_word_survives(browser):
    """Заголовок с акцент-словом — ОДНА надпись из двух run'ов, а не потерянный текст.

    Правило «текстовый лист = элемент без детей» уводило обход в span и выбрасывало
    сам заголовок: в pptx уезжало одно слово «миллионы».
    """
    geo = geometry(browser, '<h1 class="t-h2">Уже теряет <span class="c-accent">миллионы</span>. Тихо.</h1>')
    texts = kinds(geo, 'text')
    assert len(texts) == 1
    assert ''.join(r['text'] for r in texts[0]['runs']) == 'Уже теряет миллионы. Тихо.'
    assert len({r['color'] for r in texts[0]['runs']}) == 2, 'акцент обязан сохранить свой цвет'


def test_absolute_child_becomes_its_own_object(browser):
    """Тире списка стоит на своём месте, а не приклеивается к первому слову.

    Вынутый из потока ребёнок — отдельный объект: в строке он давал «—Единой картины нет».
    """
    geo = geometry(
        browser,
        '<li style="position:relative; padding-left:26px; list-style:none">'
        '<span style="position:absolute; left:0; top:0">—</span>Единой картины нет.</li>')
    texts = kinds(geo, 'text')
    assert len(texts) == 2
    dash = [t for t in texts if t['runs'][0]['text'].strip() == '—'][0]
    body = [t for t in texts if t is not dash][0]
    assert 'Единой' in body['runs'][0]['text'] and '—' not in body['runs'][0]['text']
    assert dash['rect']['x'] < body['rect']['x'], 'тире стоит левее текста'


def test_padding_is_excluded_from_the_text_box(browser):
    """Прямоугольник надписи — за вычетом padding: поля текстбокса в pptx обнулены."""
    geo = geometry(browser, '<div style="padding-left:26px; padding-top:8px">Текст</div>')
    text = kinds(geo, 'text')[0]
    assert text['rect']['x'] == pytest.approx(26, abs=0.5)
    assert text['rect']['y'] == pytest.approx(8, abs=0.5)


def test_element_with_fill_and_text_gives_both_shape_and_text(browser):
    """Кнопка — это фигура И надпись. Снимешь только текст — из выгрузки уедет плашка."""
    geo = geometry(browser, '<span class="cta" style="display:inline-block; background:#72D32C;'
                            ' padding:20px 48px">Разобрать воронку</span>')
    assert kinds(geo, 'shape'), 'заливка кнопки не снята'
    assert kinds(geo, 'text'), 'надпись кнопки не снята'


def test_contain_image_reports_the_drawn_rectangle(browser):
    """У `contain` снимается то, что ВИДНО, а не бокс слота: иначе пропорция соврёт."""
    browser.open(_page(f'<div style="width:300px;height:300px">'
                       f'<img src="{_wide_png(400, 100)}" style="width:100%;height:100%;'
                       f'object-fit:contain"></div>'))
    node = kinds(browser.geometry('#s1'), 'image')[0]
    assert node['drawn'] is not None
    assert node['drawn']['w'] == pytest.approx(300, abs=1)
    assert node['drawn']['h'] == pytest.approx(75, abs=1), 'высота обязана следовать пропорции 4:1'


def test_overflow_hidden_is_reported_as_crop(browser):
    """Фрагмент в окне — это обрезка. Без неё увеличенная картинка заливает пол-слайда."""
    browser.open(_page(f'<div style="width:100px;height:100px;overflow:hidden;position:relative">'
                       f'<img src="{_wide_png(200, 200)}" style="position:absolute;left:-50px;'
                       f'top:-50px;width:200px;height:200px"></div>'))
    node = kinds(browser.geometry('#s1'), 'image')[0]
    assert node['crop'] is not None
    assert node['crop']['left'] == pytest.approx(0.25, abs=0.02)
    assert node['rect']['w'] == pytest.approx(100, abs=1), 'прямоугольник — это окно, не картинка'


def test_ink_rectangle_is_narrower_than_the_column(browser):
    """Чернила короткой строки — её буквы, а не вся колонка: по ним считается воздух."""
    geo = geometry(browser, '<div style="width:800px" class="t-body">Коротко</div>')
    text = kinds(geo, 'text')[0]
    assert text['ink'] is not None
    assert text['ink']['w'] < 300 < text['rect']['w']


# ------------------------------------------------------------------ сборка .pptx

@pytest.fixture(scope='module')
def deck(browser, tmp_path_factory):
    out = tmp_path_factory.mktemp('pptx') / 'deck.pptx'
    browser.open(_page(
        '<div class="frame">'
        '<div class="t-eyebrow c-accent">ГДЕ УТЕКАЮТ ДЕНЬГИ</div>'
        '<h1 class="t-h2 c-strong">Дело не в том, что менеджеры мало <span class="c-accent">продают</span>.</h1>'
        '<span style="display:inline-block;background:#72D32C;padding:20px 48px">Разобрать</span>'
        '</div>'))
    counts = build_pptx([browser.geometry('#s1')], out)
    return out, counts


def test_deck_is_made_of_editable_objects(deck):
    """В файле — автофигуры и надписи, а не картинка слайда."""
    out, counts = deck
    prs = Presentation(str(out))
    shapes = list(list(prs.slides)[0].shapes)
    assert counts['text'] >= 3 and counts['shape'] >= 1
    assert all(sh.shape_type is not None for sh in shapes)
    with_text = [sh for sh in shapes if sh.has_text_frame and sh.text_frame.text.strip()]
    assert len(with_text) >= 3


def test_line_spacing_is_exact_points_not_percent(deck):
    """Межстрочный — точной величиной. Процент в pptx считается от интервала ШРИФТА,
    и заголовок с line-height 1.05 расползался до ~1.3, наезжая на следующий блок."""
    out, _ = deck
    prs = Presentation(str(out))
    for shape in list(prs.slides)[0].shapes:
        if not (shape.has_text_frame and shape.text_frame.text.strip()):
            continue
        pPr = shape.text_frame.paragraphs[0]._p.find(qn('a:pPr'))
        lnSpc = pPr.find(qn('a:lnSpc'))
        assert lnSpc is not None, 'межстрочный не задан вовсе'
        assert lnSpc.find(qn('a:spcPts')) is not None, 'межстрочный задан процентом'
        assert lnSpc.find(qn('a:spcPct')) is None


def test_accent_run_keeps_its_own_face_inside_the_heading(deck):
    """Акцент-слово остаётся run'ом внутри заголовка, а не отдельной надписью."""
    out, _ = deck
    prs = Presentation(str(out))
    headings = [sh for sh in list(prs.slides)[0].shapes
                if sh.has_text_frame and 'менеджеры' in sh.text_frame.text]
    assert headings, 'заголовок не найден'
    runs = headings[0].text_frame.paragraphs[0].runs
    assert len(runs) >= 2
    assert len({str(r.font.color.rgb) for r in runs}) >= 2


def test_font_name_is_survivable_in_product_and_exact_in_qa():
    """В продукт уезжает живучее имя семейства, в QA-рендер — точное начертание.

    Имени «Core Sans M» в системе нет: у этого шрифта каждое начертание — своё семейство.
    Продуктовый файл всё равно ссылается на него — это самое живучее имя у клиента,
    а QA-рендер обязан показывать НАСТОЯЩИЕ начертания, а не подмену.
    """
    light_italic = {'weight': 300, 'italic': True}
    assert face_name(light_italic) == 'Core Sans M'
    assert face_name(light_italic, exact_faces=True) == 'CoreSansM35Light-Italic'
    assert face_name({'weight': 800, 'italic': False}, exact_faces=True) == 'CoreSansM75ExtraBold'


def test_weight_threshold_matches_powerpoint_bold(deck):
    """Жирность считается по весу, а не по «есть ли слово bold в классе»."""
    out, _ = deck
    prs = Presentation(str(out))
    bolds = [r.font.bold for sh in list(prs.slides)[0].shapes if sh.has_text_frame
             for p in sh.text_frame.paragraphs for r in p.runs]
    assert any(bolds) and not all(bolds)
    assert BOLD_FROM == 600


def test_no_block_disappears_between_spec_and_pptx(browser, tmp_path):
    """Сквозной инвариант: каждый блок спеки доезжает до .pptx.

    Слайд 2 колоды CC-24 потерял кикер и заголовок между спекой и файлом — и ни одна
    проверка этого не заметила, а отчёт рапортовал «0 нарушений». Инвариант уровня
    дословности: блок либо на слайде, либо сборка называет это ошибкой.
    """
    from pptx import Presentation

    from engine.html import deck_html
    from pipeline.webbuild import _expected_blocks

    spec = {'slides': [{
        'layout': 'kpi-band', 'bg': 'light', 'blocks': [
            {'type': 'eyebrow', 'text': 'ГДЕ УТЕКАЮТ ДЕНЬГИ', 'slot': 'head', 'gap': 40},
            {'type': 'heading', 'role': 'h3', 'slot': 'head', 'gap': 40,
             'text': 'Дело не в том, что менеджеры мало продают.'},
            {'type': 'text', 'role': 'body', 'slot': 'head',
             'content': 'Дело в том, что потери не видно.'},
            {'type': 'kpi_row', 'slot': 'kpi',
             'items': [{'value': '89,8 млн ₽', 'label': 'потерянных возможностей'},
                       {'value': '13 млн ₽', 'label': 'заморожено в сделках'}]},
            {'type': 'text', 'role': 'body', 'slot': 'foot',
             'content': 'Это выгрузка из реального проекта.'}]}]}

    browser.open(deck_html(spec, embed_fonts=False))
    out = tmp_path / 'deck.pptx'
    build_pptx([browser.geometry('#s1')], out)

    text = ' '.join(' '.join(shape.text_frame.text.split())
                    for slide in Presentation(str(out)).slides
                    for shape in slide.shapes if shape.has_text_frame)
    for expected in ('ГДЕ УТЕКАЮТ ДЕНЬГИ', 'Дело не в том, что менеджеры мало продают.',
                     'Дело в том, что потери не видно.', '89,8', '13', 'выгрузка'):
        assert expected in text, f'блок спеки не доехал до pptx: {expected}'
    assert 'text' in _expected_blocks(spec['slides'][0])


# ------------------------------------------- CC-30 Ф0: страж возможностей конвертера

def test_vector_element_stops_the_build_instead_of_disappearing(browser, tmp_path):
    """SVG на слайде роняет сборку, а не исчезает из .pptx молча.

    Проба CC-28: кольцо и трапеция были видны в браузере, снимок их не заметил, и файл
    получился без них — без ошибки, без предупреждения. Пока в шаблонах вектора нет,
    дефект спит; первый же блок с дугой отдал бы клиенту слайд с дырой вместо графика.
    """
    from engine.webrender import UnsupportedElement, build_pptx

    page = ('<!doctype html><html><head><meta charset="utf-8"></head><body>'
            '<section class="slide" id="s1" style="width:1280px;height:720px;position:relative">'
            '<div style="position:absolute;left:72px;top:72px">Заголовок</div>'
            '<svg width="180" height="180" style="position:absolute;left:72px;top:400px">'
            '<circle cx="90" cy="90" r="70" fill="none" stroke="#72D32C" stroke-width="18"/>'
            '</svg></section></body></html>')
    browser.open(page)
    geometry = browser.deck_geometry()

    unsupported = [n for n in geometry[0]['nodes'] if n['kind'] == 'unsupported']
    assert unsupported and unsupported[0]['tag'] == 'svg', geometry[0]['nodes']

    with pytest.raises(UnsupportedElement, match='svg'):
        build_pptx(geometry, tmp_path / 'deck.pptx')
    assert not (tmp_path / 'deck.pptx').exists(), 'файл не должен появляться с дырой'
