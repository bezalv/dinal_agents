#!/usr/bin/env python3
"""
ДИНАЛ · снятая геометрия -> редактируемый .pptx (CC-21 Ф2).

Ни одного растрового слайда: фигуры уходят автофигурами, текст — надписями с отдельными
run'ами (акцент-слово сохраняет своё начертание и цвет внутри заголовка), картинки —
изображениями. То, что в PowerPoint можно двигать и править, — это и есть продукт.

Грабли, оплаченные спайком и CC-20 (каждая закрыта тестом):
  - МЕЖСТРОЧНЫЙ задаётся точной величиной в пунктах. В pptx кратность считается от
    «одинарного» интервала шрифта (~1.2 кегля), а в CSS line-height — от кегля: 105%
    превращались в ~130%, и строки заголовка расползались на соседний блок.
  - ОБРЕЗКА картинки живёт свойством самой картинки (srcRect), а не окном. Доли кропа
    считаются от ОТОБРАЖАЕМОГО размера; подставишь размер окна — получишь отрицательные
    srcRect, и картинка не нарисуется вовсе.
  - ШРИФТ: в продукт уезжает живучее имя семейства, для QA-рендера — точные имена
    начертаний. У Core Sans M каждое начертание — ОТДЕЛЬНОЕ семейство, и имени
    «Core Sans M» в системе нет вообще: LibreOffice подставит чужой шрифт молча.
  - ПРОЗРАЧНОСТЬ CSS в pptx не уезжает. Приглушённый знак — отдельный ассет, а не opacity.
"""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

from .brand import FONT, SLIDE_H, SLIDE_W, px, pt
from .css import CSS_WEIGHT

# Точные имена семейств по весам — те же, что у QA-рендера старого пути.
_EXACT_FACES = {
    300: 'CoreSansM35Light',
    400: 'CoreSansM45Regular',
    500: 'CoreSansM55Medium',
    700: 'CoreSansM65Bold',
    800: 'CoreSansM75ExtraBold',
}
_EXACT_ITALIC = {300: 'CoreSansM35Light-Italic'}

_ALIGN = {'left': PP_ALIGN.LEFT, 'center': PP_ALIGN.CENTER, 'right': PP_ALIGN.RIGHT,
          'justify': PP_ALIGN.JUSTIFY}

# Вес, с которого PowerPoint считает начертание жирным.
BOLD_FROM = 600


def face_name(run, exact_faces=False):
    """Имя шрифта для run'а: живучее в продукт, точное — в QA-рендер."""
    if not exact_faces:
        return FONT
    weight = run.get('weight', 400)
    if run.get('italic') and weight in _EXACT_ITALIC:
        return _EXACT_ITALIC[weight]
    return _EXACT_FACES.get(weight, _EXACT_FACES[400])


def _rgb(hex_value):
    return RGBColor.from_string(hex_value)


def _set_exact_line_spacing(paragraph, points):
    """Межстрочный ТОЧНОЙ величиной (spcPts), а не процентом от интервала шрифта."""
    pPr = paragraph._p.get_or_add_pPr()
    for existing in pPr.findall(qn('a:lnSpc')):
        pPr.remove(existing)
    ln = pPr.makeelement(qn('a:lnSpc'), {})
    spc = pPr.makeelement(qn('a:spcPts'), {'val': str(int(round(points * 100)))})
    ln.append(spc)
    pPr.insert(0, ln)


def _add_text(slide, node, exact_faces):
    box = slide.shapes.add_textbox(px(node['rect']['x']), px(node['rect']['y']),
                                   px(node['rect']['w']), px(node['rect']['h']))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    para = tf.paragraphs[0]
    para.alignment = _ALIGN.get(node.get('align'), PP_ALIGN.LEFT)
    _set_exact_line_spacing(para, node['lineHeight'] * 0.75)
    upper = node.get('transform') == 'uppercase'
    for item in node['runs']:
        run = para.add_run()
        run.text = item['text'].upper() if upper else item['text']
        font = run.font
        font.name = face_name(item, exact_faces)
        font.size = Pt(item['size'])
        font.bold = item['weight'] >= BOLD_FROM
        font.italic = bool(item.get('italic'))
        font.color.rgb = _rgb(item['color'])
        rPr = run._r.get_or_add_rPr()
        if node.get('tracking'):
            rPr.set('spc', str(int(round(node['tracking'] * 0.75 * 100))))
        rPr.set('kern', '1200')
    return box


