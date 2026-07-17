import type { DeckClient, DeckEvent, DeckGenerateInput } from '../application/ports'

/**
 * Real deck-service client. `/generate` streams NDJSON progress; the final line
 * carries the artifact id + metadata. `openArtifact` returns the raw .pptx stream
 * to pipe into S3 without buffering a second copy.
 */
export function createDeckClient(baseUrl: string): DeckClient {
  const root = baseUrl.replace(/\/$/, '')

  return {
    async *generate(input: DeckGenerateInput): AsyncIterable<DeckEvent> {
      const response = await fetch(`${root}/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
      })
      if (!response.ok || !response.body) {
        throw new Error(`deck-service /generate ответил HTTP ${response.status}`)
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      for (;;) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        let newlineIndex = buffer.indexOf('\n')
        while (newlineIndex >= 0) {
          const line = buffer.slice(0, newlineIndex).trim()
          buffer = buffer.slice(newlineIndex + 1)
          if (line) yield* parseLine(line)
          newlineIndex = buffer.indexOf('\n')
        }
      }
      const tail = buffer.trim()
      if (tail) yield* parseLine(tail)
    },

    async openArtifact(artifactId) {
      const response = await fetch(`${root}/artifact/${artifactId}`)
      if (!response.ok || !response.body) {
        throw new Error(`deck-service /artifact ответил HTTP ${response.status}`)
      }
      return response.body
    },
  }
}

function* parseLine(line: string): Generator<DeckEvent> {
  const parsed = JSON.parse(line) as Record<string, unknown>
  if (parsed.error) {
    throw new Error(String(parsed.error))
  }
  if (parsed.stage) {
    yield { type: 'stage', stage: String(parsed.stage) }
    return
  }
  if (parsed.done) {
    const usage = (parsed.usage ?? {}) as Record<string, unknown>
    yield {
      type: 'done',
      artifactId: String(parsed.artifact_id),
      byteSize: Number(parsed.byte_size),
      slides: Number(parsed.slides),
      usage: {
        promptTokens: usage.prompt_tokens == null ? null : Number(usage.prompt_tokens),
        completionTokens: usage.completion_tokens == null ? null : Number(usage.completion_tokens),
        costRub: usage.cost_rub == null ? null : Number(usage.cost_rub),
      },
      missingPhotos: Array.isArray(parsed.missing_photos) ? parsed.missing_photos.map(String) : [],
    }
  }
}
