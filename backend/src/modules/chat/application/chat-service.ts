import type {
  AttachmentAnalysis,
  ChatDetailResponse,
  ChatMessageDto,
  ChatStreamEvent,
  ChatSummaryDto,
  ConfirmLayoutRequest,
  LayoutPlacement,
  LayoutUnplaced,
  SendMessageAttachment,
} from '@dinal-agents/contracts'

import { ChatFailure } from '../domain/errors'
import { applyLayoutEdits } from '../domain/layout'
import { buildModelMessages, deriveTitle, type HistoryMessage, type ModelMessage } from '../domain/message'
import type { JobRegistry } from './job-registry'
import type {
  AgentLookup,
  AttachmentStorage,
  ChatAgent,
  ChatRepository,
  DeckClient,
  DeckEvent,
  DeckGenerateInput,
  DeckPlanEvent,
  InputAttachmentInput,
  LlmProvider,
  LlmUsage,
} from './ports'

const STREAM_INTERRUPTED_MESSAGE = 'Генерация прервана. Попробуйте повторить.'
const PROVIDER_ERROR_MESSAGE = 'Не удалось получить ответ модели. Попробуйте повторить.'
const DECK_ERROR_MESSAGE = 'Не получилось собрать презентацию, мы уже разбираемся.'
const PPTX_CONTENT_TYPE = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
const DOCUMENT_TYPES = new Set([
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  'text/plain',
])
const PHOTO_TYPES = new Set(['image/jpeg', 'image/png'])

// Что сотрудник видит вместо пустого экрана, пока идёт сборка. Названия — про то, что
// происходит с ЕГО материалом, а не про внутренние шаги пайплайна: «Извлекаю текст» и
// «Компоную» не говорят человеку ничего (CC-26: 82 секунды тишины на живом прогоне).
const STAGE_LABELS: Record<string, string> = {
  extract: 'Читаю документ',
  analyze: 'Смотрю фото',
  compose: 'Продумываю структуру',
  render: 'Собираю слайды',
  finalize: 'Сохраняю файл',
}

type DeckDoneEvent = Extract<DeckEvent, { type: 'done' }>

/**
 * Расход сообщения для события `done` — из записанной строки, а не из последнего этапа.
 *
 * Колонки накапливают все оплаченные этапы, поэтому дельта провайдера уже не равна
 * итогу: у колоды этапов минимум два, а после «Повторить» к ним добавляются прошлые
 * попытки. Один источник на оба места, где событие рождается.
 */
function messageUsage(message: ChatMessageDto): LlmUsage {
  return {
    promptTokens: message.promptTokens,
    completionTokens: message.completionTokens,
    costRub: message.costRub,
  }
}

/** Input-фото сообщения: соответствие имени файла вложению + кэш vision-разбора. */
type PhotoRef = {
  attachmentId: string
  filename: string
  storageKey: string
  analysis: AttachmentAnalysis | null
}

/** Persisted-раскладка паузы (Message.pendingLayout). Форма внутренняя, наружу не выходит. */
type PendingLayout = {
  spec: unknown
  placements: LayoutPlacement[]
  unplaced: LayoutUnplaced[]
  mode: 'live' | 'read'
  photos: { attachmentId: string; filename: string; storageKey: string }[]
}

export type PreparedChat = {
  kind: 'chat'
  assistantMessageId: string
  model: string
  modelMessages: ModelMessage[]
}

export type PreparedJob = {
  kind: 'job'
  assistantMessageId: string
  deckInput: DeckGenerateInput
  ownerId: string
  /** CC-06: фото-вложения (для кэша vision и маппинга имя -> attachment). */
  photoRefs: PhotoRef[]
  /** Non-fatal warnings surfaced before generation (e.g. chat text ignored). */
  notices: string[]
}

export type Prepared = PreparedChat | PreparedJob

export type SendInput = {
  content?: string
  attachments?: SendMessageAttachment[]
}

type ChatServiceDependencies = {
  repository: ChatRepository
  provider: LlmProvider
  getAgent: AgentLookup
  jobRegistry: JobRegistry
  deckClient: DeckClient | null
  attachmentStorage: AttachmentStorage | null
  artifactMaxBytes: number
  maxPhotos: number
}

export class ChatService {
  constructor(private readonly dependencies: ChatServiceDependencies) {}