def _add_shape(slide, node):
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if node.get('radius') else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(kind, px(node['rect']['x']), px(node['rect']['y']),
                                   px(node['rect']['w']), px(node['rect']['h']))
    shape.shadow.inherit = False
    if node.get('fill'):
        shape.fill.solid()
        shape.fill.fore_color.rgb = _rgb(node['fill']['hex'])
    else:
        shape.fill.background()
    line = node.get('line')
    if line:
        shape.line.color.rgb = _rgb(line['hex'])
        shape.line.width = pt(line['width'])
    else:
        shape.line.fill.background()
    if node.get('radius'):
        # Скругление в pptx — доля от МЕНЬШЕЙ стороны, а не пиксели.
        short = min(node['rect']['w'], node['rect']['h'])
        if short:
            shape.adjustments[0] = min(0.5, node['radius'] / short)
    return shape


def _set_crop(picture, crop):
    """Обрезка картинки в долях — тем же способом, каким её понимает PowerPoint."""
    fill = picture._element.blipFill
    srcRect = fill.find(qn('a:srcRect'))
    if srcRect is None:
        srcRect = fill.makeelement(qn('a:srcRect'), {})
        fill.insert(1, srcRect)
    for side in ('left', 'top', 'right', 'bottom'):
        value = int(round(crop.get(side, 0) * 100000))
        if value:
            srcRect.set({'left': 'l', 'top': 't', 'right': 'r', 'bottom': 'b'}[side], str(value))


def _add_image(slide, node, photos_dir):
    src = node.get('src') or ''
    if src.startswith('data:'):
        # Знак и логотип вшиты в страницу как data-URI (у них нет пути рядом со
        # скриншотами). В pptx они уезжают из памяти — файл на диске для этого не нужен.
        import base64
        import io
        source = io.BytesIO(base64.b64decode(src.split(',', 1)[1]))
    else:
        path = Path(src)
        if not path.is_absolute():
            path = Path(photos_dir) / src
        if not path.exists():
            return None
        source = str(path)
    # `contain` рисует картинку меньше слота — в pptx кладём то, что ВИДНО, иначе
    # изображение растянется на всю рамку и пропорция чужого интерфейса соврёт.
    place = node.get('drawn') or node['rect']
    picture = slide.shapes.add_picture(source, px(place['x']), px(place['y']),
                                       px(place['w']), px(place['h']))
    if node.get('crop'):
        _set_crop(picture, node['crop'])
    return picture


class UnsupportedElement(Exception):
    """В разметке есть то, что конвертер не вынесет в .pptx."""


def guard_supported(slides_geometry):
    """Упасть, если на слайдах есть элементы, которых конвертер не умеет.

    Конвертер выносит текст, картинку и прямоугольник — больше ничего. Всё остальное
    браузер рисует, а .pptx получается без этого: на пробе CC-28 кольцо и трапеция
    исчезли из файла без единого предупреждения. Пока в шаблонах нет вектора, дефект
    спит; первый же блок с дугой отдал бы клиенту слайд с дырой вместо графика.

    Поэтому молчание запрещено: сборка падает и называет слайд и элемент. Расширение
    конвертера (SVG -> нативные фигуры pptx) — отдельное решение, страж его не ждёт.
    """
    found = []
    for index, geometry in enumerate(slides_geometry, 1):
        for node in geometry.get('nodes', []):
            if node.get('kind') == 'unsupported':
                rect = node['rect']
                found.append(f"слайд {index}: элемент <{node.get('tag')}> "
                             f"{rect['w']:.0f}x{rect['h']:.0f} в {rect['x']:.0f},{rect['y']:.0f}")
    if found:
        raise UnsupportedElement(
            "конвертер вынесет только текст, картинку и прямоугольник — остальное"
            " пропало бы из .pptx молча:" + chr(10) + chr(10).join(found))


def build_pptx(slides_geometry, out_path, photos_dir='.', exact_faces=False):
    """Геометрия колоды -> .pptx. Возвращает счётчик объектов для отчёта и проверок."""
    guard_supported(slides_geometry)
    prs = Presentation()
    prs.slide_width = Emu(int(SLIDE_W * 9525))
    prs.slide_height = Emu(int(SLIDE_H * 9525))
    blank = prs.slide_layouts[6]

    counts = {'shape': 0, 'text': 0, 'image': 0, 'runs': 0, 'skipped_images': 0}
    for geometry in slides_geometry:
        slide = prs.slides.add_slide(blank)
        for node in geometry['nodes']:
            if node['kind'] == 'shape':
                _add_shape(slide, node)
                counts['shape'] += 1
            elif node['kind'] == 'image':
                if _add_image(slide, node, photos_dir) is None:
                    counts['skipped_images'] += 1
                else:
                    counts['image'] += 1
            elif node['kind'] == 'text':
                _add_text(slide, node, exact_faces)
                counts['text'] += 1
                counts['runs'] += len(node['runs'])

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return counts
