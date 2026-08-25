import { describe, expect, test } from 'bun:test'

import type { ChatStreamEvent } from '@dinal-agents/contracts'

import { ChatStreamDroppedError, parseSseBuffer, readSseStream } from '../src/features/chat/stream'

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

/**
 * От этой границы зависит, соврёт ли чат пользователю. Обрыв уже начатого ответа —
 * штатное событие долгой сборки, его гасят молча; всё остальное обязано долететь до
 * баннера, иначе неотправленное сообщение исчезает без следа.
 */
describe('readSseStream: обрыв против настоящей ошибки', () => {
  const encoder = new TextEncoder()

  function bodyOf(chunks: (string | Error)[]): ReadableStream<Uint8Array> {
    let index = 0
    return new ReadableStream<Uint8Array>({
      pull(controller) {
        if (index >= chunks.length) return controller.close()
        const chunk = chunks[index++]
        if (chunk instanceof Error) return controller.error(chunk)
        controller.enqueue(encoder.encode(chunk))
      },
    })
  }

  test('соединение упало посреди ответа — ChatStreamDroppedError, доставленное сохраняется', async () => {
    const events: ChatStreamEvent[] = []
    const body = bodyOf(['data: {"type":"token","text":"При"}\n\n', new TypeError('network error')])

    const failure = await readSseStream(body, (event) => events.push(event)).catch((error: unknown) => error)

    expect(failure).toBeInstanceOf(ChatStreamDroppedError)
    expect((failure as ChatStreamDroppedError).cause).toBeInstanceOf(TypeError)
    expect(events).toEqual([{ type: 'token', text: 'При' }])
  })

  test('битый кадр — НЕ обрыв: формат сломан, и это обязано быть видно', async () => {
    const body = bodyOf(['data: {"type":"chunk","text":"x"}\n\n'])

    const failure = await readSseStream(body, () => {}).catch((error: unknown) => error)

    expect(failure).toBeInstanceOf(Error)
    expect(failure).not.toBeInstanceOf(ChatStreamDroppedError)
  })

  test('сервер закрыл поток штатно — не ошибка вовсе', async () => {
    const events: ChatStreamEvent[] = []
    const body = bodyOf(['data: {"type":"done","messageId":"m1","usage":{"promptTokens":1,"completionTokens":2,"costRub":0.1}}\n\n'])

    await readSseStream(body, (event) => events.push(event))

    expect(events).toHaveLength(1)
  })
})