  listChats(userId: string): Promise<ChatSummaryDto[]> {
    return this.dependencies.repository.listChatsByUser(userId)
  }

  async createChat(userId: string, agentSlug: string): Promise<ChatDetailResponse> {
    const agent = this.requireAvailableAgent(agentSlug)
    const chat = await this.dependencies.repository.createChat({ userId, agentSlug: agent.slug, title: 'Новый чат' })
    return { chat }
  }

  async getChat(userId: string, chatId: string): Promise<ChatDetailResponse> {
    const chat = await this.dependencies.repository.getChatForUser(userId, chatId)
    if (!chat) throw this.notFound()
    await this.enrichDownloadUrls(userId, chatId, chat.messages)
    return { chat }
  }

  async renameChat(userId: string, chatId: string, title: string): Promise<ChatDetailResponse> {
    const chat = await this.dependencies.repository.renameChatForUser(userId, chatId, title)
    if (!chat) throw this.notFound()
    await this.enrichDownloadUrls(userId, chatId, chat.messages)
    return { chat }
  }

  async deleteChat(userId: string, chatId: string): Promise<void> {
    const deleted = await this.dependencies.repository.deleteChatForUser(userId, chatId)
    if (!deleted) throw this.notFound()
  }

  /**
   * Validate + persist the user message and a fresh assistant message, then return a
   * plan the transport dispatches on: a chat agent streams inline (tied to the request,
   * client abort cancels it); a job agent runs detached and is observed. Throws before
   * any stream opens so failures surface as JSON errors.
   */
  async prepareMessage(userId: string, chatId: string, input: SendInput): Promise<Prepared> {
    const chat = await this.dependencies.repository.getChatForUser(userId, chatId)
    if (!chat) throw this.notFound()
    const agent = this.requireAvailableAgent(chat.agentSlug)
    const content = (input.content ?? '').trim()

    if (agent.kind === 'job') {
      return this.prepareJob(userId, chatId, agent, content, input.attachments ?? [], chat.messages.length === 0)
    }
    return this.prepareChat(chatId, agent, content, chat.messages)
  }

  /** Re-run a failed assistant message (chat regenerates text; job re-runs the deck). */
  async prepareRetry(userId: string, chatId: string, messageId: string): Promise<Prepared> {
    const chat = await this.dependencies.repository.getChatForUser(userId, chatId)
    if (!chat) throw this.notFound()

    const index = chat.messages.findIndex((message) => message.id === messageId)
    const target = index >= 0 ? chat.messages[index] : undefined
    if (!target || target.role !== 'assistant' || target.status !== 'failed') {
      throw new ChatFailure('message_not_retryable', 'Это сообщение нельзя повторить.')
    }
    const agent = this.requireAvailableAgent(chat.agentSlug)

    // Проверка статуса выше сделана по прочитанному снимку чата; захват прогона решает
    // сама запись (restartAssistantMessage). Проигравший гонку получает тот же отказ,
    // что и при обычной попытке повторить неповторяемое сообщение.
    const notRetryable = () => new ChatFailure('message_not_retryable', 'Это сообщение нельзя повторить.')

    if (agent.kind === 'job') {
      const userMessage = this.precedingUserMessage(chat.messages, index)
      const { deckInput, photoRefs } = await this.buildDeckInputForRetry(userId, chatId, userMessage)
      const restarted = await this.dependencies.repository.restartAssistantMessage(messageId, agent.model)
      if (!restarted) throw notRetryable()
      return { kind: 'job', assistantMessageId: messageId, deckInput, ownerId: userId, photoRefs, notices: [] }
    }

    const history = this.historyForModel(chat.messages.slice(0, index))
    const restarted = await this.dependencies.repository.restartAssistantMessage(messageId, agent.model)
    if (!restarted) throw notRetryable()
    return {
      kind: 'chat',
      assistantMessageId: restarted.id,
      model: agent.model,
      modelMessages: buildModelMessages(agent.systemPrompt, history, agent.contextWindowMessages),
    }
  }

