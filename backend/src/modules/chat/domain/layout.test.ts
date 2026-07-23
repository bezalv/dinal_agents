import { describe, expect, test } from 'bun:test'

import { applyLayoutEdits } from './layout'

const spec = () => ({
  slides: [
    { bg: 'dark', blocks: [{ type: 'heading', text: 'Титул' }] },
    {
      bg: 'light',
      blocks: [
        { type: 'text', content: 'тезис' },
        { type: 'shot', source: 'IMG_2026.png', region: 'right' },
      ],
    },
    { bg: 'dark', blocks: [{ type: 'text', content: 'другой тезис' }] },
  ],
})

type SpecLike = { slides: { blocks: Record<string, unknown>[] }[] }

describe('applyLayoutEdits (CC-06)', () => {
  test('confirm without edits keeps the spec intact', () => {
    const result = applyLayoutEdits(spec(), { confirm: true }) as SpecLike
    expect(result).toEqual(spec() as SpecLike)
  })

  test('remove deletes the shot block, text untouched (verbatim safe)', () => {
    const result = applyLayoutEdits(spec(), { confirm: true, remove: ['IMG_2026.png'] }) as SpecLike
    expect(result.slides[1]!.blocks.map((b) => b.type)).toEqual(['text'])
    expect(result.slides[1]!.blocks[0]).toEqual({ type: 'text', content: 'тезис' })
  })

  test('reassignment moves the shot to the target slide', () => {
    const result = applyLayoutEdits(spec(), {
      confirm: true,
      reassignments: [{ imageId: 'IMG_2026.png', slide: 3 }],
    }) as SpecLike
    expect(result.slides[1]!.blocks.some((b) => b.type === 'shot')).toBe(false)
    const moved = result.slides[2]!.blocks.find((b) => b.type === 'shot')
    expect(moved).toMatchObject({ source: 'IMG_2026.png', region: 'right' })
  })

  test('reassigning an unplaced image creates a fresh shot block', () => {
    const result = applyLayoutEdits(spec(), {
      confirm: true,
      reassignments: [{ imageId: 'новый.png', slide: 1 }],
    }) as SpecLike
    const created = result.slides[0]!.blocks.find((b) => b.type === 'shot')
    expect(created).toMatchObject({ source: 'новый.png', region: 'right' })
  })

  test('rejects a reassignment to a slide that does not exist', () => {
    expect(() =>
      applyLayoutEdits(spec(), { confirm: true, reassignments: [{ imageId: 'IMG_2026.png', slide: 99 }] }),
    ).toThrow('Слайда 99 нет')
  })

  test('removing an absent image is a no-op (idempotent confirm)', () => {
    const result = applyLayoutEdits(spec(), { confirm: true, remove: ['нет-такого.png'] }) as SpecLike
    expect(result).toEqual(spec() as SpecLike)
  })

  test('does not mutate the input spec', () => {
    const original = spec()
    applyLayoutEdits(original, { confirm: true, remove: ['IMG_2026.png'] })
    expect(original.slides[1]!.blocks).toHaveLength(2)
  })
})
