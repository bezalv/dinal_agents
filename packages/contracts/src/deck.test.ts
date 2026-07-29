import { describe, expect, test } from 'bun:test'

import { deckBlockSchema, deckSpecSchema, type DeckSpec } from './index'

// Замороженные примеры deck-сервиса. Zod и jsonschema (Python) обязаны принимать
// ОДНИ И ТЕ ЖЕ примеры — иначе композитор (TS) и движок (Python) разойдутся.
const specsDir = new URL('../../../services/deck/specs/', import.meta.url)

// Валидная колода по мотивам «Метод ТРАКТ»: все 4 фона, поток блоков, steps, image-bleed.
const validDeck: DeckSpec = {
  slides: [
    {
      bg: 'dark',
      anchor: 'top',
      blocks: [
        { type: 'eyebrow', text: 'Методология компании', color: 'accent' },
        { type: 'heading', role: 'hero', text: 'ТРАКТ', color: 'strong', gap: 34 },
        { type: 'text', role: 'lead', content: 'Как в компании создаётся AI-агент', color: 'body', span: 6 },
      ],
    },
    {
      bg: 'chalk',
      anchor: 'top',
      blocks: [
        { type: 'eyebrow', text: 'Зачем', color: 'accent' },
        { type: 'heading', role: 'display', text: 'Не изобретая порядок заново каждый раз', span: 10, gap: 40 },
        { type: 'rule', width: 120 },
        { type: 'text', role: 'body', content: ['Повторяемый путь.', 'Для любого сотрудника.'], span: 6 },
      ],
    },
    {
      // CC-10: сплошного зелёного фона больше нет — редкий тёмный + акцент-слово Light Italic.
      bg: 'dark',
      anchor: 'center',
      mark: true,
      blocks: [
        { type: 'number', role: 'hero', text: '10' },
        { type: 'text', role: 'lead', content: 'шагов от боли до эффекта' },
        {
          type: 'kpi_row',
          items: [
            { value: '95', label: 'сделок закрыты преждевременно' },
            { value: '6,56 млн ₽', label: 'сумма найденных потерь' },
          ],
        },
      ],
    },
    {
      bg: 'light',
      anchor: 'top',
      blocks: [
        { type: 'eyebrow', text: 'Шаги 1–5', color: 'accent' },
        {
          type: 'steps',
          items: [
            { num: '1', text: 'Найти и сформулировать боль' },
            { num: '2', text: 'Собрать, как работа идёт сейчас' },
          ],
        },
        { type: 'list', role: 'body', items: ['Пункт раз', 'Пункт два'] },
        { type: 'card', paras: ['Карточка с текстом.'] },
        { type: 'image', source: 'photo.jpg', mode: 'cover', focus: [0.5, 0.4], bleed: true, region: 'right' },
      ],
    },
  ],
}