  private async prepareChat(
    chatId: string,
    agent: ChatAgent,
    content: string,
    priorMessages: readonly ChatMessageDto[],
  ): Promise<PreparedChat> {
    if (content.length === 0) throw new ChatFailure('input_required', 'Введите сообщение.')
    const title = priorMessages.length === 0 ? deriveTitle(content) : undefined
    const userMessage = await this.dependencies.repository.appendUserMessage({ chatId, content, title })
    const history: HistoryMessage[] = [
      ...this.historyForModel(priorMessages),
      { role: 'user', content: userMessage.content },
    ]
    const assistant = await this.dependencies.repository.startAssistantMessage({ chatId, model: agent.model })
    return {
      kind: 'chat',
      assistantMessageId: assistant.id,
      model: agent.model,
      modelMessages: buildModelMessages(agent.systemPrompt, history, agent.contextWindowMessages),
    }
  }

  private async prepareJob(
    userId: string,
    chatId: string,
    agent: ChatAgent,
    content: string,
    attachments: SendMessageAttachment[],
    isFirstMessage: boolean,
  ): Promise<PreparedJob> {
    const { attachmentStorage } = this.requireDeck()
    const { document, photos } = this.classifyAttachments(userId, attachments)
    if (content.length === 0 && !document) {
      throw new ChatFailure('input_required', 'Приложите документ (.docx/.txt) или впишите текст.')
    }

    // The composer takes one text source. If a document is attached, it wins —
    // but we never silently drop the user's chat text: warn that it was ignored.
    const notices: string[] = []
    if (document && content.length > 0) {
      notices.push('Текст в чате проигнорирован: материал для презентации взят из приложенного документа.')
    }

    const title = isFirstMessage ? deriveTitle(document ? document.filename : content || 'Презентация') : undefined
    const userMessage = await this.dependencies.repository.appendUserMessage({ chatId, content, title })
    await this.dependencies.repository.addInputAttachments(userMessage.id, [...(document ? [document] : []), ...photos])

    // CC-06: id вложений нужны для кэша vision (Attachment.analysis) и маппинга
    // «имя файла -> вложение» в предпросмотре. Свежее сообщение — кэш ещё пуст.
    const stored = await this.dependencies.repository.getInputAttachments(userMessage.id)
    const photoRefs: PhotoRef[] = stored
      .filter((attachment) => PHOTO_TYPES.has(attachment.contentType))
      .map((attachment) => ({
        attachmentId: attachment.id,
        filename: attachment.filename,
        storageKey: attachment.storageKey,
        analysis: attachment.analysis,
      }))

    const deckInput = await this.buildDeckInput(attachmentStorage, document, content, photoRefs)
    const assistant = await this.dependencies.repository.startAssistantMessage({ chatId, model: agent.model })
    return { kind: 'job', assistantMessageId: assistant.id, deckInput, ownerId: userId, photoRefs, notices }
  }

  /** Stream a chat-agent reply (tied to the request; client abort cancels the model). */
  async *streamReply(prepared: PreparedChat, signal?: AbortSignal): AsyncGenerator<ChatStreamEvent> {
    const { assistantMessageId, model, modelMessages } = prepared
    let accumulated = ''
    try {
      for await (const chunk of this.dependencies.provider.stream({ model, messages: modelMessages, signal })) {
        if (chunk.type === 'token') {
          accumulated += chunk.text
          yield { type: 'token', text: chunk.text }
          continue
        }
        const completed = await this.dependencies.repository.completeAssistantMessage(assistantMessageId, {
          content: accumulated,
          promptTokens: chunk.usage.promptTokens,
          completionTokens: chunk.usage.completionTokens,
          costRub: chunk.usage.costRub,
        })
        // Отдаём то же число, что легло в базу, а не дельту провайдера: колонки теперь
        // НАКАПЛИВАЮТ, и повтор поверх частично оплаченной попытки их не обнуляет.
        yield { type: 'done', messageId: completed.id, usage: messageUsage(completed) }
        return
      }
      const completed = await this.dependencies.repository.completeAssistantMessage(assistantMessageId, {
        content: accumulated,
        promptTokens: null,
        completionTokens: null,
        costRub: null,
      })
      yield { type: 'done', messageId: completed.id, usage: messageUsage(completed) }
    } catch (error) {
      const message = isAbortError(error, signal) ? STREAM_INTERRUPTED_MESSAGE : PROVIDER_ERROR_MESSAGE
      await this.dependencies.repository.failAssistantMessage(assistantMessageId, { content: accumulated, error: message })
      yield { type: 'error', message }
    }
  }

