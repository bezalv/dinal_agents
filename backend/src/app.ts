import { OpenAPIHono } from '@hono/zod-openapi'
import { cors } from 'hono/cors'
import { secureHeaders } from 'hono/secure-headers'

import type { DbClient } from './db'
import type { AppEnv } from './env'
import { errorResponse, handleError, validationErrorHook } from './http/errors'
import { createAgentsModule } from './modules/agents'
import { createAuthModule, type AuthHttpEnv } from './modules/auth'
import { createChatModule, type DeckClient, type LlmProvider } from './modules/chat'
import { createUploadsModule } from './modules/uploads'
import { createStorageServiceFromEnv } from './storage/service'

type CreateAppOptions = {
  env: AppEnv
  prisma: DbClient
  /** Injectable LLM provider for tests/E2E; production resolves it from env. */
  chatProvider?: LlmProvider
  /** Injectable deck-service client for tests/E2E; production resolves it from env. */
  deckClient?: DeckClient
}

export function createApp({ env, prisma, chatProvider, deckClient }: CreateAppOptions) {
  const storage = createStorageServiceFromEnv(env)
  const auth = createAuthModule({ db: prisma, env })
  const agents = createAgentsModule({ requireAuth: auth.requireAuth })
  const uploads = createUploadsModule({ requireAuth: auth.requireAuth, storage })
  const chat = createChatModule({
    db: prisma,
    env,
    requireAuth: auth.requireAuth,
    storage,
    provider: chatProvider,
    deckClient,
  })
  const app = new OpenAPIHono<AuthHttpEnv>({
    defaultHook: validationErrorHook,
  })

  app.use(secureHeaders())
  app.use(
    '*',
    cors({
      origin: (origin) => {
        if (!origin) return env.CORS_ORIGINS[0] ?? null
        return env.CORS_ORIGINS.includes(origin) ? origin : null
      },
      allowHeaders: ['Content-Type', 'Authorization'],
      allowMethods: ['GET', 'POST', 'PATCH', 'DELETE', 'OPTIONS'],
      credentials: true,
      maxAge: 600,
    }),
  )
  app.get('/', (c) => {
    return c.json({
      name: 'dinal_agents backend',
      status: 'ok',
    })
  })

  app.get('/health', (c) => {
    return c.json({
      status: 'ok',
    })
  })

  app.route('/api/auth', auth.routes)
  app.route('/api/agents', agents.routes)
  app.route('/api/uploads', uploads.routes)
  app.route('/api/chats', chat.routes)

  app.doc('/openapi.json', {
    openapi: '3.0.0',
    info: {
      title: 'dinal_agents API',
      version: '1.0.0',
    },
  })

  app.notFound((c) => c.json(errorResponse('NOT_FOUND', 'Route not found'), 404))
  app.onError(handleError)

  return app
}

export type AppType = ReturnType<typeof createApp>
