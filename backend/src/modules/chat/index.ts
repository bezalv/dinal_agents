import type { MiddlewareHandler } from 'hono'

import type { DbClient } from '../../db'
import type { AppEnv } from '../../env'
import type { StorageService } from '../../storage/service'
import { getAgent } from '../agents'
import type { AuthHttpEnv } from '../auth'
import { ChatService } from './application/chat-service'
import { JobRegistry } from './application/job-registry'
import type { DeckClient, LlmProvider } from './application/ports'
import { createAttachmentStorage } from './infrastructure/attachment-storage'
import { createPrismaChatRepository } from './infrastructure/chat-repository'
import { createDeckClient } from './infrastructure/deck-client'
import { createFakeDeckClient } from './infrastructure/deck-fake'
import { createFakeLlmProvider } from './infrastructure/fake-provider'
import { createPolzaProvider } from './infrastructure/polza-provider'
import { createChatRoutes } from './transport/routes'

const INFLIGHT_SWEEP_REASON = 'Прогон прерван (перезапуск сервера). Повторите.'

type CreateChatModuleOptions = {
  db: DbClient
  env: AppEnv
  requireAuth: MiddlewareHandler<AuthHttpEnv>
  storage: StorageService | null
  /** Injectable for tests/E2E; defaults to fake or polza based on env.CHAT_LLM_FAKE. */
  provider?: LlmProvider
  /** Injectable for tests/E2E; defaults to fake or real based on env.DECK_FAKE. */
  deckClient?: DeckClient
}

export function createChatModule({ db, env, requireAuth, storage, provider, deckClient }: CreateChatModuleOptions) {
  const resolvedProvider =
    provider ??
    (env.CHAT_LLM_FAKE
      ? createFakeLlmProvider()
      : createPolzaProvider({ apiKey: env.POLZA_API_KEY, baseURL: env.POLZA_BASE_URL }))
  const resolvedDeck = deckClient ?? (env.DECK_FAKE ? createFakeDeckClient() : createDeckClient(env.DECK_SERVICE_URL))

  const service = new ChatService({
    repository: createPrismaChatRepository(db),
    provider: resolvedProvider,
    getAgent,
    jobRegistry: new JobRegistry(),
    deckClient: resolvedDeck,
    attachmentStorage: storage ? createAttachmentStorage(storage) : null,
    artifactMaxBytes: env.DECK_ARTIFACT_MAX_BYTES,
    maxPhotos: env.ATTACHMENT_MAX_PHOTOS,
  })

  return {
    routes: createChatRoutes({ requireAuth, service }),
  }
}

/**
 * Startup zombie sweep: the in-memory job registry does not survive a restart, so
 * any message left `pending`/`streaming` is orphaned. Mark them failed so the UI
 * does not show "agent working" forever. Call once on backend startup.
 */
export function sweepInflightMessages(db: DbClient): Promise<number> {
  return createPrismaChatRepository(db).failInflightMessages(INFLIGHT_SWEEP_REASON)
}

export type { LlmProvider, DeckClient } from './application/ports'
