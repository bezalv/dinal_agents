import type { AttachmentAnalysis, LayoutPlacement, LayoutUnplaced } from '@dinal-agents/contracts'

import type {
  DeckClient,
  DeckEvent,
  DeckGenerateInput,
  DeckPlanEvent,
  DeckRenderInput,
} from '../application/ports'

/**
 * Real deck-service client. `/generate` streams NDJSON progress; the final line
 * carries the artifact id + metadata. CC-06: `/plan` возвращает спеку+раскладку
 * скринов без рендера; `/render` собирает подтверждённую спеку. `openArtifact`
 * returns the raw .pptx stream to pipe into S3 without buffering a second copy.
 */
export function createDeckClient(baseUrl: string): DeckClient {
  const root = baseUrl.replace(/\/$/, '')

  async function* streamNdjson<T>(path: string, body: unknown, parse: (line: string) => Generator<T>) {
    const response = await fetch(`${root}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    if (!response.ok || !response.body) {
      throw new Error(`deck-service ${path} ответил HTTP ${response.status}`)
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
        if (line) yield* parse(line)
        newlineIndex = buffer.indexOf('\n')
      }
    }
    const tail = buffer.trim()
    if (tail) yield* parse(tail)
  }

  return {
    generate(input: DeckGenerateInput): AsyncIterable<DeckEvent> {
      return streamNdjson('/generate', input, parseLine)
    },

    plan(input: DeckGenerateInput): AsyncIterable<DeckPlanEvent> {
      return streamNdjson('/plan', input, parsePlanLine)
    },

    renderDeck(input: DeckRenderInput): AsyncIterable<DeckEvent> {
      return streamNdjson('/render', input, parseLine)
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

function parseUsage(raw: unknown) {
  const usage = (raw ?? {}) as Record<string, unknown>
  return {
    promptTokens: usage.prompt_tokens == null ? null : Number(usage.prompt_tokens),
    completionTokens: usage.completion_tokens == null ? null : Number(usage.completion_tokens),
    costRub: usage.cost_rub == null ? null : Number(usage.cost_rub),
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
    yield {
      type: 'done',
      artifactId: String(parsed.artifact_id),
      byteSize: Number(parsed.byte_size),
      slides: Number(parsed.slides),
      usage: parseUsage(parsed.usage),
      missingPhotos: Array.isArray(parsed.missing_photos) ? parsed.missing_photos.map(String) : [],
      simplifiedSlides: Array.isArray(parsed.simplified)
        ? parsed.simplified.map((item: { slide?: number }) => Number(item?.slide)).filter(Boolean)
        : [],
    }
  }
}

function* parsePlanLine(line: string): Generator<DeckPlanEvent> {
  const parsed = JSON.parse(line) as Record<string, unknown>
  if (parsed.error) {
    throw new Error(String(parsed.error))
  }
  if (parsed.stage) {
    yield { type: 'stage', stage: String(parsed.stage) }
    return
  }
  if (parsed.done) {
    // placements/unplaced/analyses уже в camelCase-форме контракта (deck placement.py
    // зеркалит layoutPlacementSchema) — прокидываем как есть, spec непрозрачен.
    yield {
      type: 'planned',
      spec: parsed.spec,
      placements: (parsed.placements ?? []) as LayoutPlacement[],
      unplaced: (parsed.unplaced ?? []) as LayoutUnplaced[],
      analyses: (parsed.analyses ?? {}) as Record<string, AttachmentAnalysis>,
      usage: parseUsage(parsed.usage),
    }
  }
}
