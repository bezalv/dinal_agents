import { agentsListResponseSchema, apiErrorSchema } from '@dinal-agents/contracts'
import { createRoute, OpenAPIHono } from '@hono/zod-openapi'
import type { MiddlewareHandler } from 'hono'

import { validationErrorHook } from '../../../http/errors'
import type { AuthHttpEnv } from '../../auth'
import { toAgentDto } from '../domain/agent'
import { listAgents } from '../registry'

const agentsListResponseContent = {
  'application/json': {
    schema: agentsListResponseSchema,
  },
}

const errorResponseContent = {
  'application/json': {
    schema: apiErrorSchema,
  },
}

const listAgentsRoute = createRoute({
  method: 'get',
  path: '/',
  responses: {
    200: { content: agentsListResponseContent, description: 'Agents available to the current user' },
    401: { content: errorResponseContent, description: 'Invalid access token' },
  },
})

type CreateAgentsRoutesOptions = {
  requireAuth: MiddlewareHandler<AuthHttpEnv>
}

export function createAgentsRoutes({ requireAuth }: CreateAgentsRoutesOptions) {
  const routes = new OpenAPIHono<AuthHttpEnv>({ defaultHook: validationErrorHook })

  routes.use('*', requireAuth)
  routes.openapi(listAgentsRoute, (c) => {
    return c.json({ agents: listAgents().map(toAgentDto) }, 200)
  })

  return routes
}
