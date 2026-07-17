import { z } from 'zod'

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024

/** Allowed direct-upload types. Validated by MIME, not by file extension. */
export const uploadableContentTypeSchema = z.enum([
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document', // .docx
  'text/plain', // .txt
  'image/jpeg',
  'image/png',
])

export const createUploadRequestSchema = z.object({
  filename: z.string().trim().min(1).max(255),
  contentType: uploadableContentTypeSchema,
  byteSize: z.number().int().positive().max(MAX_UPLOAD_BYTES),
})

export const createUploadResponseSchema = z.object({
  key: z.string(),
  uploadUrl: z.string(),
  method: z.literal('PUT'),
  headers: z.record(z.string(), z.string()),
  contentLength: z.number().int(),
  expiresAt: z.string().datetime(),
})

export type UploadableContentType = z.infer<typeof uploadableContentTypeSchema>
export type CreateUploadRequest = z.infer<typeof createUploadRequestSchema>
export type CreateUploadResponse = z.infer<typeof createUploadResponseSchema>