  /**
   * Start a detached job run. Returns immediately; the work continues even if the
   * client disconnects. Events are published to the registry for SSE observers.
   */
  startJob(prepared: PreparedJob): void {
    this.dependencies.jobRegistry.start(prepared.assistantMessageId)
    void this.runJob(prepared)
  }

  observeJob(messageId: string): AsyncIterable<ChatStreamEvent> {
    return this.dependencies.jobRegistry.observe(messageId)
  }

  isJobRunning(messageId: string): boolean {
    return this.dependencies.jobRegistry.isRunning(messageId)
  }

  /** Ownership check for the reconnect stream endpoint. */
  async assertJobMessage(userId: string, chatId: string, messageId: string): Promise<void> {
    const chat = await this.dependencies.repository.getChatForUser(userId, chatId)
    if (!chat || !chat.messages.some((message) => message.id === messageId && message.role === 'assistant')) {
      throw this.notFound()
    }
  }

  private async runJob(prepared: PreparedJob): Promise<void> {
    // CC-06: со скринами job двухфазный — план + пауза предпросмотра; без них
    // прежний одношаговый generate (нечего подтверждать).
    if (prepared.deckInput.photos.length > 0) return this.runPlanJob(prepared)
    const { assistantMessageId, deckInput, ownerId } = prepared
    const registry = this.dependencies.jobRegistry
    try {
      const { deckClient } = this.requireDeck()
      let done: DeckDoneEvent | undefined
      for await (const event of deckClient.generate(deckInput)) {
        if (event.type === 'stage') {
          registry.publish(assistantMessageId, { type: 'stage', stage: event.stage, label: stageLabel(event.stage) })
          continue
        }
        done = event
      }
      if (!done) throw new Error('deck-service не вернул результат')
      await this.finalizeDeckDone(assistantMessageId, ownerId, done)
    } catch (error) {
      const message = jobErrorMessage(error)
      await this.dependencies.repository.failAssistantMessage(assistantMessageId, { content: '', error: message })
      registry.publish(assistantMessageId, { type: 'error', message })
    } finally {
      registry.finish(assistantMessageId)
    }
  }

  /**
   * CC-06 Фаза A job'а: deck `/plan` -> кэш vision в Attachment.analysis -> пауза
   * `awaiting_layout` с persisted-раскладкой -> событие `layout_preview`. Прогон
   * НЕ завершён (сообщение не completed) — ждёт confirm-layout; обрыв вкладки и
   * рестарт backend раскладку не теряют (она в БД).
   */
  private async runPlanJob(prepared: PreparedJob): Promise<void> {
    const { assistantMessageId, deckInput, photoRefs } = prepared
    const registry = this.dependencies.jobRegistry
    try {
      const { deckClient } = this.requireDeck()
      let planned: Extract<DeckPlanEvent, { type: 'planned' }> | undefined
      for await (const event of deckClient.plan(deckInput)) {
        if (event.type === 'stage') {
          registry.publish(assistantMessageId, { type: 'stage', stage: event.stage, label: stageLabel(event.stage) })
          continue
        }
        planned = event
      }
      if (!planned) throw new Error('deck-service не вернул раскладку')

      // План оплачен — записываем расход прежде всего остального. Ниже идут сохранение
      // vision-разборов и пауза, и любое их падение уходит в failAssistantMessage,
      // который расход не пишет. Тот же порядок, что и в finalizeDeckDone.
      await this.dependencies.repository.addAssistantUsage(assistantMessageId, planned.usage)

      // Кэш vision: сохраняем разборы только у вложений, где их ещё не было.
      const analysisEntries = photoRefs
        .filter((photo) => !photo.analysis && planned!.analyses[photo.filename])
        .map((photo) => ({ attachmentId: photo.attachmentId, analysis: planned!.analyses[photo.filename]! }))
      await this.dependencies.repository.setAttachmentAnalyses(analysisEntries)

      const pendingLayout: PendingLayout = {
        spec: planned.spec,
        placements: planned.placements,
        unplaced: planned.unplaced,
        mode: deckInput.mode,
        photos: photoRefs.map((photo) => ({
          attachmentId: photo.attachmentId,
          filename: photo.filename,
          storageKey: photo.storageKey,
        })),
      }
      await this.dependencies.repository.pauseAssistantForLayout(assistantMessageId, pendingLayout)
      registry.publish(assistantMessageId, {
        type: 'layout_preview',
        placements: planned.placements,
        unplaced: planned.unplaced,
      })
    } catch (error) {
      const message = jobErrorMessage(error)
      await this.dependencies.repository.failAssistantMessage(assistantMessageId, { content: '', error: message })
      registry.publish(assistantMessageId, { type: 'error', message })
    } finally {
      registry.finish(assistantMessageId)
    }
  }

