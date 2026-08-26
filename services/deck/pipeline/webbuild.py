#!/usr/bin/env python3
"""
ДИНАЛ · сборка колоды через браузер (CC-21 Ф4).

Порядок один и тот же для любого слайда:
    спека -> кандидаты -> ОДНА страница со всеми вариантами -> съёмка геометрии ->
    отбраковка и оценка -> выбор -> подгонка вертикального ритма по факту -> .pptx

Почему так, а не «нарисовать и проверить»: браузер знает, как русский текст реально ляжет
в колонку, поэтому и отбраковка, и оценка смотрят на настоящую раскладку, а не на её
оценку через Pillow. Кандидаты одного слайда снимаются ОДНИМ проходом — страница держит
их все сразу, и стоимость перебора равна стоимости одной съёмки.

Ритм подгоняется ПОСЛЕ выбора и по фактическим высотам: интервалы, назначенные формой,
считались по прежней модели замера, и в браузере тот же слайд заканчивается выше — низ
слайда оставался пустым (то самое «висит в верхней трети»).
"""
import copy

from engine.capture import Capture
from engine.domcheck import EMPTY_TAIL_MAX, Snapshot, hard_issues, issues, soft_issues
from engine.html import deck_html, group_blocks
from engine.webrender import build_pptx
from pipeline.archetype import Shape, apply_archetype
from pipeline.choose import candidates, score_measured
from pipeline.form import GAP_MAX_STRETCH, GAP_TIGHT

# Ниже этого остатка вертикаль не трогаем: слайд и так заполнен, а лишний воздух
# в интервалах превратит связный стек в решето.
STRETCH_MIN_LEFTOVER = 24.0

# Цена одного совета в оценке варианта. Небольшая намеренно: совет должен склонять выбор
# между сопоставимыми вариантами, а не перебивать иерархию — ровно на этом обжёгся CC-21в.
SOFT_PENALTY = 0.05

# Разнообразие — свойство КОЛОДЫ, а не слайда. Перебор оценивает слайды поодиночке, и на
# похожем материале argmax раз за разом даёт ту же раскладку: колода читается однолико.
# Память о предыдущих слайдах стоит дёшево (жадный выбор с историей) и лечит ровно это.
MAX_ARCHETYPE_RUN = 3      # столько одинаковых раскладок подряд — предел (правило CC-12)
REPEAT_PENALTY = 0.08      # штраф кандидату, повторяющему архетип двух предыдущих слайдов


def _page(slides, photos_dir, as_position=None, missing=None, title=None):
    return deck_html({'slides': slides, 'title': title} if title else {'slides': slides},
                     photos_dir=photos_dir, as_position=as_position, missing=missing)


def _keep_motif(base, variant, index, total):
    """Вернуть варианту МОТИВ архетипа, посчитанный по решению формы.

    Перебор меняет ступени кегля — и тем самым ломает признаки, по которым движок узнаёт
    смысл слайда. Пример живой: «02» на слайде-разделе считается навигационным номером,
    только если он набран ступенью `hero`/`display`; вариант с `h1` перестаёт быть
    разделом, и цифра-подложка исчезает вместе с мотивом. Но раздел — это свойство
    СОДЕРЖАНИЯ, а не выбранного кегля: перебор выбирает величины, смысл остаётся за формой.
    """
    layout_name = variant.get('layout')
    if not layout_name:
        return variant
    shape = Shape(base, index, total)
    motif = apply_archetype(base, layout_name, shape).get('params')
    nav = shape.nav_number
    if not motif and not nav:
        return variant
    variant = copy.deepcopy(variant)
    if motif:
        variant['params'] = {**motif, **(variant.get('params') or {})}
    if nav:
        # Ступень навигационного номера — тоже часть мотива раздела, а не свободная
        # величина: перебор ставил «01» кеглем подписи, и раздел переставал читаться
        # как раздел, хотя подложка была на месте.
        base_role = next((b.get('role') for b in base.get('blocks', [])
                          if b.get('type') in ('heading', 'number')
                          and (b.get('text') or '').strip() == nav), None)
        if base_role:
            for block in variant.get('blocks', []):
                if (block.get('type') in ('heading', 'number')
                        and (block.get('text') or '').strip() == nav):
                    block['role'] = base_role
    return variant


def _form_signature(slide):
    """Решение формы по слайду: какие ступени назначил движок."""
    return tuple((b.get('type'), b.get('role')) for b in slide.get('blocks', []))


