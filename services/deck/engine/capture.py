#!/usr/bin/env python3
"""
ДИНАЛ · съёмка геометрии слайда из браузера (CC-21 Ф2).

Наружу уходит НЕ картинка, а описание объектов: прямоугольники, начертания, цвета, куски
текста. Из него собирается редактируемый .pptx — именно поэтому браузер здесь не «рендерер
картинок», а измеритель: он знает, как русский текст реально ляжет в колонку, чего движок
раньше добивался оценкой через Pillow.

Что снимается (и почему именно так — каждый пункт оплачен ошибкой в спайке):
  - ЛИСТ ТЕКСТА — элемент, несущий собственный текстовый узел. Правило «нет детей» неверно:
    заголовок с акцент-словом имеет ребёнка-span, и заголовок терялся целиком.
  - ВЫНУТЫЙ ИЗ ПОТОКА ребёнок (тире списка, цветная черта) — отдельный объект, а не run:
    в строке он приезжает вплотную к тексту или пропадает совсем.
  - ЗАЛИВКА снимается и с текстового элемента: кнопка — это фигура И надпись. Иначе из
    выгрузки уезжает вся плашка.
  - PADDING вычитается из прямоугольника надписи: поля текстбокса в pptx мы обнуляем, и
    текст, снятый вместе с padding, приезжает левее — под собственное тире.
  - ОБРЕЗКА: картинка, торчащая из родителя с overflow:hidden, — это кроп, а не размер.
    В pptx нет «окна просмотра», обрезка живёт свойством самой картинки.
"""
import json
from pathlib import Path