  /** Предпросмотр приостановленной раскладки (для восстановления после обрыва вкладки). */
  async getLayout(
    userId: string,
    chatId: string,
    messageId: string,
  ): Promise<{ placements: LayoutPlacement[]; unplaced: LayoutUnplaced[] }> {
    await this.assertJobMessage(userId, chatId, messageId)
    const layout = (await this.dependencies.repository.getPendingLayout(messageId)) as PendingLayout | null
    if (!layout) throw new ChatFailure('layout_not_pending', 'Раскладка не ждёт подтверждения.')
    return { placements: layout.placements, unplaced: layout.unplaced }
  }

  /**
   * Подтверждение раскладки (CC-06): применить правки сотрудника к спеке и запустить
   * детачнутый рендер. Возвращается сразу после старта — транспорт подписывает клиента
   * на события через observeJob (как обычный job).
   */
  async confirmLayout(
    userId: string,
    chatId: string,
    messageId: string,
    request: ConfirmLayoutRequest,
  ): Promise<void> {
    await this.assertJobMessage(userId, chatId, messageId)
    const layout = (await this.dependencies.repository.getPendingLayout(messageId)) as PendingLayout | null
    if (!layout) throw new ChatFailure('layout_not_pending', 'Раскладка не ждёт подтверждения.')

    const spec = applyLayoutEdits(layout.spec, request)
    // Снятие паузы — оно же захват прогона: рендер запускает только тот запрос, который
    // перевёл сообщение из awaiting_layout. Двойной клик или вторая вкладка получают
    // тот же 409, что и подтверждение уже собранной колоды.
    const resumed = await this.dependencies.repository.resumeAssistantFromLayout(messageId, { ...layout, spec })
    if (!resumed) throw new ChatFailure('layout_not_pending', 'Раскладка не ждёт подтверждения.')

    this.dependencies.jobRegistry.start(messageId)
    void this.runRenderJob(messageId, userId, spec, layout)
  }

  /** CC-06 Фаза B job'а: рендер подтверждённой спеки -> артефакт (как одношаговый job). */
  private async runRenderJob(
    assistantMessageId: string,
    ownerId: string,
    spec: unknown,
    layout: PendingLayout,
  ): Promise<void> {
    const registry = this.dependencies.jobRegistry
    try {
      const { deckClient, attachmentStorage } = this.requireDeck()
      const photos = await Promise.all(
        layout.photos.map(async (photo) => ({
          url: await attachmentStorage.presignDownload(photo.storageKey),
          filename: photo.filename,
        })),
      )
      let done: DeckDoneEvent | undefined
      for await (const event of deckClient.renderDeck({ spec, photos, mode: layout.mode })) {
        if (event.type === 'stage') {
          registry.publish(assistantMessageId, { type: 'stage', stage: event.stage, label: stageLabel(event.stage) })
          continue
        }
        done = event
      }
      if (!done) throw new Error('deck-service не вернул результат')
      await this.finalizeDeckDone(assistantMessageId, ownerId, done)
    } catch (error) {
      const message = jobErrorMessage(error)
      await this.dependencies.repository.failAssistantMessage(assistantMessageId, { content: '', error: message })
      registry.publish(assistantMessageId, { type: 'error', message })
    } finally {
      registry.finish(assistantMessageId)
    }
  }

