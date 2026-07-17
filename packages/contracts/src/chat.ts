import { z } from 'zod'

import { attachmentSchema } from './attachment'

export const messageRoleSchema = z.enum(['user', 'assistant'])
export const messageStatusSchema = z.enum(['pending', 'streaming', 'completed', 'failed'])

export const chatMessageSchema = z.object({
  id: z.string(),
  chatId: z.string(),
  role: messageRoleSchema,
  content: z.string(),
  status: messageStatusSchema,
  model: z.string().nullable(),
  promptTokens: z.number().int().nullable(),
  completionTokens: z.number().int().nullable(),
  costRub: z.number().nullable(),
  error: z.string().nullable(),
  attachments: z.array(attachmentSchema),
  createdAt: z.string().datetime(),
})

export const chatSummarySchema = z.object({
  id: z.string(),
  agentSlug: z.string(),
  title: z.string(),
  createdAt: z.string().datetime(),
  updatedAt: z.string().datetime(),
})

export const chatWithMessagesSchema = chatSummarySchema.extend({
  messages: z.array(chatMessageSchema),
})

export const chatsListResponseSchema = z.object({
  chats: z.array(chatSummarySchema),
})

export const chatDetailResponseSchema = z.object({
  chat: chatWithMessagesSchema,
})

export const createChatRequestSchema = z.object({
  agentSlug: z.string().trim().min(1),
})

export const renameChatRequestSchema = z.object({
  title: z.string().trim().min(1).max(200),
})

/** Attachment reference sent with a message: the S3 key issued by the upload presign. */
export const sendMessageAttachmentSchema = z.object({
  key: z.string().min(1),
  filename: z.string().trim().min(1).max(255),
  contentType: z.string().min(1),
  byteSize: z.number().int().positive(),
})

// content is optional at the contract level: a job agent (presenter) may receive only
// a document attachment. The backend enforces per-agent rules ("content or document").
export const sendMessageRequestSchema = z.object({
  content: z.string().trim().max(32_000).optional(),
  attachments: z.array(sendMessageAttachmentSchema).max(21).optional(),
})

export const chatStreamUsageSchema = z.object({
  promptTokens: z.number().int().nullable(),
  completionTokens: z.number().int().nullable(),
  costRub: z.number().nullable(),
})

// Server-sent events streamed from POST /api/chats/:id/messages (and its retry).
// The client and server MUST parse the same shape.
// - token: chat agent text chunk.
// - stage: job agent progress step (извлекаю → структурирую → собираю).
// - notice: non-fatal warning (e.g. which photos were not matched by name).
// - artifact: a produced file (job agent) with a short-lived download URL.
// - done: terminal success (carries usage). error: terminal failure.
export const chatStreamEventSchema = z.discriminatedUnion('type', [
  z.object({ type: z.literal('token'), text: z.string() }),
  z.object({ type: z.literal('stage'), stage: z.string(), label: z.string() }),
  z.object({ type: z.literal('notice'), message: z.string() }),
  z.object({ type: z.literal('artifact'), attachment: attachmentSchema, downloadUrl: z.string() }),
  z.object({ type: z.literal('done'), messageId: z.string(), usage: chatStreamUsageSchema }),
  z.object({ type: z.literal('error'), message: z.string() }),
])

export type MessageRole = z.infer<typeof messageRoleSchema>
export type MessageStatus = z.infer<typeof messageStatusSchema>
export type ChatMessageDto = z.infer<typeof chatMessageSchema>
export type ChatSummaryDto = z.infer<typeof chatSummarySchema>
export type ChatWithMessagesDto = z.infer<typeof chatWithMessagesSchema>
export type ChatsListResponse = z.infer<typeof chatsListResponseSchema>
export type ChatDetailResponse = z.infer<typeof chatDetailResponseSchema>
export type CreateChatRequest = z.infer<typeof createChatRequestSchema>
export type RenameChatRequest = z.infer<typeof renameChatRequestSchema>
export type SendMessageAttachment = z.infer<typeof sendMessageAttachmentSchema>
export type SendMessageRequest = z.infer<typeof sendMessageRequestSchema>
export type ChatStreamUsage = z.infer<typeof chatStreamUsageSchema>
export type ChatStreamEvent = z.infer<typeof chatStreamEventSchema>
