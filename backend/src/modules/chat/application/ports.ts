import type { ChatMessageDto, ChatSummaryDto, ChatWithMessagesDto } from '@dinal-agents/contracts'

import type { ModelMessage } from '../domain/message'

export type LlmUsage = {
  promptTokens: number | null
  completionTokens: number | null
  costRub: number | null
}

export type LlmStreamChunk = { type: 'token'; text: string } | { type: 'done'; usage: LlmUsage }

export type LlmStreamParams = {
  model: string
  messages: ModelMessage[]
  signal?: AbortSignal
}

/**
 * Model-provider port. The polza implementation lives in infrastructure; tests
 * inject a deterministic fake so they never spend real money.
 */
export interface LlmProvider {
  stream(params: LlmStreamParams): AsyncIterable<LlmStreamChunk>
}

/** The slice of an agent the chat service needs. Keeps application free of the agents module. */
export type ChatAgent = {
  slug: string
  kind: 'chat' | 'job'
  model: string
  systemPrompt: string
  availability: 'available' | 'coming_soon'
  contextWindowMessages: number
}

export type AgentLookup = (slug: string) => ChatAgent | undefined

// --- Deck-service (job agent: presentation generator) ---

export type DeckPhoto = { url: string; filename: string }

export type DeckGenerateInput = {
  document?: { url: string; filename: string }
  text?: string
  photos: DeckPhoto[]
  mode: 'live' | 'read'
}

export type DeckEvent =
  | { type: 'stage'; stage: string }
  | {
      type: 'done'
      artifactId: string
      byteSize: number
      slides: number
      usage: LlmUsage
      missingPhotos: string[]
    }

/**
 * Client for the internal deck-service. `generate` streams progress (NDJSON);
 * `openArtifact` returns the produced .pptx bytes as a stream to pipe into S3.
 * Tests inject a fake so they never call the real deck-service.
 */
export interface DeckClient {
  generate(input: DeckGenerateInput): AsyncIterable<DeckEvent>
  openArtifact(artifactId: string): Promise<ReadableStream<Uint8Array>>
}

/** Storage the job runner needs (presign downloads, stream artifact into S3). */
export interface AttachmentStorage {
  presignDownload(storageKey: string): Promise<string>
  putArtifact(input: {
    ownerId: string
    filename: string
    contentType: string
    byteSize: number
    body: ReadableStream<Uint8Array>
  }): Promise<{ storageKey: string }>
}

export type InputAttachmentInput = {
  filename: string
  contentType: string
  byteSize: number
  storageKey: string
}

export type CompleteMessageUpdate = {
  content: string
  promptTokens: number | null
  completionTokens: number | null
  costRub: number | null
}

export interface ChatRepository {
  createChat(input: { userId: string; agentSlug: string; title: string }): Promise<ChatWithMessagesDto>
  listChatsByUser(userId: string): Promise<ChatSummaryDto[]>
  getChatForUser(userId: string, chatId: string): Promise<ChatWithMessagesDto | null>
  renameChatForUser(userId: string, chatId: string, title: string): Promise<ChatWithMessagesDto | null>
  deleteChatForUser(userId: string, chatId: string): Promise<boolean>
  appendUserMessage(input: { chatId: string; content: string; title?: string }): Promise<ChatMessageDto>
  startAssistantMessage(input: { chatId: string; model: string }): Promise<ChatMessageDto>
  restartAssistantMessage(messageId: string, model: string): Promise<ChatMessageDto>
  completeAssistantMessage(messageId: string, update: CompleteMessageUpdate): Promise<ChatMessageDto>
  failAssistantMessage(messageId: string, input: { content: string; error: string }): Promise<ChatMessageDto>
  addInputAttachments(messageId: string, attachments: InputAttachmentInput[]): Promise<void>
  createArtifactAttachment(messageId: string, input: InputAttachmentInput): Promise<ChatMessageDto>
  /** Attachment id -> storage key for a chat the user owns (to presign download URLs). */
  getChatAttachmentKeys(userId: string, chatId: string): Promise<{ id: string; storageKey: string }[]>
  /** Startup zombie sweep: mark orphaned in-flight messages failed. Returns count. */
  failInflightMessages(reason: string): Promise<number>
}
