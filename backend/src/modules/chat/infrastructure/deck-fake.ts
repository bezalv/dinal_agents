import type { DeckClient, DeckEvent, DeckGenerateInput } from '../application/ports'

// A fixed small blob stands in for the .pptx. Tests/E2E only need the download
// link to be live, not a real presentation.
const FAKE_PPTX = new TextEncoder().encode('PK fake-deck-pptx')

type FakeDeckOptions = {
  /** Throw mid-stream (simulate deck-service crashing). */
  fail?: boolean
  /** Photos reported as not matched by name. */
  missingPhotos?: string[]
}

/** Deterministic deck client for tests/E2E — never calls the real deck-service. */
export function createFakeDeckClient(options: FakeDeckOptions = {}): DeckClient {
  let counter = 0
  return {
    async *generate(input: DeckGenerateInput): AsyncIterable<DeckEvent> {
      yield { type: 'stage', stage: 'extract' }
      yield { type: 'stage', stage: 'structurize' }
      if (options.fail) throw new Error('fake deck-service failure')
      yield { type: 'stage', stage: 'generate' }
      counter += 1
      yield {
        type: 'done',
        artifactId: `fakeartifact${counter}`,
        byteSize: FAKE_PPTX.byteLength,
        slides: input.photos.length + 3,
        usage: { promptTokens: 40, completionTokens: 120, costRub: 0.31 },
        missingPhotos: options.missingPhotos ?? [],
      }
    },

    async openArtifact() {
      return new Response(FAKE_PPTX).body as ReadableStream<Uint8Array>
    },
  }
}
