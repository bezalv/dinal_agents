import type { AttachmentAnalysis } from '@dinal-agents/contracts'

import type {
  DeckClient,
  DeckEvent,
  DeckGenerateInput,
  DeckPlanEvent,
  DeckRenderInput,
} from '../application/ports'

// A fixed small blob stands in for the .pptx. Tests/E2E only need the download
// link to be live, not a real presentation.
const FAKE_PPTX = new TextEncoder().encode('PK fake-deck-pptx')

// Детерминированный vision-разбор фейка: «дашборд» с постоянной темой/числами —
// достаточно, чтобы тесты проверяли кэш и предпросмотр без сети.
const FAKE_ANALYSIS: AttachmentAnalysis = {
  kind: 'dashboard',
  topic: 'дашборд возврата отказов (fake)',
  numbers: ['1 132 269 ₽'],
  confidence: 0.9,
}

type FakeDeckOptions = {
  /** Throw mid-stream (simulate deck-service crashing). */
  fail?: boolean
  /** Photos reported as not matched by name. */
  missingPhotos?: string[]
  /** Имена скринов, которые фейковый план оставит неразмещёнными (CC-06). */
  unplacedNames?: string[]
  /** Слайды, которые фейк объявляет собранными упрощённо (CC-33). */
  simplifiedSlides?: number[]
}

/** Deterministic deck client for tests/E2E — never calls the real deck-service. */
export function createFakeDeckClient(options: FakeDeckOptions = {}): DeckClient {
  let counter = 0
  return {
    async *generate(input: DeckGenerateInput): AsyncIterable<DeckEvent> {
      yield { type: 'stage', stage: 'extract' }
      yield { type: 'stage', stage: 'compose' }
      if (options.fail) throw new Error('fake deck-service failure')
      yield { type: 'stage', stage: 'render' }
      counter += 1
      yield {
        type: 'done',
        artifactId: `fakeartifact${counter}`,
        byteSize: FAKE_PPTX.byteLength,
        slides: input.photos.length + 3,
        usage: { promptTokens: 40, completionTokens: 120, costRub: 0.31 },
        missingPhotos: options.missingPhotos ?? [],
        simplifiedSlides: options.simplifiedSlides ?? [],
      }
    },

    // CC-06: план — раскладка скринов без рендера. Кэш backend'а уважается как в
    // реальном /plan: пришёл analysis у фото — «зрение» не отрабатывает.
    async *plan(input: DeckGenerateInput): AsyncIterable<DeckPlanEvent> {
      yield { type: 'stage', stage: 'extract' }
      yield { type: 'stage', stage: 'analyze' }
      if (options.fail) throw new Error('fake deck-service failure')
      yield { type: 'stage', stage: 'compose' }
      const unplacedNames = new Set(options.unplacedNames ?? [])
      const analyses: Record<string, AttachmentAnalysis> = {}
      const placements: Extract<DeckPlanEvent, { type: 'planned' }>['placements'] = []
      const unplaced: Extract<DeckPlanEvent, { type: 'planned' }>['unplaced'] = []
      let slide = 2
      for (const photo of input.photos) {
        analyses[photo.filename] = photo.analysis ?? FAKE_ANALYSIS
        if (unplacedNames.has(photo.filename)) {
          unplaced.push({
            imageId: photo.filename,
            filename: photo.filename,
            reason: 'нет подходящего тезиса (fake)',
          })
          continue
        }
        placements.push({
          slide,
          thesis: `Тезис слайда ${slide} (fake)`,
          imageId: photo.filename,
          matchConfidence: 0.9,
          reason: 'совпали числа: 1132269 (fake)',
        })
        slide += 1
      }
      yield {
        type: 'planned',
        spec: { slides: [{ fake: true, photos: input.photos.map((p) => p.filename) }] },
        placements,
        unplaced,
        analyses,
        usage: { promptTokens: 30, completionTokens: 60, costRub: 0.21 },
      }
    },

    async *renderDeck(input: DeckRenderInput): AsyncIterable<DeckEvent> {
      yield { type: 'stage', stage: 'render' }
      if (options.fail) throw new Error('fake deck-service failure')
      counter += 1
      yield {
        type: 'done',
        artifactId: `fakeartifact${counter}`,
        byteSize: FAKE_PPTX.byteLength,
        slides: input.photos.length + 3,
        usage: { promptTokens: 10, completionTokens: 20, costRub: 0.05 },
        missingPhotos: options.missingPhotos ?? [],
        simplifiedSlides: options.simplifiedSlides ?? [],
      }
    },

    async openArtifact() {
      return new Response(FAKE_PPTX).body as ReadableStream<Uint8Array>
    },
  }
}
