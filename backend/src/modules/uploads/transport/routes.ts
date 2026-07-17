import { apiErrorSchema, createUploadRequestSchema, createUploadResponseSchema } from '@dinal-agents/contracts'
import { createRoute, OpenAPIHono } from '@hono/zod-openapi'
import type { MiddlewareHandler } from 'hono'

import { AppError, validationErrorHook } from '../../../http/errors'
import { createStorageObjectKey, type StorageService } from '../../../storage/service'
import type { AuthHttpEnv } from '../../auth'

const jsonContent = <T>(schema: T) => ({ 'application/json': { schema } })
const errorResponseContent = jsonContent(apiErrorSchema)

const createUploadRoute = createRoute({
  method: 'post',
  path: '/',
  request: { body: { content: jsonContent(createUploadRequestSchema) } },
  responses: {
    201: { content: jsonContent(createUploadResponseSchema), description: 'Presigned direct upload' },
    401: { content: errorResponseContent, description: 'Invalid access token' },
    422: { content: errorResponseContent, description: 'Unsupported file type or size' },
    503: { content: errorResponseContent, description: 'File storage is not configured' },
  },
})

type CreateUploadsRoutesOptions = {
  requireAuth: MiddlewareHandler<AuthHttpEnv>
  storage: StorageService | null
}

export function createUploadsRoutes({ requireAuth, storage }: CreateUploadsRoutesOptions) {
  const routes = new OpenAPIHono<AuthHttpEnv>({ defaultHook: validationErrorHook })

  routes.use('*', requireAuth)
  routes.openapi(createUploadRoute, async (c) => {
    if (!storage) {
      throw new AppError(503, 'INTERNAL_ERROR', 'Хранилище файлов не настроено.')
    }
    const { filename, contentType, byteSize } = c.req.valid('json')
    // Key is namespaced by user id so a message cannot later reference another
    // user's uploaded object; the original filename is kept separately on the
    // Attachment row (photo matching in deck-service is by original name).
    const key = createStorageObjectKey({ namespace: 'attachments', ownerId: c.var.user.id, filename })
    const upload = await storage.createUploadUrl({ key, contentType, byteSize, visibility: 'private' })

    return c.json(
      {
        key: upload.key,
        uploadUrl: upload.uploadUrl,
        method: upload.method,
        headers: upload.headers,
        contentLength: upload.contentLength,
        expiresAt: upload.expiresAt,
      },
      201,
    )
  })

  return routes
}