  /** Общий финал job'а: размер -> notices -> артефакт в S3 -> completed -> события. */
  private async finalizeDeckDone(assistantMessageId: string, ownerId: string, done: DeckDoneEvent): Promise<void> {
    const registry = this.dependencies.jobRegistry
    const { deckClient, attachmentStorage } = this.requireDeck()
    // Пришёл done — рендер уже оплачен. Всё, что ниже (проверка размера, выгрузка в
    // S3, вложение), может упасть, а провал уходит в failAssistantMessage, который
    // расход не пишет. Фиксируем здесь, иначе отбракованная колода уносит с собой
    // потраченные деньги, и «Повторить» платит за них второй раз.
    await this.dependencies.repository.addAssistantUsage(assistantMessageId, done.usage)
    if (done.byteSize > this.dependencies.artifactMaxBytes) {
      throw new Error('Готовая презентация превышает допустимый размер.')
    }
    if (done.simplifiedSlides.length > 0) {
      // Колода отдаётся целиком, но брак не выдаётся молча: сотрудник должен знать,
      // какой слайд движок не разложил, чтобы поправить его руками за минуту (CC-33).
      const list = done.simplifiedSlides.join(', ')
      const many = done.simplifiedSlides.length > 1
      registry.publish(assistantMessageId, {
        type: 'notice',
        message: `${many ? 'Слайды' : 'Слайд'} ${list} ${many ? 'собраны' : 'собран'} упрощённо — `
          + 'текст на месте, но раскладку подобрать не удалось.',
      })
    }
    if (done.missingPhotos.length > 0) {
      registry.publish(assistantMessageId, {
        type: 'notice',
        message: `Не нашлись фото по имени: ${done.missingPhotos.join(', ')}. Колода собрана без них.`,
      })
    }

    registry.publish(assistantMessageId, { type: 'stage', stage: 'finalize', label: stageLabel('finalize') })
    const body = await deckClient.openArtifact(done.artifactId)
    const { storageKey } = await attachmentStorage.putArtifact({
      ownerId,
      filename: 'deck.pptx',
      contentType: PPTX_CONTENT_TYPE,
      byteSize: done.byteSize,
      body,
    })
    const message = await this.dependencies.repository.createArtifactAttachment(assistantMessageId, {
      filename: 'deck.pptx',
      contentType: PPTX_CONTENT_TYPE,
      byteSize: done.byteSize,
      storageKey,
    })
    const completed = await this.dependencies.repository.completeAssistantMessage(assistantMessageId, {
      content: `Готово: ${done.slides} слайд(ов).`,
      // Расход рендера уже записан выше; здесь остаются только текст и статус.
      promptTokens: null,
      completionTokens: null,
      costRub: null,
    })

    const artifact = message.attachments.find((attachment) => attachment.kind === 'artifact')
    if (artifact) {
      const downloadUrl = await attachmentStorage.presignDownload(storageKey)
      registry.publish(assistantMessageId, { type: 'artifact', attachment: { ...artifact, downloadUrl }, downloadUrl })
    }
    registry.publish(assistantMessageId, {
      type: 'done',
      messageId: assistantMessageId,
      usage: messageUsage(completed),
    })
  }

  private classifyAttachments(userId: string, attachments: SendMessageAttachment[]) {
    const documents: InputAttachmentInput[] = []
    const photos: InputAttachmentInput[] = []
    for (const attachment of attachments) {
      if (!attachment.key.startsWith(`attachments/${userId}/`)) {
        throw new ChatFailure('invalid_attachment', 'Недопустимое вложение.')
      }
      const row: InputAttachmentInput = {
        filename: attachment.filename,
        contentType: attachment.contentType,
        byteSize: attachment.byteSize,
        storageKey: attachment.key,
      }
      if (DOCUMENT_TYPES.has(attachment.contentType)) documents.push(row)
      else if (PHOTO_TYPES.has(attachment.contentType)) photos.push(row)
      else throw new ChatFailure('invalid_attachment', `Тип файла не поддерживается: ${attachment.filename}`)
    }
    if (documents.length > 1) throw new ChatFailure('invalid_attachment', 'Приложите только один документ.')
    if (photos.length > this.dependencies.maxPhotos) {
      throw new ChatFailure('invalid_attachment', `Слишком много фото (максимум ${this.dependencies.maxPhotos}).`)
    }
    return { document: documents[0], photos }
  }

  private async buildDeckInput(
    storage: AttachmentStorage,
    document: InputAttachmentInput | undefined,
    content: string,
    photoRefs: PhotoRef[],
  ): Promise<DeckGenerateInput> {
    const photoInputs = await Promise.all(
      photoRefs.map(async (photo) => ({
        url: await storage.presignDownload(photo.storageKey),
        filename: photo.filename,
        // Кэш vision — deck не платит за зрение повторно (CC-06).
        analysis: photo.analysis,
      })),
    )
    if (document) {
      return {
        document: { url: await storage.presignDownload(document.storageKey), filename: document.filename },
        photos: photoInputs,
        mode: 'live',
      }
    }
    return { text: content, photos: photoInputs, mode: 'live' }
  }

