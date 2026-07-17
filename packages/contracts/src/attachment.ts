import { z } from 'zod'

export const attachmentKindSchema = z.enum(['input', 'artifact'])

/**
 * A file tied to a message. `input` — what the employee attached (.docx/.txt, photos).
 * `artifact` — what a job agent produced (.pptx). `downloadUrl` is a short-lived
 * presigned GET, issued to the chat owner when the chat is read; null otherwise.
 */
export const attachmentSchema = z.object({
  id: z.string(),
  messageId: z.string(),
  kind: attachmentKindSchema,
  filename: z.string(),
  contentType: z.string(),
  byteSize: z.number().int(),
  downloadUrl: z.string().nullable(),
  createdAt: z.string().datetime(),
})

export type AttachmentKind = z.infer<typeof attachmentKindSchema>
export type AttachmentDto = z.infer<typeof attachmentSchema>
