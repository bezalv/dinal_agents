import type { LlmProvider, LlmStreamChunk, LlmStreamParams, LlmUsage } from '../application/ports'
import type { ModelMessage } from '../domain/message'

type FakeLlmProviderOptions = {
  /** Build the reply text from the model messages. Defaults to a deterministic draft. */
  reply?: (messages: ModelMessage[]) => string
  usage?: LlmUsage
  /** Throw a generic provider error after this many tokens (simulate polza failing). */
  failAfter?: number
  /** Throw an AbortError after this many tokens (simulate a client disconnect). */
  abortAfter?: number
}

const DEFAULT_USAGE: LlmUsage = { promptTokens: 12, completionTokens: 8, costRub: 0.0123 }

function defaultReply(messages: ModelMessage[]): string {
  const lastUser = [...messages].reverse().find((message) => message.role === 'user')
  return `Черновик готов. Ты написал: «${lastUser?.content ?? ''}».`
}

/**
 * Deterministic in-memory provider. Tests and E2E use this so they never call
 * real polza (never spend real money). Streams the reply word by word.
 */
export function createFakeLlmProvider(options: FakeLlmProviderOptions = {}): LlmProvider {
  return {
    async *stream({ messages, signal }: LlmStreamParams): AsyncIterable<LlmStreamChunk> {
      const text = (options.reply ?? defaultReply)(messages)
      const tokens = text.split(/(\s+)/).filter((part) => part.length > 0)

      let emitted = 0
      for (const token of tokens) {
        if (signal?.aborted) throw abortError()
        if (options.abortAfter !== undefined && emitted >= options.abortAfter) throw abortError()
        if (options.failAfter !== undefined && emitted >= options.failAfter) {
          throw new Error('fake provider failure')
        }
        yield { type: 'token', text: token }
        emitted += 1
      }

      yield { type: 'done', usage: options.usage ?? DEFAULT_USAGE }
    },
  }
}

function abortError(): Error {
  const error = new Error('The operation was aborted')
  error.name = 'AbortError'
  return error
}
