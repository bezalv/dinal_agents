import { describe, expect, test } from 'bun:test'

import {
  observeDelayMs,
  RECONNECT_HEALTHY_MS,
  RECONNECT_MAX_DELAY_MS,
  RECONNECT_MIN_DELAY_MS,
  type ObserveAttempt,
} from '../src/features/chat/reconnect'

/**
 * Политика переподписки решает две противоположные беды: «замолчали навсегда после
 * первого обрыва» и «долбим лежачий сервер без пауз». Проверяем обе.
 */
describe('observeDelayMs', () => {
  const attempt = (over: Partial<ObserveAttempt> = {}): ObserveAttempt => ({
    messageId: 'msg-1',
    startedAt: 0,
    delayMs: 0,
    ...over,
  })

  test('за новым сообщением наблюдаем немедленно', () => {
    expect(observeDelayMs(null, 'msg-1', 5_000)).toBe(0)
    expect(observeDelayMs(attempt(), 'msg-2', 5_000)).toBe(0)
  })

  test('попытка, схлопнувшаяся мгновенно, отодвигает следующую — и пауза растёт', () => {
    const first = observeDelayMs(attempt({ startedAt: 1_000 }), 'msg-1', 1_010)
    expect(first).toBe(RECONNECT_MIN_DELAY_MS)

    const second = observeDelayMs(attempt({ startedAt: 1_000, delayMs: first }), 'msg-1', 1_020)
    expect(second).toBe(RECONNECT_MIN_DELAY_MS * 2)

    const third = observeDelayMs(attempt({ startedAt: 1_000, delayMs: second }), 'msg-1', 1_030)
    expect(third).toBe(RECONNECT_MIN_DELAY_MS * 4)
  })

  test('рост упирается в потолок — лежачий сервер не превращается в поток запросов', () => {
    const capped = observeDelayMs(attempt({ delayMs: RECONNECT_MAX_DELAY_MS }), 'msg-1', 100)
    expect(capped).toBe(RECONNECT_MAX_DELAY_MS)
  })

  test('попытка, которая реально работала, сбрасывает паузу к минимуму', () => {
    // Долгая сборка: наблюдение держалось минуты и оборвалось по таймауту — это
    // рабочий цикл, а не отказ, и возвращаться надо быстро, а не через полминуты.
    const afterLongRun = observeDelayMs(
      attempt({ startedAt: 0, delayMs: RECONNECT_MAX_DELAY_MS }),
      'msg-1',
      RECONNECT_HEALTHY_MS,
    )
    expect(afterLongRun).toBe(RECONNECT_MIN_DELAY_MS)
  })
})
