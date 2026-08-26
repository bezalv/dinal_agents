import type {
  AttachmentAnalysis,
  ChatMessageDto,
  ChatSummaryDto,
  ChatWithMessagesDto,
  LayoutPlacement,
  LayoutUnplaced,
} from '@dinal-agents/contracts'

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

/** `analysis` — кэш vision-разбора из Attachment.analysis (CC-06): deck не платит повторно. */
export type DeckPhoto = { url: string; filename: string; analysis?: AttachmentAnalysis | null }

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
      /** Слайды, отданные упрощённо: движок не подобрал раскладку, текст сохранён. */
      simplifiedSlides: number[]
    }

// CC-06: результат /plan — спека с раскладкой скринов + предпросмотр, БЕЗ рендера.
// spec — непрозрачный JSON (контракт deck-сервиса, backend его только хранит/передаёт).
export type DeckPlanEvent =
  | { type: 'stage'; stage: string }
  | {
      type: 'planned'
      spec: unknown
      placements: LayoutPlacement[]
      unplaced: LayoutUnplaced[]
      analyses: Record<string, AttachmentAnalysis>
      usage: LlmUsage
    }

export type DeckRenderInput = {
  spec: unknown
  photos: DeckPhoto[]
  mode: 'live' | 'read'
}

/**
 * Client for the internal deck-service. `generate` streams progress (NDJSON);
 * `openArtifact` returns the produced .pptx bytes as a stream to pipe into S3.
 * CC-06: `plan` — компоновка+раскладка скринов без рендера; `renderDeck` — сборка
 * подтверждённой спеки. Tests inject a fake so they never call the real deck-service.
 */
export interface DeckClient {
  generate(input: DeckGenerateInput): AsyncIterable<DeckEvent>
  plan(input: DeckGenerateInput): AsyncIterable<DeckPlanEvent>
  renderDeck(input: DeckRenderInput): AsyncIterable<DeckEvent>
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
  /**
   * Повтор провалившегося сообщения. Расход прошлых попыток СОХРАНЯЕТСЯ: деньги за них
   * уже ушли провайдеру. `null` — сообщение уже не `failed` (кто-то повторил раньше);
   * это гарантия «один пишущий на сообщение», на которой стоит накопление расхода.
   */
  restartAssistantMessage(messageId: string, model: string): Promise<ChatMessageDto | null>
  /**
   * Завершение прогона. Расход ПРИБАВЛЯЕТСЯ к уже записанному, а не заменяет его:
   * у сборки колоды платных этапов несколько (план, затем рендер). `null` в колонке
   * значит «ещё ничего не тратили» и отличается от нуля.
   */
  completeAssistantMessage(messageId: string, update: CompleteMessageUpdate): Promise<ChatMessageDto>
  /**
   * Записать расход этапа, не меняя статус сообщения. Нужен там, где между «этап
   * оплачен» и «прогон завершён» есть работа, способная упасть: провал пишется через
   * failAssistantMessage, а он расход не сохраняет. Прибавляет, как и завершение.
   */
  addAssistantUsage(messageId: string, usage: LlmUsage): Promise<void>
  failAssistantMessage(messageId: string, input: { content: string; error: string }): Promise<ChatMessageDto>
  addInputAttachments(messageId: string, attachments: InputAttachmentInput[]): Promise<void>
  createArtifactAttachment(messageId: string, input: InputAttachmentInput): Promise<ChatMessageDto>
  /** Attachment id -> storage key for a chat the user owns (to presign download URLs). */
  getChatAttachmentKeys(userId: string, chatId: string): Promise<{ id: string; storageKey: string }[]>
  /** Startup zombie sweep: mark orphaned in-flight messages failed. Returns count. */
  failInflightMessages(reason: string): Promise<number>
  // --- CC-06: пауза предпросмотра раскладки ---
  /** Input-вложения сообщения (для кэша vision и маппинга имя файла -> attachment). */
  getInputAttachments(messageId: string): Promise<
    { id: string; filename: string; storageKey: string; contentType: string; analysis: AttachmentAnalysis | null }[]
  >
  /** Сохранить vision-разборы вложений (кэш — повторный прогон зрение не платит). */
  setAttachmentAnalyses(entries: { attachmentId: string; analysis: AttachmentAnalysis }[]): Promise<void>
  /**
   * Пауза job: статус awaiting_layout + persisted раскладка (переживает рестарт).
   * Расход сюда НЕ передаётся: он пишется через addAssistantUsage сразу по факту
   * оплаты, до всего, что может упасть по дороге к паузе.
   */
  pauseAssistantForLayout(messageId: string, pendingLayout: unknown): Promise<ChatMessageDto>
  /** Раскладка приостановленного сообщения (null — нет паузы). */
  getPendingLayout(messageId: string): Promise<unknown | null>
  /**
   * Возобновление после подтверждения: статус streaming, раскладка обновлена.
   * `null` — сообщение уже не на паузе, значит подтверждение выиграл кто-то другой.
   * Именно этот гард не даёт двум одновременным confirm-layout запустить два рендера.
   */
  resumeAssistantFromLayout(messageId: string, pendingLayout: unknown): Promise<ChatMessageDto | null>
}