  private async buildDeckInputForRetry(
    userId: string,
    chatId: string,
    userMessage: ChatMessageDto,
  ): Promise<{ deckInput: DeckGenerateInput; photoRefs: PhotoRef[] }> {
    const { attachmentStorage } = this.requireDeck()
    const inputs = await this.dependencies.repository.getInputAttachments(userMessage.id)
    const documentRef = inputs.find((attachment) => DOCUMENT_TYPES.has(attachment.contentType))
    const photoRefs: PhotoRef[] = inputs
      .filter((attachment) => PHOTO_TYPES.has(attachment.contentType))
      .map((attachment) => ({
        attachmentId: attachment.id,
        filename: attachment.filename,
        storageKey: attachment.storageKey,
        analysis: attachment.analysis,
      }))
    const deckInput = await this.buildDeckInput(
      attachmentStorage,
      documentRef
        ? {
            filename: documentRef.filename,
            contentType: documentRef.contentType,
            byteSize: 0,
            storageKey: documentRef.storageKey,
          }
        : undefined,
      userMessage.content,
      photoRefs,
    )
    return { deckInput, photoRefs }
  }

  private precedingUserMessage(messages: readonly ChatMessageDto[], assistantIndex: number): ChatMessageDto {
    for (let i = assistantIndex - 1; i >= 0; i -= 1) {
      const message = messages[i]
      if (message && message.role === 'user') return message
    }
    throw new ChatFailure('message_not_retryable', 'Не найдено исходное сообщение для повтора.')
  }

  private async enrichDownloadUrls(userId: string, chatId: string, messages: ChatMessageDto[]): Promise<void> {
    const storage = this.dependencies.attachmentStorage
    if (!storage) return
    if (!messages.some((message) => message.attachments.length > 0)) return
    const keys = await this.dependencies.repository.getChatAttachmentKeys(userId, chatId)
    const keyById = new Map(keys.map((entry) => [entry.id, entry.storageKey]))
    for (const message of messages) {
      for (const attachment of message.attachments) {
        const storageKey = keyById.get(attachment.id)
        if (storageKey) attachment.downloadUrl = await storage.presignDownload(storageKey)
      }
    }
  }

  private requireAvailableAgent(slug: string): ChatAgent {
    const agent = this.dependencies.getAgent(slug)
    if (!agent) throw new ChatFailure('agent_not_found', 'Агент не найден.')
    if (agent.availability !== 'available') throw new ChatFailure('agent_not_available', 'Этот агент появится позже.')
    return agent
  }

  private requireDeck(): { deckClient: DeckClient; attachmentStorage: AttachmentStorage } {
    const { deckClient, attachmentStorage } = this.dependencies
    if (!deckClient || !attachmentStorage) {
      throw new ChatFailure('deck_unavailable', 'Генератор презентаций сейчас недоступен.')
    }
    return { deckClient, attachmentStorage }
  }

  private historyForModel(messages: readonly ChatMessageDto[]): HistoryMessage[] {
    return messages
      .filter((message) => message.role === 'user' || message.status === 'completed')
      .map((message) => ({ role: message.role, content: message.content }))
  }

  private notFound(): ChatFailure {
    return new ChatFailure('chat_not_found', 'Чат не найден.')
  }
}

function stageLabel(stage: string): string {
  return STAGE_LABELS[stage] ?? stage
}

function jobErrorMessage(error: unknown): string {
  // `ChatFailure` — это то, что мы сами сформулировали для человека («файл не читается»),
  // такое показываем как есть. Всё остальное — внутренности: сотруднику приезжало
  // «(KeyError: 'role')», которое ему нечего с этим делать (CC-26). Причина уходит в лог,
  // где её ищет тот, кто разбирается.
  if (error instanceof ChatFailure) return error.message
  if (error instanceof Error && error.message) console.error('[deck] сборка упала:', error)
  return DECK_ERROR_MESSAGE
}

function isAbortError(error: unknown, signal?: AbortSignal): boolean {
  if (signal?.aborted) return true
  return error instanceof Error && (error.name === 'AbortError' || error.name === 'APIUserAbortError')
}
