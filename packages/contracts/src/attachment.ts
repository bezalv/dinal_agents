import { z } from 'zod'

export const attachmentKindSchema = z.enum(['input', 'artifact'])

/**
 * Что мультимодальная модель (CC-06) увидела на приложенном изображении. Кэшируется
 * в `Attachment.analysis` при первом прогоне presenter-job, чтобы не платить за зрение
 * повторно. Не матчинг по имени файла — понимание содержимого.
 * - `kind` — тип картинки; `unrecognized` для битого/непонятого файла (тогда `confidence: 0`).
 * - `topic` — тема одной фразой. `numbers` — различимые ключевые числа/подписи (могут быть пусты).
 * - `confidence` — 0..1, насколько модель уверена в разборе.
 */
export const attachmentAnalysisKindSchema = z.enum([
  'dashboard',
  'crm',
  'chart',
  'photo',
  'other',
  'unrecognized',
])

export const attachmentAnalysisSchema = z.object({
  kind: attachmentAnalysisKindSchema,
  topic: z.string(),
  numbers: z.array(z.string()),
  confidence: z.number().min(0).max(1),
})

/**
 * A file tied to a message. `input` — what the employee attached (.docx/.txt, photos).
 * `artifact` — what a job agent produced (.pptx). `downloadUrl` is a short-lived
 * presigned GET, issued to the chat owner when the chat is read; null otherwise.
 * `analysis` — vision-разбор картинки (CC-06); присутствует только у проанализированных
 * изображений, отсутствует у документов/артефактов и до первого прогона.
 */
export const attachmentSchema = z.object({
  id: z.string(),
  messageId: z.string(),
  kind: attachmentKindSchema,
  filename: z.string(),
  contentType: z.string(),
  byteSize: z.number().int(),
  downloadUrl: z.string().nullable(),
  analysis: attachmentAnalysisSchema.nullable().optional(),
  createdAt: z.string().datetime(),
})

export type AttachmentKind = z.infer<typeof attachmentKindSchema>
export type AttachmentAnalysisKind = z.infer<typeof attachmentAnalysisKindSchema>
export type AttachmentAnalysis = z.infer<typeof attachmentAnalysisSchema>
export type AttachmentDto = z.infer<typeof attachmentSchema>
