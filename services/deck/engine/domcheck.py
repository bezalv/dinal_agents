#!/usr/bin/env python3
"""
ДИНАЛ · проверки поверх снятой геометрии (CC-21 Ф4).

Старый путь проверял то, что САМ нарисовал: он и рисовал, и мерил одной моделью, поэтому
ошибка модели была невидима. Здесь измеряется то, что реально показал браузер, — включая
перенос русского слова, высоту строки и раскладку flex.

Набор проверок — объединение двух списков:
  - движка (CC-04…CC-13): поля, воздух, доминанта, акценты, коллизии, служебный слой;
  - площадки CC-20: защитное поле знака, пустая нижняя полоса, подгонка медиа-слота,
    номер страницы поверх содержания, разорванное слово.

Оценка кандидатов НЕ дублируется: `Snapshot` отдаёт `sizes` и `boxes` в том же виде,
в каком их отдавал Canvas, и слагаемые из `pipeline/choose.py` считаются как есть.
"""
from collections import namedtuple

from .brand import (
    ACCENT_MASS_MIN, COLLISION_TOLERANCE, GREEN_FAMILY, LOGO_CLEAR, LOGO_H, MARGIN,
    MAX_ACCENTS, MIN_AIR, MIN_DOMINANCE, DOMINANCE_REQUIRED_ABOVE, SLIDE_H, SLIDE_W,
)

Box = namedtuple('Box', 'x y w h bleed kind layer weight group declared')

# Пустая нижняя полоса: слайд, у которого содержание кончается настолько выше рабочего
# поля, читается как оборванный. Порог из площадки CC-20 — там он ловил ровно те слайды,
# которые владелец называл «висящими в верхней трети».
EMPTY_TAIL_MAX = 96.0

# Допуск на выход за поле: как и в старом пути, доли пикселя — не дефект.
BOUNDS_TOLERANCE = 1.0

# Пустые поля внутри медиа-рамки: слот обязан обхватывать картинку, а не держать её
# в коробке. Больше этого — «скриншот болтается», замечание владельца по CC-20.
SHOT_SLACK_MAX = 12.0

_GREEN_HEX = {str(color).upper() for color in GREEN_FAMILY}

# Точка входа слайда и его тело. Точкой входа может быть не только заголовок: на слайде
# с рядом цифр главная — ЦИФРА, и требовать, чтобы её перекрывал заголовок, значит ломать
# законный слайд-доказательство. Кикер (`eyebrow`) — навигация, он мелкий by design.
_HEAD_BLOCKS = ('heading', 'number', 'kpi_row')

# Блоки, где текст — ЧИСЛО: их значение обязано жить на одной строке.
_NUMBER_BLOCKS = ('number', 'kpi_row')
_BODY_BLOCKS = ('text', 'list', 'card', 'steps', 'fields')

# Номер шага — навигация того же рода, что и кикер: он крупный by design и не участвует
# ни в роли точки входа, ни в роли тела. Иначе слайд-обзор с шагами получает «заголовок
# не главнее текста» при сравнении заголовка с номером «1» (поймано живым прогоном).
_NAV_BLOCKS = ('step-num',)

# Блоки, которые делают слайд ЧИТАЛКОЙ: параллельная структура вместо одной мысли.
_READER_BLOCKS = ('steps', 'card', 'fields')


def _rect(node, prefer_ink=True):
    """Прямоугольник узла.

    Для текста ширина берётся по ЧЕРНИЛАМ (реальная строка, а не колонка — иначе короткий
    заголовок «занимает» всю ширину и ложно топит воздух), а вертикаль — по БЛОКУ.
    Клиентские прямоугольники строки живут по метрикам шрифта и выступают за блок на
    пару пикселей вверх: считать по ним границы поля значило бы ловить дефект там,
    где ни одна буква поля не пересекает.
    """
    if node['kind'] == 'image' and node.get('drawn'):
        r = node['drawn']
        return r['x'], r['y'], r['w'], r['h']
    r = node['rect']
    if prefer_ink and node['kind'] == 'text' and node.get('ink'):
        return node['ink']['x'], r['y'], node['ink']['w'], r['h']
    return r['x'], r['y'], r['w'], r['h']


def _overlap(a, b):
    ox = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    oy = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return ox, oy