def _run_length(history):
    """Сколько последних слайдов подряд имеют один и тот же архетип."""
    if not history:
        return 0, None
    last = history[-1]
    run = 0
    for name in reversed(history):
        if name != last:
            break
        run += 1
    return run, last


def choose_slide(cap, slide, index, total, photos_dir, history=None):
    """Лучший вариант слайда по измерению в браузере.

    Возвращает (вариант, оценка, разбивка). Если не выжил ни один — исходный слайд и None:
    это честный сигнал «контента больше, чем помещается», и его надо показывать, а не
    заминать ремонтом.

    Отбраковка — ТОЛЬКО жёсткие правила дизайн-кода. Советы (пустая нижняя полоса, слот
    шире картинки) в фильтр не входят: с ними перебор выбрасывал крупные заголовки и
    оставлял единственный плоский вариант — колода теряла всю иерархию (CC-21в).

    При равной оценке побеждает решение ФОРМЫ: ступени назначает движок по замеру и
    бюджету слайда, и перебор существует, чтобы улучшить это решение, а не заменить
    его случайным из числа равных.
    """
    variants = candidates(slide, index, total)
    if not variants:
        return slide, None, None
    variants = [_keep_motif(slide, v, index, total) for v in variants]

    # Кандидаты рисуются в позиции РЕАЛЬНОГО слайда: служебный слой (знак на первом и
    # последнем) обязан быть тем же, иначе отбраковка проверяет не то, что поедет в колоду.
    cap.open(_page(variants, photos_dir, as_position=(index, total)), base_dir=photos_dir)
    geometries = cap.deck_geometry()

    form_choice = _form_signature(slide)
    run, last_archetype = _run_length(history or [])
    best = None
    for variant, geometry in zip(variants, geometries):
        snapshot = Snapshot(geometry, index, total, _expected_blocks(variant))
        if hard_issues(snapshot):
            continue                     # не влез, наехал, вылез — вариант выбрасывается
        archetype = variant.get('layout')
        # Жёсткий предел серии: четвёртая одинаковая раскладка подряд — уже не ритм,
        # а монотонность. Правило движка из CC-12, восстановленное в новом пути.
        if run >= MAX_ARCHETYPE_RUN and archetype == last_archetype:
            continue
        total_score, parts = score_measured(variant, snapshot)
        # Совет — не приговор, но и не пустой звук: за него снимается доля балла.
        total_score -= SOFT_PENALTY * len(soft_issues(snapshot))
        # Мягкий штраф за повтор: он склоняет выбор между сопоставимыми вариантами и
        # НЕ может продавить негодный — жёсткие фильтры отработали выше.
        if (history or [])[-2:].count(archetype) == 2:
            total_score -= REPEAT_PENALTY
        like_form = _form_signature(variant) == form_choice
        key = (round(total_score, 4), like_form)
        if best is None or key > best[3]:
            best = (variant, total_score, parts, key)
    return (best[0], best[1], best[2]) if best else (slide, None, None)


# Ступени крупного числа сверху вниз. Контракт композитора знает только `hero` и `display`
# (крупная цифра — это его смысловое решение), но ДВИЖОК вправе опустить её ниже, если
# иначе сумма не влезает: число, не помещающееся в колонку, — брак вёрстки, а не акцент.
NUMBER_STEPS = ('hero', 'display', 'h1', 'h2')


def fit_logo_notch(cap, slides, photos_dir, total):
    """Отодвинуть вправо блоки, которые реально заходят в угол знака.

    Знак стоит в левом нижнем углу и занимает 102 px из 1136. Полоса-резерв во всю ширину
    зоны отнимала у титула и финала 135 px по всей строке — и слайд переставал складываться
    вовсе. Выемка отнимает место только там, где знак действительно есть; остальная ширина
    остаётся содержанию.

    Какие блоки задеть — решает ЗАМЕР, а не догадка: пересечение с прямоугольником знака,
    расширенным на защитное поле.
    """
    from engine.brand import LOGO_CLEAR

    cap.open(_page(slides, photos_dir), base_dir=photos_dir)
    hits = cap.evaluate('''(clear) => {
      const out = []
      document.querySelectorAll('.slide--with-logo').forEach((slide) => {
        const sr = slide.getBoundingClientRect()
        const logo = slide.querySelector('.chrome-logo')
        if (!logo) return
        const lr = logo.getBoundingClientRect()
        const guard = { left: lr.left - clear, top: lr.top - clear,
                        right: lr.right + clear, bottom: lr.bottom + clear }
        slide.querySelectorAll('.zone').forEach((zone) => {
          const slot = [...zone.classList].find((c) => c.startsWith('zone--')).slice(6)
          ;[...zone.children].forEach((el, i) => {
            const r = el.getBoundingClientRect()
            const overlaps = r.right > guard.left && r.left < guard.right
              && r.bottom > guard.top && r.top < guard.bottom
            if (overlaps) out.push([[...document.querySelectorAll('.slide')]
              .indexOf(slide), slot, i])
          })
        })
      })
      return out
    }''', LOGO_CLEAR)

    changed = False
    for slide_i, slot, block_i in hits:
        slide = slides[slide_i]
        marks = slide.setdefault('_notch', [])
        if [slot, block_i] not in marks:
            marks.append([slot, block_i])
            changed = True
    return changed