_JS = r"""
(slideSelector) => {
  const root = document.querySelector(slideSelector)
  const base = root.getBoundingClientRect()
  const px = (v) => Math.round(v * 100) / 100
  const rectOf = (el) => {
    const r = el.getBoundingClientRect()
    return { x: px(r.x - base.x), y: px(r.y - base.y), w: px(r.width), h: px(r.height) }
  }

  // Цвет через canvas: браузер сам приводит любой формат к rgb()/rgba().
  const probe = document.createElement('canvas').getContext('2d')
  const toHex = (c) => {
    probe.fillStyle = c
    const v = probe.fillStyle
    if (v.startsWith('#')) return { hex: v.slice(1).toUpperCase(), alpha: 1 }
    const m = v.match(/rgba?\(([^)]+)\)/)
    if (!m) return { hex: '000000', alpha: 1 }
    const parts = m[1].split(',').map((s) => parseFloat(s))
    const hex = parts.slice(0, 3)
      .map((n) => Math.round(n).toString(16).padStart(2, '0')).join('').toUpperCase()
    return { hex, alpha: parts.length > 3 ? parts[3] : 1 }
  }

  const hasOwnText = (el) =>
    [...el.childNodes].some((n) => n.nodeType === 3 && (n.textContent || '').trim())
  const isTextLeaf = (el) =>
    hasOwnText(el) || (el.children.length === 0 && (el.textContent || '').trim().length > 0)

  const nodes = []

  // Слой узла: содержание проверяется, декор и служебный слой — нет. Композитор про
  // слои не знает и объявить их не может: класс ставит шаблон, а не модель.
  // Тип блока спеки, которому принадлежит узел: проверке иерархии нужно отличать
  // заголовок от подписи, а не сравнивать два самых крупных кегля подряд.
  const blockOf = (el) => {
    const host = el.closest('[data-block]')
    return host ? host.getAttribute('data-block') : null
  }

  const layerOf = (el) => {
    if (el === root) return { layer: 'surface', chrome: null }   // заливка самого слайда
    const host = el.closest('.decor-glyph, .decor-mark, .decor-plate, .chrome-logo, .chrome-page, .chrome-source, .chrome-deck')
    if (!host) return { layer: 'content', chrome: null }
    if (host.classList.contains('chrome-logo')) return { layer: 'chrome', chrome: 'logo' }
    if (host.classList.contains('chrome-page')) return { layer: 'chrome', chrome: 'page' }
    // Источник данных — выходные данные слайда, а не его содержание: он живёт в подвале
    // рядом с номером страницы и проверками полей меряться не должен (CC-33).
    if (host.classList.contains('chrome-source')) return { layer: 'chrome', chrome: 'source' }
    // Подпись презентации — тоже выходные данные листа, а не его содержание (CC-36).
    if (host.classList.contains('chrome-deck')) return { layer: 'chrome', chrome: 'deck' }
    if (host.classList.contains('decor-plate')) return { layer: 'surface', chrome: null }
    return { layer: 'backdrop', chrome: null }
  }

  // Теги, которые рисуют собой, а не заливкой прямоугольника: конвертер их не умеет.
  const UNSUPPORTED_TAGS = new Set(['SVG', 'CANVAS', 'VIDEO', 'IFRAME', 'OBJECT', 'EMBED'])

  const walk = (el) => {
    const style = getComputedStyle(el)
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return
    const rect = rectOf(el)
    if (rect.w <= 0 || rect.h <= 0) return

    // Конвертер выносит в .pptx ровно три вещи: текст, картинку и прямоугольник. Всё
    // остальное браузер нарисует, снимок не заметит, а .pptx получится без этого — молча
    // (CC-28: контрольные кольцо и трапеция исчезли из файла без единого слова). Помечаем
    // такие элементы здесь, у самого источника: дальше сборка на них падает.
    // tagName у SVG-элементов приходит в нижнем регистре (это XML, а не HTML), поэтому
    // сравнение регистронезависимое — иначе страж пропускает ровно то, ради чего написан.
    if (UNSUPPORTED_TAGS.has(el.tagName.toUpperCase())) {
      nodes.push({ kind: 'unsupported', tag: el.tagName.toLowerCase(), rect,
                   ...layerOf(el), block: blockOf(el) })
      return
    }

    if (el.tagName === 'IMG') {
      const parent = el.parentElement
      const ps = parent ? getComputedStyle(parent) : null
      let crop = null
      if (ps && ps.overflow === 'hidden') {
        const pr = parent.getBoundingClientRect()
        const ir = el.getBoundingClientRect()
        if (ir.width > pr.width + 1 || ir.height > pr.height + 1) {
          crop = {
            left: Math.max(0, (pr.x - ir.x) / ir.width),
            right: Math.max(0, (ir.right - pr.right) / ir.width),
            top: Math.max(0, (pr.y - ir.y) / ir.height),
            bottom: Math.max(0, (ir.bottom - pr.bottom) / ir.height),
          }
          rect.x = px(pr.x - base.x); rect.y = px(pr.y - base.y)
          rect.w = px(pr.width); rect.h = px(pr.height)
        }
      }
      // Реальный прямоугольник ОТРИСОВАННОЙ картинки при object-fit: contain.
      // Слот шире картинки -> в pptx нужно вставлять не бокс, а то, что видно.
      let drawn = null
      if (!crop && style.objectFit === 'contain' && el.naturalWidth && el.naturalHeight) {
        const ratio = el.naturalWidth / el.naturalHeight
        const h = Math.min(rect.h, rect.w / ratio)
        const w = h * ratio
        drawn = { x: px(rect.x + (rect.w - w) / 2), y: px(rect.y + (rect.h - h) / 2),
                  w: px(w), h: px(h) }
      }
      const shotHost = el.closest('.b-shot')
      nodes.push({ kind: 'image', rect, drawn, crop, ...layerOf(el), block: blockOf(el),
                   shot_role: shotHost && shotHost.classList.contains('b-shot--showcase')
                     ? 'showcase' : (shotHost ? 'evidence' : null),
                   src: el.getAttribute('src'), objectFit: style.objectFit })
      return
    }

    const bg = toHex(style.backgroundColor)
    const borderW = parseFloat(style.borderTopWidth) || 0
    const hasFill = bg.alpha > 0.01 && el !== document.body
    if (hasFill || borderW > 0) {
      nodes.push({
        kind: 'shape', rect, ...layerOf(el), block: blockOf(el),
        fill: hasFill ? bg : null,
        line: borderW > 0 ? { ...toHex(style.borderTopColor), width: borderW } : null,
        radius: parseFloat(style.borderTopLeftRadius) || 0,
      })
    }

    if (isTextLeaf(el)) {
      const detached = []
      const runs = []
      for (const child of el.childNodes) {
        if (child.nodeType === 1) {
          const cs = getComputedStyle(child)
          if (cs.position === 'absolute' || cs.position === 'fixed') { detached.push(child); continue }
        }
        const text = child.textContent || ''
        if (!text.trim()) continue
        const s = child.nodeType === 1 ? getComputedStyle(child) : style
        runs.push({
          text,
          color: toHex(s.color).hex,
          font: s.fontFamily.split(',')[0].replace(/["']/g, '').trim(),
          size: parseFloat(s.fontSize) * 0.75,             // px -> pt
          weight: parseInt(s.fontWeight, 10) || 400,
          italic: s.fontStyle === 'italic',
        })
      }
      if (runs.length) {
        const pad = (side) => parseFloat(style['padding' + side]) || 0
        nodes.push({
          kind: 'text', ...layerOf(el), block: blockOf(el),
          // Слово шире своей колонки — настоящий дефект набора: браузер отдаёт его
          // переполнением, а глазами это «Робот-звониль» с обрезанным хвостом.
          overflow: el.scrollWidth > el.clientWidth + 1
            ? (el.textContent || '').trim().split(/\s+/)
                .reduce((a, b) => (b.length > a.length ? b : a), '')
            : null,
          rect: { x: px(rect.x + pad('Left')), y: px(rect.y + pad('Top')),
                  w: px(rect.w - pad('Left') - pad('Right')),
                  h: px(rect.h - pad('Top') - pad('Bottom')) },
          runs,
          align: style.textAlign === 'start' ? 'left' : style.textAlign,
          lineHeight: parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.2,
          fontSize: parseFloat(style.fontSize),
          tracking: style.letterSpacing === 'normal' ? 0 : parseFloat(style.letterSpacing),
          transform: style.textTransform,
          // Прямоугольник ЧЕРНИЛ (объединение строк) — по нему считается воздух и
          // ищутся наложения: короткая строка в широкой колонке занимает свои буквы,
          // а не всю колонку.
          ink: (() => {
            const boxes = []
            for (const n of el.childNodes) {
              if (n.nodeType !== 3 || !(n.textContent || '').trim()) continue
              const range = document.createRange()
              range.selectNodeContents(n)
              boxes.push(...range.getClientRects())
            }
            if (!boxes.length) return null
            const x = Math.min(...boxes.map((b) => b.left)), r = Math.max(...boxes.map((b) => b.right))
            const y = Math.min(...boxes.map((b) => b.top)), b2 = Math.max(...boxes.map((b) => b.bottom))
            return { x: px(x - base.x), y: px(y - base.y), w: px(r - x), h: px(b2 - y) }
          })(),
        })
      }
      for (const child of detached) walk(child)
      return
    }

    for (const child of el.children) walk(child)
  }

  walk(root)

  // Зоны архетипа — рамка ожиданий для проверок: «пусто сверху» имеет смысл только
  // относительно ЗОНЫ. У раздела зона начинается с середины слайда, и мерить его
  // пустоту от рабочего поля значит объявлять дефектом сам архетип.
  const zones = [...root.querySelectorAll('.zone')].map((zone) => {
    const r = rectOf(zone)
    return { ...r, anchor: getComputedStyle(zone).justifyContent }
  })
  return { width: px(base.width), height: px(base.height), nodes, zones }
}
"""


