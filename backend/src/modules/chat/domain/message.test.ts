import { describe, expect, test } from 'bun:test'

import { buildModelMessages, deriveTitle, type HistoryMessage } from './message'

describe('deriveTitle', () => {
  test('uses the trimmed, whitespace-collapsed first message', () => {
    expect(deriveTitle('  Напиши   пост про запуск  ')).toBe('Напиши пост про запуск')
  })

  test('truncates long content to ~50 chars with an ellipsis', () => {
    const title = deriveTitle('а'.repeat(80))
    expect(title.length).toBeLessThanOrEqual(51)
    expect(title.endsWith('…')).toBe(true)
  })

  test('falls back to a default for empty content', () => {
    expect(deriveTitle('   ')).toBe('Новый чат')
  })
})

describe('buildModelMessages', () => {
  const history: HistoryMessage[] = Array.from({ length: 30 }, (_, index) => ({
    role: index % 2 === 0 ? 'user' : 'assistant',
    content: `m${index}`,
  }))

  test('always puts the system prompt first', () => {
    expect(buildModelMessages('SYS', history, 20)[0]).toEqual({ role: 'system', content: 'SYS' })
  })

  test('caps history to the last N messages', () => {
    const built = buildModelMessages('SYS', history, 20)
    expect(built).toHaveLength(21) // system + 20
    expect(built[1]?.content).toBe('m10') // last 20 of m0..m29
    expect(built.at(-1)?.content).toBe('m29')
  })

  test('keeps all history when the window is zero or larger than history', () => {
    expect(buildModelMessages('SYS', history, 0)).toHaveLength(31)
    expect(buildModelMessages('SYS', history.slice(0, 5), 20)).toHaveLength(6)
  })
})
