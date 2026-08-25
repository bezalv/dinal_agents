import { chatStreamEventSchema, type ChatStreamEvent } from '@dinal-agents/contracts'

/**
 * Parse a buffer of `data: {json}\n\n` SSE frames. Returns the events that are
 * fully framed plus the trailing partial frame to carry into the next chunk.
 */
export function parseSseBuffer(buffer: string): { events: ChatStreamEvent[]; rest: string } {
  const frames = buffer.split('\n\n')
  const rest = frames.pop() ?? ''
  const events: ChatStreamEvent[] = []

  for (const frame of frames) {
    const dataLine = frame.split('\n').find((line) => line.startsWith('data:'))
    if (!dataLine) continue
    const payload = dataLine.slice('data:'.length).trim()
    if (payload.length === 0) continue
    events.push(chatStreamEventSchema.parse(JSON.parse(payload)))
  }

  return { events, rest }
}

/**
 * Соединение оборвалось ПОСЛЕ того, как сервер начал отвечать.
 *
 * Работа при этом продолжается на сервере сама по себе, поэтому такой обрыв — не отказ,
 * а повод переподключить наблюдателя. Отличать его по типу ошибки нельзя: упавший
 * `fetch` (бэкенд лёг, офлайн, CORS) даёт такой же `TypeError`, но там запрос не дошёл
 * и работы не существует — про это пользователю сказать обязаны. Поэтому маркер ставит
 * тот, кто точно знает фазу: читатель уже полученного тела ответа.
 */
export class ChatStreamDroppedError extends Error {
  constructor(cause: unknown) {
    super('Поток событий прервался', { cause })
    this.name = 'ChatStreamDroppedError'
  }
}

/** Read an SSE response body to completion, delivering each parsed event. */
export async function readSseStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: ChatStreamEvent) => void,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  for (;;) {
    // Оборачиваем ровно чтение сокета. Разбор кадра остаётся снаружи: сломанный формат
    // события — настоящая ошибка, и глушить её как «обрыв» нельзя.
    let chunk: ReadableStreamReadResult<Uint8Array>
    try {
      chunk = await reader.read()
    } catch (error) {
      throw new ChatStreamDroppedError(error)
    }
    const { done, value } = chunk
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const { events, rest } = parseSseBuffer(buffer)
    buffer = rest
    for (const event of events) onEvent(event)
  }

  buffer += decoder.decode()
  const tail = buffer.trim().length > 0 ? `${buffer}\n\n` : buffer
  const { events } = parseSseBuffer(tail)
  for (const event of events) onEvent(event)
}