class Capture:
    """Открытый браузер: один на колоду, а не на слайд.

    Запуск Chromium стоит около секунды — на слайд это была бы минута на колоду.
    """

    def __init__(self, headless=True):
        self._headless = headless
        # Временные страницы, написанные рядом с картинками: убираются при закрытии.
        self._page_files = set()
        self._pw = None
        self._browser = None
        self._page = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self._headless)
        self._page = self._browser.new_page(viewport={'width': 1280, 'height': 720})
        return self

    def __exit__(self, *exc):
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()
        for page_file in self._page_files:
            try:
                page_file.unlink()
            except OSError:
                pass          # не убралась — не повод ронять сборку
        self._page_files.clear()
        return False

    def open(self, html, base_dir=None):
        """Загрузить страницу колоды.

        `base_dir` — папка, относительно которой браузер ищет картинки. Страница отдаётся
        как файл внутри неё: относительные пути к скриншотам обязаны работать так же,
        как они записаны в спеке.
        """
        if base_dir is None:
            self._page.set_content(html, wait_until='load')
        else:
            page_file = Path(base_dir) / '_deck.html'
            page_file.write_text(html, encoding='utf-8')
            self._page.goto(page_file.resolve().as_uri(), wait_until='load')
            # Страница нужна ровно до загрузки: дальше живёт открытый документ. Файл
            # остаётся в чужой папке (каталог фото сотрудника, фикстуры репозитория) —
            # и в ней ему делать нечего. Запоминаем и убираем на закрытии.
            self._page_files.add(page_file)
        # Ждём и шрифты, и картинки: у неготовой картинки naturalWidth = 0, и слот
        # «contain» снимается без реального прямоугольника — пропорция уезжает молча.
        self._page.evaluate('''async () => {
          await document.fonts.ready
          await Promise.all([...document.images].map((img) =>
            img.complete ? null : new Promise((done) => {
              img.addEventListener('load', done, { once: true })
              img.addEventListener('error', done, { once: true })
            })))
        }''')
        return self

    def slide_ids(self):
        return self._page.evaluate('() => [...document.querySelectorAll(".slide")].map(s => s.id)')

    def geometry(self, selector):
        """Снять один слайд: список объектов с координатами в px холста 1280x720."""
        return self._page.evaluate(_JS, selector)

    def deck_geometry(self):
        return [self.geometry(f'#{slide_id}') for slide_id in self.slide_ids()]

    def screenshot(self, selector, path):
        """Снимок слайда — для контактных листов и разбора глазами."""
        self._page.locator(selector).screenshot(path=str(path))

    def evaluate(self, expression, arg=None):
        """Прямой доступ к странице — для проверок, которым нужен живой DOM."""
        return self._page.evaluate(expression, arg)


def geometry_json(html, base_dir=None):
    """Разовая съёмка: удобно для тестов и разбора, в пайплайне держи `Capture` открытым."""
    with Capture() as cap:
        cap.open(html, base_dir)
        return json.loads(json.dumps(cap.deck_geometry()))
