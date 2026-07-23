import {
  apiErrorSchema,
  chatDetailResponseSchema,
  chatsListResponseSchema,
  confirmLayoutRequestSchema,
  createChatRequestSchema,
  renameChatRequestSchema,
  sendMessageRequestSchema,
} from '@dinal-agents/contracts'
import { createRoute, OpenAPIHono, z } from '@hono/zod-openapi'
import type { Context, MiddlewareHandler } from 'hono'
import { streamSSE } from 'hono/streaming'

import { validationErrorHook } from '../../../http/errors'
import type { AuthHttpEnv } from '../../auth'
import type { ChatService, Prepared } from '../application/chat-service'
import { executeChat } from './errors'

const jsonContent = <T>(schema: T) => ({ 'application/json': { schema } })
const errorResponseContent = jsonContent(apiErrorSchema)
const chatIdParams = z.object({ id: z.string() })

const listChatsRoute = createRoute({
  method: 'get',
  path: '/',
  responses: {
    200: { content: jsonContent(chatsListResponseSchema), description: 'Chats of the current user' },
    401: { content: errorResponseContent, description: 'Invalid access token' },
  },
})

const createChatRoute = createRoute({
  method: 'post',
  path: '/',
  request: { body: { content: jsonContent(createChatRequestSchema) } },
  responses: {
    201: { content: jsonContent(chatDetailResponseSchema), description: 'Chat created' },
    404: { content: errorResponseContent, description: 'Agent not found' },
    422: { content: errorResponseContent, description: 'Agent not available yet' },
  },
})

const getChatRoute = createRoute({
  method: 'get',
  path: '/{id}',
  request: { params: chatIdParams },
  responses: {
    200: { content: jsonContent(chatDetailResponseSchema), description: 'Chat with messages' },
    404: { content: errorResponseContent, description: 'Chat not found' },
  },
})

const renameChatRoute = createRoute({
  method: 'patch',
  path: '/{id}',
  request: { params: chatIdParams, body: { content: jsonContent(renameChatRequestSchema) } },
  responses: {
    200: { content: jsonContent(chatDetailResponseSchema), description: 'Chat renamed' },
    404: { content: errorResponseContent, description: 'Chat not found' },
  },
})

const deleteChatRoute = createRoute({
  method: 'delete',
  path: '/{id}',
  request: { params: chatIdParams },
  responses: {
    204: { description: 'Chat deleted' },
    404: { content: errorResponseContent, description: 'Chat not found' },
  },
})

type CreateChatRoutesOptions = {
  requireAuth: MiddlewareHandler<AuthHttpEnv>
  service: ChatService
}

export function createChatRoutes({ requireAuth, service }: CreateChatRoutesOptions) {
  const routes = new OpenAPIHono<AuthHttpEnv>({ defaultHook: validationErrorHook })

  routes.use('*', requireAuth)

  routes.openapi(listChatsRoute, async (c) => {
    const chats = await service.listChats(c.var.user.id)
    return c.json({ chats }, 200)
  })

  routes.openapi(createChatRoute, async (c) => {
    const result = await executeChat(() => service.createChat(c.var.user.id, c.req.valid('json').agentSlug))
    return c.json(result, 201)
  })

  routes.openapi(getChatRoute, async (c) => {
    const result = await executeChat(() => service.getChat(c.var.user.id, c.req.valid('param').id))
    return c.json(result, 200)
  })

  routes.openapi(renameChatRoute, async (c) => {
    const result = await executeChat(() =>
      service.renameChat(c.var.user.id, c.req.valid('param').id, c.req.valid('json').title),
    )
    return c.json(result, 200)
  })

  routes.openapi(deleteChatRoute, async (c) => {
    await executeChat(() => service.deleteChat(c.var.user.id, c.req.valid('param').id))
    return c.body(null, 204)
  })

  // Streaming routes use raw handlers: OpenAPIHono does not model text/event-stream
  // responses through `.openapi()`. Ownership/validation errors are thrown before
  // the stream opens, so they surface as JSON errors via the global error handler.
  routes.post('/:id/messages', async (c) => {
    const body = sendMessageRequestSchema.parse(await c.req.json())
    const prepared = await executeChat(() => service.prepareMessage(c.var.user.id, c.req.param('id'), body))
    return dispatchStream(c, service, prepared)
  })

  routes.post('/:id/messages/:messageId/retry', async (c) => {
    const prepared = await executeChat(() =>
      service.prepareRetry(c.var.user.id, c.req.param('id'), c.req.param('messageId')),
    )
    return dispatchStream(c, service, prepared)
  })

  // CC-06: восстановление предпросмотра после обрыва вкладки — раскладка persisted,
  // сотрудник вернулся, webapp перечитал её и снова показал кнопки.
  routes.get('/:id/messages/:messageId/layout', async (c) => {
    const layout = await executeChat(() =>
      service.getLayout(c.var.user.id, c.req.param('id'), c.req.param('messageId')),
    )
    return c.json(layout, 200)
  })

  // CC-06: подтверждение раскладки — отдельный эндпоинт с кнопок webapp (свободный текст
  // чата НЕ парсим). Запускает детачнутый рендер и стримит его события как обычный job.
  routes.post('/:id/messages/:messageId/confirm-layout', async (c) => {
    const body = confirmLayoutRequestSchema.parse(await c.req.json())
    const messageId = c.req.param('messageId')
    await executeChat(() => service.confirmLayout(c.var.user.id, c.req.param('id'), messageId, body))
    return streamSSE(c, async (stream) => {
      for await (const event of service.observeJob(messageId)) {
        await stream.writeSSE({ data: JSON.stringify(event) })
      }
    })
  })

  // Reconnect: observe a still-running job. If it already finished, the stream
  // closes immediately and the client relies on GET /chats/:id for final state.
  routes.get('/:id/messages/:messageId/stream', async (c) => {
    const messageId = c.req.param('messageId')
    await executeChat(() => service.assertJobMessage(c.var.user.id, c.req.param('id'), messageId))
    return streamSSE(c, async (stream) => {
      for await (const event of service.observeJob(messageId)) {
        await stream.writeSSE({ data: JSON.stringify(event) })
      }
    })
  })

  return routes
}

function dispatchStream(c: Context<AuthHttpEnv>, service: ChatService, prepared: Prepared) {
  if (prepared.kind === 'chat') {
    // Chat agent streams inline: client abort cancels the model (no wasted tokens).
    return streamSSE(c, async (stream) => {
      for await (const event of service.streamReply(prepared, c.req.raw.signal)) {
        await stream.writeSSE({ data: JSON.stringify(event) })
      }
    })
  }
  // Job agent runs detached: the run continues even if this SSE connection drops.
  service.startJob(prepared)
  return streamSSE(c, async (stream) => {
    // Prepare-time notices (e.g. "chat text ignored") are emitted here, after the
    // observer is attached, so they are not lost to the detached run's early publish.
    for (const message of prepared.notices) {
      await stream.writeSSE({ data: JSON.stringify({ type: 'notice', message }) })
    }
    for await (const event of service.observeJob(prepared.assistantMessageId)) {
      await stream.writeSSE({ data: JSON.stringify(event) })
    }
  })
}