def fit_number_steps(cap, slides, photos_dir):
    """Понизить ступень крупного числа там, где оно не влезло в свою колонку.

    Ступень назначает форма по ширине рабочей области, а живёт число в узкой зоне
    архетипа: «12 992 031 ₽» на ступени display требует 570 px при колонке в 511.
    """
    changed = False
    for _ in range(len(NUMBER_STEPS)):
        # Недостающие фото собираем на ФИНАЛЬНОЙ странице: на страницах-кандидатах один
        # и тот же файл считался бы потерянным столько раз, сколько вариантов перебрано.
        missing = []
        cap.open(_page(slides, photos_dir, missing=missing),
                 base_dir=photos_dir)
        wide = cap.evaluate('''() => {
          const out = []
          document.querySelectorAll('.slide').forEach((slide, i) => {
            slide.querySelectorAll('[data-block="number"]').forEach((el, j) => {
              const lh = parseFloat(getComputedStyle(el).lineHeight) || 0
              const tall = lh > 0 && el.getBoundingClientRect().height > lh * 1.4
              if (tall || el.scrollWidth > el.clientWidth + 1) out.push([i, j])
            })
          })
          return out
        }''')
        if not wide:
            break
        for slide_i, block_j in wide:
            numbers = [b for b in slides[slide_i].get('blocks', [])
                       if b.get('type') == 'number']
            if block_j >= len(numbers):
                continue
            block = numbers[block_j]
            current = block.get('role') or NUMBER_STEPS[0]
            nxt = NUMBER_STEPS.index(current) + 1 if current in NUMBER_STEPS else len(NUMBER_STEPS)
            if nxt < len(NUMBER_STEPS):
                block['role'] = NUMBER_STEPS[nxt]
                changed = True
    return changed


def fit_kpi_steps(cap, slides, photos_dir):
    """Понизить ступень цифры там, где она не влезла в СВОЮ ячейку.

    Движок подбирает ступень по ширине зоны — он не знает ни про перенос ряда, ни про
    фактическую ширину ячейки после переноса. В узкой колонке «12 992 031 ₽» кеглем 88
    рвётся на три строки: число, у которого «₽» уехало на другую строку, — не число.
    """
    from engine.layout import KPI_ROLES

    changed = False
    for _ in range(len(KPI_ROLES)):
        # Недостающие фото собираем на ФИНАЛЬНОЙ странице: на страницах-кандидатах один
        # и тот же файл считался бы потерянным столько раз, сколько вариантов перебрано.
        missing = []
        cap.open(_page(slides, photos_dir, missing=missing),
                 base_dir=photos_dir)
        overflowing = cap.evaluate('''() => {
          const out = []
          document.querySelectorAll('.slide').forEach((slide, i) => {
            slide.querySelectorAll('.b-kpi_row').forEach((row, j) => {
              // Число, разорванное на две строки, — не число: «₽» уезжает от суммы.
              // Ловим именно перенос, а не переполнение: текст переносится по словам,
              // и scrollWidth при этом равен clientWidth — переполнения «нет».
              const bad = [...row.querySelectorAll('.kpi-cell__value')].some((el) => {
                const lh = parseFloat(getComputedStyle(el).lineHeight) || 0
                return lh > 0 && el.getBoundingClientRect().height > lh * 1.4
              })
              if (bad) out.push([i, j])
            })
          })
          return out
        }''')
        if not overflowing:
            break
        for slide_i, row_j in overflowing:
            slide = slides[slide_i]
            rows = [b for b in slide.get('blocks', []) if b.get('type') == 'kpi_row']
            if row_j >= len(rows):
                continue
            block = rows[row_j]
            current = block.get('_kpi_role') or KPI_ROLES[0]
            nxt = KPI_ROLES.index(current) + 1 if current in KPI_ROLES else len(KPI_ROLES)
            if nxt < len(KPI_ROLES):
                block['_kpi_role'] = KPI_ROLES[nxt]
                changed = True
    return changed


