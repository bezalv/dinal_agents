import type { MiddlewareHandler } from 'hono'

import type { StorageService } from '../../storage/service'
import type { AuthHttpEnv } from '../auth'
import { createUploadsRoutes } from './transport/routes'

type CreateUploadsModuleOptions = {
  requireAuth: MiddlewareHandler<AuthHttpEnv>
  storage: StorageService | null
}

export function createUploadsModule({ requireAuth, storage }: CreateUploadsModuleOptions) {
  return {
    routes: createUploadsRoutes({ requireAuth, storage }),
  }
}
