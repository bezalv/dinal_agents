import type { MiddlewareHandler } from 'hono'

import type { AuthHttpEnv } from '../auth'
import { createAgentsRoutes } from './transport/routes'

type CreateAgentsModuleOptions = {
  requireAuth: MiddlewareHandler<AuthHttpEnv>
}

export function createAgentsModule({ requireAuth }: CreateAgentsModuleOptions) {
  return {
    routes: createAgentsRoutes({ requireAuth }),
  }
}

export { getAgent, listAgents } from './registry'
export type { Agent } from './domain/agent'