class Snapshot:
    """Снятый слайд в терминах, которые понимают проверки и оценка движка."""

    def __init__(self, geometry, index=None, total=None, expected_blocks=None):
        self.geometry = geometry
        self.index = index
        self.total = total
        # Типы блоков, которые ОБЯЗАНЫ быть на слайде (из спеки). Снимок сам по себе не
        # знает, чего на слайде не хватает: пропажу видно только в сравнении с заданием.
        self.expected_blocks = list(expected_blocks or [])
        self.nodes = geometry['nodes']
        # Содержание — только слой `content`: декор (подложка-цифра, знак, плита) и
        # служебный слой в проверках содержания не участвуют, иначе бледный знак
        # «съедает» воздух, а номер страницы попадает в иерархию кеглей.
        self.content = [n for n in self.nodes if n.get('layer', 'content') == 'content']
        self.texts = [n for n in self.content if n['kind'] == 'text']
        self.images = [n for n in self.content if n['kind'] == 'image']

        # Кегли текста в px (в геометрию они приходят в пунктах — мире pptx).
        # Служебный слой (номер страницы) в иерархию не входит: это chrome, а не контент.
        self.sizes = [max(r['size'] for r in n['runs']) / 0.75 for n in self.texts]
        # Кегль вместе с типом блока: иерархия — это отношение ЗАГОЛОВКА к ТЕЛУ,
        # а не двух самых крупных надписей подряд.
        self.by_block = [(max(r['size'] for r in n['runs']) / 0.75, n.get('block'))
                         for n in self.texts if n.get('block') not in _NAV_BLOCKS]
        self.boxes = [Box(*_rect(n), False, n['kind'], 'content', 1.0, None, _rect(n, False))
                      for n in self.content if n['kind'] in ('text', 'image')]

    @property
    def missing_blocks(self):
        """Блоки спеки, которых на слайде нет. Пусто — если задание выполнено целиком."""
        from collections import Counter
        drawn = Counter(n.get('block') for n in self.content if n.get('block'))
        # `kpi_row` рисуется несколькими надписями, `steps` — тоже: считаем присутствие,
        # а не количество.
        wanted = Counter(self.expected_blocks)
        return [kind for kind in wanted if not drawn.get(kind)]

    @property
    def accents(self):
        """Акцент-масса: зелёный ТЕКСТ крупного кегля. Мелкий зелёный — язык навигации."""
        count = 0
        for node in self.texts:
            for run in node['runs']:
                if run['color'].upper() in _GREEN_HEX and run['size'] / 0.75 >= ACCENT_MASS_MIN:
                    count += 1
                    break
        return count


def _ink_area(boxes):
    """Площадь чернил без двойного счёта пересечений (объединение прямоугольников)."""
    if not boxes:
        return 0.0
    xs = sorted({b.x for b in boxes} | {b.x + b.w for b in boxes})
    ys = sorted({b.y for b in boxes} | {b.y + b.h for b in boxes})
    area = 0.0
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            if any(b.x <= cx <= b.x + b.w and b.y <= cy <= b.y + b.h for b in boxes):
                area += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
    return area


def issues(snapshot):
    """Все претензии к слайду: жёсткие плюс советы. Для отчёта человеку."""
    return hard_issues(snapshot) + soft_issues(snapshot)


def soft_issues(snapshot):
    """СОВЕТЫ. Это подсказки композиции, а не приговор варианту.

    Отдельный список появился после разбора CC-21в: «пустая нижняя полоса» стояла в общей
    отбраковке, и перебор выбрасывал ЛУЧШИЕ варианты титула — display-заголовок с воздухом
    внизу законен, а выживал единственный плоский, у которого низ занят растянутым мелким
    текстом. Проверка, отбирающая варианты под себя, хуже отсутствия проверки.
    """
    out = []
    boxes = snapshot.boxes
    if not boxes:
        return out

    lowest = max(b.y + b.h for b in boxes)
    # Номер страницы стоит внизу ВСЕГДА — считать его «занятым низом» значит выключить
    # эту проверку навсегда. Низ занимает только знак: он действительно там живёт.
    chrome_low = max((_rect(n)[1] + _rect(n)[3] for n in snapshot.nodes
                      if n.get('chrome') == 'logo'), default=0.0)
    tail = SLIDE_H - MARGIN - max(lowest, chrome_low)
    if tail > EMPTY_TAIL_MAX:
        out.append(f'нижняя полоса пуста на {tail:.0f}px')

    out.extend(_media_issues(snapshot))
    return out


def _zone_has_content(zone, boxes):
    """Стоит ли в зоне хоть что-нибудь. Считаем по ЦЕНТРУ бокса: блок принадлежит зоне,
    в которой лежит его середина, — краем он может задевать соседнюю."""
    for box in boxes:
        cx, cy = box.x + box.w / 2, box.y + box.h / 2
        if (zone['x'] <= cx <= zone['x'] + zone['w']
                and zone['y'] <= cy <= zone['y'] + zone['h']):
            return True
    return False