def fit_rhythm(cap, slides, photos_dir):
    """Раздать фактический остаток высоты в интервалы между блоками.

    Интервалы приходят из формы, но считались они по оценке замера; браузер укладывает
    тот же текст иначе. Здесь остаток меряется на реальной раскладке — по зоне, а не
    по слайду целиком: у двухзонного архетипа своя свободная высота у каждой стороны.
    """
    cap.open(_page(slides, photos_dir), base_dir=photos_dir)
    leftovers = cap.evaluate('''() => {
      const out = []
      for (const slide of document.querySelectorAll('.slide')) {
        const zones = {}
        for (const zone of slide.querySelectorAll('.zone')) {
          const zs = getComputedStyle(zone)
          // Доступная высота — БЕЗ полей зоны: снизу зарезервировано место под знак,
          // и раздать этот резерв в интервалы значит вытолкнуть последний блок на знак
          // (ровно «лого на кнопке», которое мы уже ловили в спайке).
          const avail = zone.getBoundingClientRect().height
            - parseFloat(zs.paddingTop) - parseFloat(zs.paddingBottom)
          const kids = [...zone.children]
          if (kids.length < 2) continue
          // Медиа считается по ЖЕЛАЕМОЙ высоте, а не по сжатой. Иначе порядок такой:
          // рамка сжалась -> остаток ушёл в интервалы -> рамка осталась сжатой, и
          // скриншот-доказательство выглядит маркой на конверте.
          let used = 0, deficit = 0
          for (const el of kids) {
            const r = el.getBoundingClientRect()
            used += r.height
            const shot = el.classList.contains('b-shot') ? el : el.querySelector('.b-shot')
            if (shot) {
              const basis = parseFloat(getComputedStyle(shot).flexBasis) || 0
              const caption = shot.querySelector('.shot-caption, .callout-value')
              const want = basis + (caption ? caption.getBoundingClientRect().height : 0)
              deficit += Math.max(0, want - r.height)
            }
          }
          const slot = [...zone.classList].find((c) => c.startsWith('zone--'))
          zones[slot.slice(6)] = { free: avail - used - deficit, gaps: kids.length - 1 }
        }
        out.push(zones)
      }
      return out
    }''')

    tuned = []
    for slide, zones in zip(slides, leftovers):
        slide = copy.deepcopy(slide)
        _slots, grouped = group_blocks(slide)
        for slot, info in zones.items():
            in_slot = grouped.get(slot, [])
            if len(in_slot) < 2 or info['gaps'] <= 0:
                continue
            current = sum(b.get('gap', 0) for b in in_slot[:-1])
            leftover = info['free'] - current
            if leftover > STRETCH_MIN_LEFTOVER:
                add = min(GAP_MAX_STRETCH, leftover / info['gaps'])
                for block in in_slot[:-1]:
                    block['gap'] = round(block.get('gap', 0) + add, 1)
                # Потолок растяжки существует, чтобы связный стек не превратился в решето.
                # Но если после него внизу всё равно остаётся дыра, блокам честнее
                # разойтись по зоне: «шапка сверху, вывод снизу» — это композиция,
                # а пустая нижняя треть — брак, за который колоду и ругали.
                if leftover - add * info['gaps'] > EMPTY_TAIL_MAX:
                    slide.setdefault('_spread', []).append(slot)
            elif leftover < 0 and current > 0:
                # Ритм, назначенный формой, считался по прежней модели замера и без
                # резерва под знак: в браузере тот же стек выходит за зону и упирается
                # в служебный слой. Сжимаем интервалы пропорционально, но не теснее
                # минимального ритма — иначе блоки слипнутся в одну массу.
                floor = GAP_TIGHT * info['gaps']
                target = max(current + leftover, floor)
                scale = target / current
                for block in in_slot[:-1]:
                    block['gap'] = round(max(GAP_TIGHT, block.get('gap', 0) * scale), 1)
        tuned.append(slide)
    return tuned


def _tuned_rhythm(cap, slides, photos_dir, total):
    """Подогнать вертикальный ритм — но НЕ ценой уже проверенной раскладки.

    Подгонка улучшает заполнение слайда, а не получает право его ломать: если после неё
    у слайда появилось нарушение, которого не было, этому слайду возвращаются прежние
    интервалы. Ровно этим финал живого прогона CC-23в выехал на защитное поле знака —
    вариант проходил отбраковку, а на колоду приезжал растянутым.
    """
    import copy as _copy

    before = _snapshot_issues(cap, slides, photos_dir, total)
    tuned = fit_rhythm(cap, slides, photos_dir)
    after = _snapshot_issues(cap, tuned, photos_dir, total)

    fixed = []
    for i, (old, new) in enumerate(zip(slides, tuned)):
        broke = len(after[i]) > len(before[i])
        fixed.append(_copy.deepcopy(old) if broke else new)
    return fixed


