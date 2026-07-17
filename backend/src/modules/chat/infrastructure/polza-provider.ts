import OpenAI from 'openai'

import type { LlmProvider, LlmStreamChunk, LlmStreamParams, LlmUsage } from '../application/ports'

type PolzaProviderOptions = {
  apiKey: string
  baseURL: string
}

/**
 * polza.ai is OpenAI-compatible, so we drive it with the official `openai` SDK
 * and only swap the base URL. Streaming chunks carry text in
 * `choices[0].delta.content`; the final chunk carries `usage` (with polza's
 * non-standard `cost_rub`). `stream_options.include_usage` is the OpenAI-standard
 * way to request usage in the stream; polza sends it regardless.
 */
export function createPolzaProvider(options: PolzaProviderOptions): LlmProvider {
  const client = new OpenAI({ apiKey: options.apiKey, baseURL: options.baseURL })

  return {
    async *stream({ model, messages, signal }: LlmStreamParams): AsyncIterable<LlmStreamChunk> {
      const completion = await client.chat.completions.create(
        {
          model,
          messages: messages as OpenAI.Chat.ChatCompletionMessageParam[],
          stream: true,
          stream_options: { include_usage: true },
        },
        { signal },
      )

      let usage: LlmUsage | null = null
      for await (const chunk of completion) {
        const delta = chunk.choices[0]?.delta?.content
        if (typeof delta === 'string' && delta.length > 0) {
          yield { type: 'token', text: delta }
        }
        if (chunk.usage) {
          usage = {
            promptTokens: chunk.usage.prompt_tokens ?? null,
            completionTokens: chunk.usage.completion_tokens ?? null,
            costRub: extractCostRub(chunk.usage),
          }
        }
      }

      yield { type: 'done', usage: usage ?? emptyUsage() }
    },
  }
}

function extractCostRub(usage: object): number | null {
  const value = (usage as { cost_rub?: unknown }).cost_rub
  return typeof value === 'number' ? value : null
}

function emptyUsage(): LlmUsage {
  return { promptTokens: null, completionTokens: null, costRub: null }
}
