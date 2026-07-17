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
  createdAt: Date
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
  status: 'pending' | 'streaming' | 'completed' | 'failed'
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
      const message = await db.message.update({
        where: { id: messageId },
        data: {
          status: 'streaming',
          content: '',
          error: null,
          model,
          promptTokens: null,
          completionTokens: null,
          costRub: null,
        },
        include: { attachments: true },
      })
      return toMessageDto(message)
    },

    async completeAssistantMessage(messageId, update) {
      const message = await db.message.update({
        where: { id: messageId },
        data: {
          status: 'completed',
          content: update.content,
          promptTokens: update.promptTokens,
          completionTokens: update.completionTokens,
          costRub: update.costRub,
        },
        include: { attachments: true },
      })
      return toMessageDto(message)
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
      const result = await db.message.updateMany({
        where: { status: { in: ['pending', 'streaming'] } },
        data: { status: 'failed', error: reason },
      })
      return result.count
    },
  }
}
