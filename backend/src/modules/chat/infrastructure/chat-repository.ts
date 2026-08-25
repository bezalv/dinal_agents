import type { AttachmentDto, ChatMessageDto, ChatSummaryDto, ChatWithMessagesDto } from '@dinal-agents/contracts'

import type { DbClient } from '../../../db'
import type { ChatRepository } from '../application/ports'

type AttachmentRow = {
  id: string
  messageId: string
  kind: 'input' | 'artifact'
  filename: string
  contentType: string
  byteSize: number
  analysis: unknown
  createdAt: Date
}

/** Сложить расход этапов. `null` означает «этап не тратил», а не «ноль». */
function addTokens(previous: number | null | undefined, next: number | null | undefined) {
  if (previous == null) return next ?? null
  return previous + (next ?? 0)
}

function addCost(previous: { toNumber(): number } | null | undefined, next: number | null | undefined) {
  if (previous == null) return next ?? null
  return previous.toNumber() + (next ?? 0)
}

const usageSelect = { promptTokens: true, completionTokens: true, costRub: true } as const

type UsageRow = { promptTokens: number | null; completionTokens: number | null; costRub: { toNumber(): number } | null }
type UsageInput = { promptTokens: number | null; completionTokens: number | null; costRub: number | null }

/**
 * Патч колонок расхода: этап ПРИБАВЛЯЕТСЯ к уже записанному.
 *
 * Сообщение копит расход всех своих оплаченных этапов: у сборки колоды их минимум два
 * (план, затем рендер), а после «Повторить» — больше. Поэтому единственное место, где
 * колонки обнуляются, — создание сообщения.
 *
 * Чтение-и-запись здесь намеренно не в транзакции: на сообщение приходится ровно один
 * пишущий прогон, и держат это статус-гарды в restartAssistantMessage и
 * resumeAssistantFromLayout, а не блокировка строки.
 *
 * Граница этой гарантии — процесс, а не база: реестр прогонов и стартовый zombie-sweep
 * тоже живут в памяти инстанса. При `instance_count > 1` она ломается вся целиком, не
 * только здесь — см. «Long-Running SSE Jobs» в docs/DEPLOYMENT.md.
 */
function addUsage(previous: UsageRow | null, usage: UsageInput | undefined) {
  return {
    promptTokens: addTokens(previous?.promptTokens, usage?.promptTokens),
    completionTokens: addTokens(previous?.completionTokens, usage?.completionTokens),
    costRub: addCost(previous?.costRub, usage?.costRub),
  }
}

function toAttachmentDto(attachment: AttachmentRow): AttachmentDto {
  return {
    id: attachment.id,
    messageId: attachment.messageId,
    kind: attachment.kind,
    filename: attachment.filename,
    contentType: attachment.contentType,
    byteSize: attachment.byteSize,
    // Presigned GET is added by the application layer (storage port), not the repo.
    downloadUrl: null,
    // Кэш vision-разбора (CC-06); форма гарантирована записью через setAttachmentAnalyses.
    analysis: (attachment.analysis as AttachmentDto['analysis']) ?? null,
    createdAt: attachment.createdAt.toISOString(),
  }
}

type ChatRow = {
  id: string
  agentSlug: string
  title: string
  createdAt: Date
  updatedAt: Date
}

type MessageRow = {
  id: string
  chatId: string
  role: 'user' | 'assistant'
  content: string
  status: 'pending' | 'streaming' | 'completed' | 'failed' | 'awaiting_layout'
  model: string | null
  promptTokens: number | null
  completionTokens: number | null
  costRub: { toNumber(): number } | null
  error: string | null
  createdAt: Date
  attachments: AttachmentRow[]
}

function toChatSummaryDto(chat: ChatRow): ChatSummaryDto {
  return {
    id: chat.id,
    agentSlug: chat.agentSlug,
    title: chat.title,
    createdAt: chat.createdAt.toISOString(),
    updatedAt: chat.updatedAt.toISOString(),
  }
}

