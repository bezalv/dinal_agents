import { describe, expect, test } from 'bun:test'

import { parseSseBuffer } from '../src/features/chat/stream'

describe('parseSseBuffer', () => {
  test('parses complete frames and carries the trailing partial forward', () => {
    const buffer =
      'data: {"type":"token","text":"При"}\n\n' +
      'data: {"type":"token","text":"вет"}\n\n' +
      'data: {"type":"do'
    const { events, rest } = parseSseBuffer(buffer)
    expect(events).toHaveLength(2)
    expect(events[0]).toEqual({ type: 'token', text: 'При' })
    expect(events[1]).toEqual({ type: 'token', text: 'вет' })
    expect(rest).toBe('data: {"type":"do')
  })

  test('parses done and error events', () => {
    const done = 'data: {"type":"done","messageId":"m1","usage":{"promptTokens":1,"completionTokens":2,"costRub":0.1}}\n\n'
    expect(parseSseBuffer(done).events[0]).toMatchObject({ type: 'done', messageId: 'm1' })

    const error = 'data: {"type":"error","message":"polza упала"}\n\n'
    expect(parseSseBuffer(error).events[0]).toEqual({ type: 'error', message: 'polza упала' })
  })

  test('rejects an unknown event type', () => {
    expect(() => parseSseBuffer('data: {"type":"chunk","text":"x"}\n\n')).toThrow()
  })
})