def _expected_blocks(slide):
    """Типы блоков, которые обязаны оказаться на слайде. Пустой блок ничего не рисует."""
    kinds = []
    for block in slide.get('blocks', []):
        kind = block.get('type')
        if kind in ('rule', 'hairline'):
            continue                      # декор без текста — его рисует фигура, не надпись
        kinds.append(kind)
    return kinds


def _snapshot_issues(cap, slides, photos_dir, total):
    cap.open(_page(slides, photos_dir), base_dir=photos_dir)
    return [hard_issues(Snapshot(geometry, i, total, _expected_blocks(slides[i - 1])))
            for i, geometry in enumerate(cap.deck_geometry(), 1)]


def render_deck(spec, out_pptx, photos_dir='.', choose=True, exact_faces=False,
                screenshots_dir=None, prepare=True):
    """Спека -> .pptx через браузер. Возвращает отчёт для гейтов и для человека.

    Подготовка (числа -> форма -> архетипы) идёт ВСЕГДА и первой. Это не «шаг для сырой
    спеки»: форма — это решения движка (ступени кегля, ритм интервалов, ритм фонов), а
    архетипы — мотивы слайдов. Пропустив её, новый путь рисовал сырую геометрию: белый
    финал вместо тёмного, разделы без подложки, типовые кегли (CC-21в). Шаги идемпотентны,
    поэтому вызов безопасен и для уже подготовленной спеки.
    """
    if prepare:
        from pipeline.build import prepare_spec
        spec = prepare_spec(spec, photos_dir=photos_dir)
    slides = [copy.deepcopy(s) for s in spec['slides']]
    total = len(slides)
    report = {'slides': total, 'chosen': 0, 'issues': {}, 'scores': {}}

    # Пропорции скриншотов нужны и выбору архетипа, и правилам ролей: без этого
    # `media_aspect` молча равен None, и панорамный пруф остаётся в боковой зоне.
    from engine.layout import set_photos_dir
    set_photos_dir(photos_dir)

    with Capture() as cap:
        if choose:
            picked, history = [], []
            for i, slide in enumerate(slides, 1):
                variant, value, parts = choose_slide(cap, slide, i, total, photos_dir,
                                                     history=history)
                picked.append(variant)
                history.append(variant.get('layout'))
                if value is not None:
                    report['chosen'] += 1
                    report['scores'][i] = round(value, 3)
            slides = picked

        fit_logo_notch(cap, slides, photos_dir, total)
        fit_kpi_steps(cap, slides, photos_dir)
        fit_number_steps(cap, slides, photos_dir)
        slides = _tuned_rhythm(cap, slides, photos_dir, total)

        # Недостающие фото собираем на ФИНАЛЬНОЙ странице: на страницах-кандидатах один
        # и тот же файл считался бы потерянным столько раз, сколько вариантов перебрано.
        missing = []
        cap.open(_page(slides, photos_dir, missing=missing, title=spec.get('title')),
                 base_dir=photos_dir)
        geometries = cap.deck_geometry()
        for i, geometry in enumerate(geometries, 1):
            snapshot = Snapshot(geometry, i, total, _expected_blocks(slides[i - 1]))
            # В отчёте нарушения и советы РАЗДЕЛЕНЫ. Смешать их — значит снова получить
            # красивое «0 претензий», за которым не видно, что именно проверено.
            hard = hard_issues(snapshot)
            soft = soft_issues(snapshot)
            if hard:
                report['issues'][i] = hard
            if soft:
                report.setdefault('advice', {})[i] = soft
        if screenshots_dir is not None:
            from pathlib import Path
            out_dir = Path(screenshots_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            for i, slide_id in enumerate(cap.slide_ids(), 1):
                cap.screenshot(f'#{slide_id}', out_dir / f'slide-{i:02d}.png')

    report['objects'] = build_pptx(geometries, out_pptx, photos_dir=photos_dir,
                                   exact_faces=exact_faces)
    report['spec'] = {'slides': slides}
    # Дедупликация: один файл может стоять на нескольких слайдах, а сотруднику важно имя,
    # которое не нашлось, а не сколько раз оно не нашлось.
    report['missing_photos'] = sorted(set(missing))
    return report