describe('deck contract', () => {
  test('parses a valid deck spec', () => {
    expect(deckSpecSchema.parse(validDeck)).toEqual(validDeck)
  })

  test('rejects an unknown background', () => {
    expect(() => deckSpecSchema.parse({ slides: [{ ...validDeck.slides[0], bg: 'purple' }] })).toThrow()
  })

  test('rejects the retired solid-green background (CC-10)', () => {
    // Сплошной зелёный слайд — запрет визуального языка: значения нет в контракте.
    expect(() => deckSpecSchema.parse({ slides: [{ ...validDeck.slides[0], bg: 'accent' }] })).toThrow()
  })

  test('parses a heading with an italic accent substring', () => {
    expect(
      deckBlockSchema.parse({
        type: 'heading',
        role: 'h2',
        text: 'ИИ-контур управления продажами',
        accent: 'продажами',
      }),
    ).toBeTruthy()
    expect(() => deckBlockSchema.parse({ type: 'heading', role: 'h2', text: 'x', accent: '' })).toThrow()
  })

  test('kpi_row demands 2-4 items with value and label', () => {
    expect(() =>
      deckBlockSchema.parse({ type: 'kpi_row', items: [{ value: '95', label: 'сделок' }] }),
    ).toThrow()
    expect(() =>
      deckBlockSchema.parse({
        type: 'kpi_row',
        items: Array.from({ length: 5 }, () => ({ value: '1', label: 'x' })),
      }),
    ).toThrow()
    expect(() => deckBlockSchema.parse({ type: 'kpi_row', items: [{ value: '95' }, { value: '13%' }] })).toThrow()
  })

  test('cta carries author words, hairline carries none (CC-12)', () => {
    expect(deckBlockSchema.parse({ type: 'cta', text: 'Разобрать вашу воронку' })).toBeTruthy()
    // Пустая кнопка бессмысленна: надпись — это обещание клиенту, её нельзя не задать.
    expect(() => deckBlockSchema.parse({ type: 'cta', text: '' })).toThrow()
    expect(deckBlockSchema.parse({ type: 'hairline', slot: 'foot' })).toBeTruthy()
    // Отбивка — чистая графика: текста у неё нет и быть не может.
    expect(() => deckBlockSchema.parse({ type: 'hairline', text: 'итог' })).toThrow()
  })

  test('layout params expose named knobs only — never coordinates', () => {
    expect(
      deckSpecSchema.parse({
        slides: [{ ...validDeck.slides[0], layout: 'panel', params: { ratio: 45, fill: 'chalk' } }],
      }),
    ).toBeTruthy()
    // Доля разделителя — закрытый набор дизайн-решений, а не плавная ручка.
    expect(() =>
      deckSpecSchema.parse({ slides: [{ ...validDeck.slides[0], layout: 'panel', params: { ratio: 43 } }] }),
    ).toThrow()
    // Координат в контракте не существует — выдумать положение зоны нечем.
    expect(() =>
      deckSpecSchema.parse({ slides: [{ ...validDeck.slides[0], layout: 'panel', params: { x: 120 } }] }),
    ).toThrow()
  })

  test('rejects an unknown anchor', () => {
    expect(() => deckSpecSchema.parse({ slides: [{ ...validDeck.slides[0], anchor: 'middle' }] })).toThrow()
  })

  test('rejects an unknown block type', () => {
    expect(() => deckBlockSchema.parse({ type: 'chart', data: [] })).toThrow()
  })

  test('rejects an unknown extra property (strict schema)', () => {
    expect(() => deckBlockSchema.parse({ type: 'eyebrow', text: 'x', foo: 'bar' })).toThrow()
  })

  test('a heading without a role is valid — the engine sizes it (CC-13 Ф2)', () => {
    // Граница перенесена: кегль подбирает движок замером, а не модель на глаз. Все отказы
    // композитора на живых прогонах были арифметическими, и «крупный заголовок в три
    // строки» — самый частый из них.
    expect(deckBlockSchema.parse({ type: 'heading', text: 'no role' })).toBeTruthy()
    // Слайд без фона и привязки — тоже: ритм фонов это правило КОЛОДЫ, а не слайда.
    expect(deckSpecSchema.parse({ slides: [{ blocks: [{ type: 'heading', text: 'x' }] }] })).toBeTruthy()
  })

  test('rejects a heading role that is out of scale', () => {
    // 'lead' is a text role, not a heading role — must not be accepted on a heading.
    expect(() => deckBlockSchema.parse({ type: 'heading', role: 'lead', text: 'x' })).toThrow()
  })

  test('rejects a step item missing num or text', () => {
    expect(() => deckBlockSchema.parse({ type: 'steps', items: [{ text: 'no num' }] })).toThrow()
  })

  test('rejects an empty slides array', () => {
    expect(() => deckSpecSchema.parse({ slides: [] })).toThrow()
  })

  test('rejects a slide with no blocks', () => {
    expect(() => deckSpecSchema.parse({ slides: [{ bg: 'dark', anchor: 'top', blocks: [] }] })).toThrow()
  })

  test('rejects a color role outside the semantic set', () => {
    expect(() => deckBlockSchema.parse({ type: 'eyebrow', text: 'x', color: '#72D32C' })).toThrow()
  })

  test('rejects image focus outside 0..1', () => {
    expect(() =>
      deckBlockSchema.parse({ type: 'image', source: 'p.jpg', mode: 'cover', focus: [1.5, 0.5] }),
    ).toThrow()
  })

  test('parses a fields block with labeled rows', () => {
    expect(
      deckBlockSchema.parse({
        type: 'fields',
        items: [{ label: 'Цель', text: 'Получить формулировку' }],
        span: 8,
      }),
    ).toBeTruthy()
  })

  test('rejects a field item missing label or text', () => {
    expect(() => deckBlockSchema.parse({ type: 'fields', items: [{ text: 'нет метки' }] })).toThrow()
  })

  test('parses a shot block (screenshot proof-frame)', () => {
    expect(
      deckBlockSchema.parse({
        type: 'shot',
        source: 'IMG_2026.png',
        caption: 'дашборд «Реанимировано» — 1,13 млн ₽',
        region: 'right',
        height: 360,
        col: 6,
        span: 6,
      }),
    ).toBeTruthy()
  })

  test('parses a shot block with only its required source', () => {
    expect(deckBlockSchema.parse({ type: 'shot', source: 'снимок.jpg' })).toBeTruthy()
  })

  test('rejects a shot block without a source', () => {
    expect(() => deckBlockSchema.parse({ type: 'shot', caption: 'нет источника' })).toThrow()
  })

  test('rejects a shot region outside the image-region set', () => {
    expect(() => deckBlockSchema.parse({ type: 'shot', source: 'x.png', region: 'left' })).toThrow()
  })

  test('rejects a shot block with a color role (frame is always neutral)', () => {
    // shot has no colorField — рамка нейтральная, не в бренд-цветах; strict schema отвергает.
    expect(() => deckBlockSchema.parse({ type: 'shot', source: 'x.png', color: 'accent' })).toThrow()
  })

  test.each(['trakt.json', 'sampler.json'])('Zod parses the frozen deck example %s', async (name) => {
    const raw = await Bun.file(new URL(name, specsDir)).json()
    const parsed = deckSpecSchema.parse(raw)
    expect(parsed.slides.length).toBe(raw.slides.length)
  })
})