function toMessageDto(message: MessageRow): ChatMessageDto {
  return {
    id: message.id,
    chatId: message.chatId,
    role: message.role,
    content: message.content,
    status: message.status,
    model: message.model,
    promptTokens: message.promptTokens,
    completionTokens: message.completionTokens,
    costRub: message.costRub === null ? null : message.costRub.toNumber(),
    error: message.error,
    attachments: message.attachments.map(toAttachmentDto),
    createdAt: message.createdAt.toISOString(),
  }
}

function toChatWithMessages(chat: ChatRow, messages: MessageRow[]): ChatWithMessagesDto {
  return {
    ...toChatSummaryDto(chat),
    messages: messages.map(toMessageDto),
  }
}

export function createPrismaChatRepository(db: DbClient): ChatRepository {
  return {
    async createChat(input) {
      const chat = await db.chat.create({
        data: { userId: input.userId, agentSlug: input.agentSlug, title: input.title },
      })
      return toChatWithMessages(chat, [])
    },

    async listChatsByUser(userId) {
      const chats = await db.chat.findMany({ where: { userId }, orderBy: { updatedAt: 'desc' } })
      return chats.map(toChatSummaryDto)
    },

    async getChatForUser(userId, chatId) {
      const chat = await db.chat.findFirst({
        where: { id: chatId, userId },
        include: { messages: { include: { attachments: true }, orderBy: { createdAt: 'asc' } } },
      })
      if (!chat) return null
      return toChatWithMessages(chat, chat.messages)
    },

    async renameChatForUser(userId, chatId, title) {
      const result = await db.chat.updateMany({ where: { id: chatId, userId }, data: { title } })
      if (result.count === 0) return null
      const chat = await db.chat.findUniqueOrThrow({
        where: { id: chatId },
        include: { messages: { include: { attachments: true }, orderBy: { createdAt: 'asc' } } },
      })
      return toChatWithMessages(chat, chat.messages)
    },

    async deleteChatForUser(userId, chatId) {
      const result = await db.chat.deleteMany({ where: { id: chatId, userId } })
      return result.count > 0
    },

    async appendUserMessage(input) {
      const [message] = await db.$transaction([
        db.message.create({
          data: { chatId: input.chatId, role: 'user', content: input.content, status: 'completed' },
          include: { attachments: true },
        }),
        db.chat.update({
          where: { id: input.chatId },
          data: { updatedAt: new Date(), ...(input.title === undefined ? {} : { title: input.title }) },
        }),
      ])
      return toMessageDto(message)
    },

    async startAssistantMessage(input) {
      const message = await db.message.create({
        data: { chatId: input.chatId, role: 'assistant', content: '', status: 'streaming', model: input.model },
        include: { attachments: true },
      })
      return toMessageDto(message)
    },

    async restartAssistantMessage(messageId, model) {
      // Захват по статусу: два одновременных «Повторить» иначе запустят два прогона на
      // одном сообщении, а расход у них СКЛАДЫВАЕТСЯ — получилась бы двойная стоимость
      // и два артефакта. Проигравший получает null и наверх уходит «нельзя повторить».
      const claimed = await db.message.updateMany({
        where: { id: messageId, status: 'failed' },
        // Расход прошлой попытки НЕ обнуляем: у колоды план мог быть оплачен до того,
        // как упал рендер, и эти деньги обязаны остаться в отчёте.
        data: { status: 'streaming', content: '', error: null, model },
      })
      if (claimed.count === 0) return null
      const message = await db.message.findUniqueOrThrow({
        where: { id: messageId },
        include: { attachments: true },
      })
      return toMessageDto(message)
    },

    async completeAssistantMessage(messageId, update) {
      // Расход КОПИТСЯ по этапам. У сборки презентации их два, и оба платные:
      // планирование (композитор + разбор картинок) и пересборка после подтверждения.
      // Раньше завершение перезаписывало колонки тем, что вернул последний этап, —
      // а он модель не вызывает, и в базе оставался null при реально потраченных деньгах.
      const previous = await db.message.findUnique({ where: { id: messageId }, select: usageSelect })
      const message = await db.message.update({
        where: { id: messageId },
        data: {
          status: 'completed',
          content: update.content,
          ...addUsage(previous, update),
        },
        include: { attachments: true },
      })
      return toMessageDto(message)
    },

    async addAssistantUsage(messageId, usage) {
      const previous = await db.message.findUnique({ where: { id: messageId }, select: usageSelect })
      await db.message.update({ where: { id: messageId }, data: addUsage(previous, usage) })
    },

    async failAssistantMessage(messageId, input) {
      const message = await db.message.update({
        where: { id: messageId },
        data: { status: 'failed', content: input.content, error: input.error },
        include: { attachments: true },
      })
      return toMessageDto(message)
    },

    async addInputAttachments(messageId, attachments) {
      if (attachments.length === 0) return
      await db.attachment.createMany({
        data: attachments.map((attachment) => ({
          messageId,
          kind: 'input' as const,
          filename: attachment.filename,
          contentType: attachment.contentType,
          byteSize: attachment.byteSize,
          storageKey: attachment.storageKey,
        })),
      })
    },

    async createArtifactAttachment(messageId, input) {
      await db.attachment.create({
        data: {
          messageId,
          kind: 'artifact',
          filename: input.filename,
          contentType: input.contentType,
          byteSize: input.byteSize,
          storageKey: input.storageKey,
        },
      })
      const message = await db.message.findUniqueOrThrow({
        where: { id: messageId },
        include: { attachments: true },
      })
      return toMessageDto(message)
    },

    async getChatAttachmentKeys(userId, chatId) {
      return db.attachment.findMany({
        where: { message: { chat: { id: chatId, userId } } },
        select: { id: true, storageKey: true },
      })
    },

    async failInflightMessages(reason) {
      // awaiting_layout СОЗНАТЕЛЬНО не в списке: это легитимная пауза предпросмотра
      // (CC-06), она переживает рестарт backend — сотрудник вернётся и подтвердит.
      const result = await db.message.updateMany({
        where: { status: { in: ['pending', 'streaming'] } },
        data: { status: 'failed', error: reason },
      })
      return result.count
    },

    // --- CC-06: пауза предпросмотра раскладки ---

    async getInputAttachments(messageId) {
      const rows = await db.attachment.findMany({
        where: { messageId, kind: 'input' },
        select: { id: true, filename: true, storageKey: true, contentType: true, analysis: true },
      })
      return rows.map((row) => ({
        id: row.id,
        filename: row.filename,
        storageKey: row.storageKey,
        contentType: row.contentType,
        analysis: (row.analysis as AttachmentDto['analysis']) ?? null,
      }))
    },

    async setAttachmentAnalyses(entries) {
      if (entries.length === 0) return
      await db.$transaction(
        entries.map((entry) =>
          db.attachment.update({ where: { id: entry.attachmentId }, data: { analysis: entry.analysis } }),
        ),
      )
    },

    async pauseAssistantForLayout(messageId, pendingLayout) {
      // Расход планирования сюда не приходит: он записан через addAssistantUsage сразу
      // по факту оплаты. Пауза — это только статус и persisted-раскладка.
      const message = await db.message.update({
        where: { id: messageId },
        data: { status: 'awaiting_layout', pendingLayout: pendingLayout as object },
        include: { attachments: true },
      })
      return toMessageDto(message)
    },

    async getPendingLayout(messageId) {
      const message = await db.message.findUnique({
        where: { id: messageId },
        select: { status: true, pendingLayout: true },
      })
      if (!message || message.status !== 'awaiting_layout') return null
      return message.pendingLayout
    },

    async resumeAssistantFromLayout(messageId, pendingLayout) {
      // Захват паузы: подтвердить раскладку может только тот запрос, который застал её
      // ждущей. Без этого две вкладки (или двойной клик) проходили проверку обе, и на
      // одном сообщении запускались два рендера — два артефакта и двойной расход.
      const claimed = await db.message.updateMany({
        where: { id: messageId, status: 'awaiting_layout' },
        data: { status: 'streaming', pendingLayout: pendingLayout as object },
      })
      if (claimed.count === 0) return null
      const message = await db.message.findUniqueOrThrow({
        where: { id: messageId },
        include: { attachments: true },
      })
      return toMessageDto(message)
    },
  }
}