def hard_issues(snapshot):
    """ЖЁСТКИЕ правила дизайн-кода: нарушил — вариант выбрасывается.

    Тот же список, по которому роняет сборку старый путь (`Canvas.check`), плюс
    служебный слой и разорванное слово.
    """
    out = []
    boxes = snapshot.boxes
    if not boxes:
        return ['на слайде нет содержания']

    # 0. Блоки спеки не имеют права пропадать молча. Инвариант уровня дословности:
    # каждый блок задания либо на слайде, либо сборка называет это ошибкой. Слайд 2
    # колоды CC-24 потерял кикер и заголовок — и все проверки промолчали.
    for kind in snapshot.missing_blocks:
        out.append(f'блок спеки не доехал до слайда: {kind}')

    # 1. Поля слайда
    for box in boxes:
        if (box.x < MARGIN - BOUNDS_TOLERANCE or box.y < MARGIN - BOUNDS_TOLERANCE
                or box.x + box.w > SLIDE_W - MARGIN + BOUNDS_TOLERANCE
                or box.y + box.h > SLIDE_H - MARGIN + BOUNDS_TOLERANCE):
            out.append(f'{box.kind} выходит за рабочее поле '
                       f'({box.x:.0f},{box.y:.0f} {box.w:.0f}x{box.h:.0f})')

    # 1б. Пустая ВЕРХНЯЯ полоса — жёстко, в отличие от нижней. Воздух внизу бывает
    # замыслом, а содержание, начинающееся сильно ниже своей зоны, — почти всегда
    # потерянный блок. Мерим от ЗОНЫ: у раздела она сама начинается с середины слайда,
    # и мерить от рабочего поля значит объявлять дефектом сам архетип.
    top_zones = [z for z in snapshot.geometry.get('zones', [])
                 if z.get('anchor') in (None, 'flex-start', 'normal')]
    if top_zones:
        zone_top = min(z['y'] for z in top_zones)
        head_gap = min(b.y for b in boxes) - zone_top
        if head_gap > EMPTY_TAIL_MAX:
            out.append(f'верхняя полоса пуста на {head_gap:.0f}px')

    # 1в. Пустая ЗОНА архетипа. Раскладка на две колонки, у которой одна колонка пуста,
    # формально безупречна: поля целы, воздуха достаточно, блоки на месте — и при этом
    # содержание съехало в половину слайда, а вторая зияет. Такой вариант обязан
    # проигрывать простому потоку, а не побеждать его (КП «Ханты-Мансийск», слайд сроков).
    for zone in snapshot.geometry.get('zones', []):
        if not _zone_has_content(zone, boxes):
            out.append(f'зона раскладки пуста ({zone["w"]:.0f}x{zone["h"]:.0f} '
                       f'в {zone["x"]:.0f},{zone["y"]:.0f})')

    # 2. Воздух
    fill = _ink_area(boxes) / (SLIDE_W * SLIDE_H)
    if 1 - fill < MIN_AIR:
        out.append(f'воздуха меньше нормы: {1 - fill:.0%} при минимуме {MIN_AIR:.0%}')

    # 3. Иерархия. Две РАЗНЫЕ претензии, и обе нужны.
    #
    # (а) Заголовок обязан быть главнее тела. Сравнение «два самых крупных кегля» этого
    #     не ловит: на плоском титуле h3 (28) против small (17) даёт ровно 2.0 и проходит,
    #     хотя заголовок там размером с текст. Именно так CC-21в получил «0 претензий»
    #     на колоде без единой доминанты.
    # Число засчитывается точкой входа, когда оно И ЕСТЬ высказывание слайда. Но если
    # заголовок БЫЛ В СПЕКЕ и не доехал до слайда, цифра не имеет права его оправдывать:
    # ровно так слайд без заголовка и кикера прошёл все проверки в CC-24.
    lost_heading = 'heading' in snapshot.missing_blocks
    head_kinds = ('heading',) if lost_heading else _HEAD_BLOCKS
    head = max((size for size, kind in snapshot.by_block if kind in head_kinds), default=None)
    if lost_heading and head is None:
        out.append('слайд остался без точки входа: заголовок был в спеке и не доехал')
    body = max((size for size, kind in snapshot.by_block if kind in _BODY_BLOCKS), default=None)
    # Слайд-читалка (шаги, карточки, поля) — это параллельная структура, а не заявление:
    # там держит форма, а не крупная точка входа. Требовать двукратный разрыв на таком
    # слайде — значит ронять законную композицию; ровно это правило движок принял в CC-04
    # порогом DOMINANCE_REQUIRED_ABOVE, и в новом пути оно обязано жить так же.
    reader = any(kind in _READER_BLOCKS for _size, kind in snapshot.by_block)
    if head is not None and head < DOMINANCE_REQUIRED_ABOVE and reader:
        head = None
    if head is not None and body is not None and head / body < MIN_DOMINANCE:
        out.append(f'точка входа не главнее текста: {head:.0f} против {body:.0f} '
                   f'(нужно в {MIN_DOMINANCE:g} раза)')

    # (б) Прежнее правило движка: слайд-заявление с крупной точкой входа обязан держать
    #     разрыв до следующей ступени.
    sizes = sorted(snapshot.sizes, reverse=True)
    if len(sizes) >= 2 and sizes[0] >= DOMINANCE_REQUIRED_ABOVE:
        second = next((s for s in sizes[1:] if s < sizes[0]), None)
        if second and sizes[0] / second < MIN_DOMINANCE:
            out.append(f'нет доминанты: {sizes[0]:.0f} против {second:.0f} '
                       f'(нужно в {MIN_DOMINANCE:g} раза)')

    # 4. Акценты
    if snapshot.accents > MAX_ACCENTS:
        out.append(f'акцентов больше нормы: {snapshot.accents} при максимуме {MAX_ACCENTS}')

    # 5. Наезды содержания друг на друга
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            ox, oy = _overlap((a.x, a.y, a.w, a.h), (b.x, b.y, b.w, b.h))
            if ox > COLLISION_TOLERANCE and oy > COLLISION_TOLERANCE:
                out.append(f'{a.kind} наезжает на {b.kind}: {ox:.0f}x{oy:.0f}px')

    # 6. Защитное поле знака и номер страницы поверх содержания
    out.extend(_chrome_issues(snapshot))

    # 7. Число не переносится. Никогда.
    #
    # «12 992 031 ₽», разорванное на «12 992» и «031 ₽», — это уже не сумма, а две строки
    # цифр. Ловится по факту раскладки: перенос идёт по пробелу, поэтому проверка
    # «слово шире колонки» его не видит — она ищет слишком длинное СЛОВО.
    for node in snapshot.texts:
        if node.get('block') not in _NUMBER_BLOCKS:
            continue
        line = node.get('lineHeight') or 0
        if line and node['rect']['h'] > line * 1.4:
            value = ''.join(r['text'] for r in node['runs']).strip()
            out.append(f'число разорвано переносом: {value[:32]}')

    # 8. Разорванное слово: длинное слово шире своей колонки
    for node in snapshot.texts:
        if node.get('overflow'):
            out.append(f'слово не помещается в колонку: {node["overflow"]}')

    return out


def _chrome_issues(snapshot):
    out = []
    chrome = [n for n in snapshot.nodes if n.get('chrome')]
    if not chrome:
        return out
    logo = next((n for n in chrome if n.get('chrome') == 'logo'), None)
    page = next((n for n in chrome if n.get('chrome') == 'page'), None)

    if logo:
        lx, ly, lw, lh = _rect(logo)
        for box in snapshot.boxes:
            dx = max(lx - (box.x + box.w), box.x - (lx + lw), 0.0)
            dy = max(ly - (box.y + box.h), box.y - (ly + lh), 0.0)
            gap = (dx ** 2 + dy ** 2) ** 0.5
            if gap < LOGO_CLEAR - 0.5:
                out.append(f'{box.kind} ближе защитного поля знака: '
                           f'{gap:.0f}px при норме {LOGO_CLEAR:.0f}px')
                break

    if page:
        pr = _rect(page)
        for node in snapshot.content:
            r = _rect(node, prefer_ink=node['kind'] == 'text')
            ox, oy = _overlap(pr, r)
            if ox > 2 and oy > 2:
                out.append(f'{node["kind"]} лежит под номером страницы')
                break
    return out


def _media_issues(snapshot):
    """Рамка обязана обхватывать картинку: пустые поля внутри — «скриншот в коробке».

    Витрина — исключение: там ширину рамки задаёт зона (слайд ровно про этот экран),
    и поля по бокам — часть приёма, а не небрежность.
    """
    out = []
    for node in snapshot.images:
        if node.get('shot_role') == 'showcase':
            continue
        drawn, rect = node.get('drawn'), node['rect']
        if not drawn:
            continue
        slack_x = (rect['w'] - drawn['w']) / 2
        slack_y = (rect['h'] - drawn['h']) / 2
        if slack_x > SHOT_SLACK_MAX or slack_y > SHOT_SLACK_MAX:
            out.append(f'слот шире картинки: пустые поля {slack_x:.0f}x{slack_y:.0f}px')
    return out
