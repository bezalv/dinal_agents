import { describe, expect, test } from 'bun:test'

import {
  chatMessageSchema,
  chatStreamEventSchema,
  chatWithMessagesSchema,
  createChatRequestSchema,
  renameChatRequestSchema,
  sendMessageRequestSchema,
  type ChatMessageDto,
  type ChatStreamEvent,
  type ChatWithMessagesDto,
} from './index'

const assistantMessage: ChatMessageDto = {
  id: 'msg_1',
  chatId: 'chat_1',
  role: 'assistant',
  content: 'Готовый пост.',
  status: 'completed',
  model: 'anthropic/claude-sonnet-4.5',
  promptTokens: 25,
  completionTokens: 150,
  costRub: 0.1234,
  error: null,
  attachments: [],
  createdAt: '2026-07-14T00:00:00.000Z',
}

describe('chat contracts', () => {
  test('parses a completed assistant message with usage', () => {
    expect(chatMessageSchema.parse(assistantMessage)).toEqual(assistantMessage)
  })

  test('allows a pending message with null usage fields', () => {
    const pending: ChatMessageDto = {
      ...assistantMessage,
      content: '',
      status: 'pending',
      model: null,
      promptTokens: null,
      completionTokens: null,
      costRub: null,
    }
    expect(chatMessageSchema.parse(pending)).toEqual(pending)
  })

  test('rejects unknown role or status', () => {
    expect(() => chatMessageSchema.parse({ ...assistantMessage, role: 'system' })).toThrow()
    expect(() => chatMessageSchema.parse({ ...assistantMessage, status: 'aborted' })).toThrow()
  })

  test('parses a chat with messages', () => {
    const chat: ChatWithMessagesDto = {
      id: 'chat_1',
      agentSlug: 'pr-writer',
      title: 'Первое сообщение',
      createdAt: '2026-07-14T00:00:00.000Z',
      updatedAt: '2026-07-14T00:00:00.000Z',
      messages: [assistantMessage],
    }
    expect(chatWithMessagesSchema.parse(chat)).toEqual(chat)
  })

  test('normalizes and validates request payloads', () => {
    expect(createChatRequestSchema.parse({ agentSlug: ' pr-writer ' })).toEqual({ agentSlug: 'pr-writer' })
    expect(renameChatRequestSchema.parse({ title: '  Новое имя  ' })).toEqual({ title: 'Новое имя' })
    expect(sendMessageRequestSchema.parse({ content: '  привет  ' })).toEqual({ content: 'привет' })

    // content is optional now (job agents may send only attachments); the backend
    // enforces "content or document" per agent.
    expect(sendMessageRequestSchema.parse({})).toEqual({})
    expect(
      sendMessageRequestSchema.parse({
        attachments: [
          { key: 'attachments/u1/x-brief.docx', filename: 'brief.docx', contentType: 'text/plain', byteSize: 12 },
        ],
      }).attachments,
    ).toHaveLength(1)

    expect(() => createChatRequestSchema.parse({ agentSlug: '' })).toThrow()
    expect(() => renameChatRequestSchema.parse({ title: '   ' })).toThrow()
    // Too many attachments (>21 = 1 doc + 20 photos) is rejected.
    expect(() =>
      sendMessageRequestSchema.parse({
        attachments: Array.from({ length: 22 }, () => ({
          key: 'k',
          filename: 'f.png',
          contentType: 'image/png',
          byteSize: 1,
        })),
      }),
    ).toThrow()
  })

  test('parses each stream event and rejects unknown ones', () => {
    const tokenEvent: ChatStreamEvent = { type: 'token', text: 'При' }
    expect(chatStreamEventSchema.parse(tokenEvent)).toEqual(tokenEvent)

    const doneEvent: ChatStreamEvent = {
      type: 'done',
      messageId: 'msg_1',
      usage: { promptTokens: 10, completionTokens: 20, costRub: 0.05 },
    }
    expect(chatStreamEventSchema.parse(doneEvent)).toEqual(doneEvent)

    const errorEvent: ChatStreamEvent = { type: 'error', message: 'polza упала' }
    expect(chatStreamEventSchema.parse(errorEvent)).toEqual(errorEvent)

    const stageEvent: ChatStreamEvent = { type: 'stage', stage: 'structurize', label: 'Структурирую' }
    expect(chatStreamEventSchema.parse(stageEvent)).toEqual(stageEvent)

    const noticeEvent: ChatStreamEvent = { type: 'notice', message: 'Фото не найдено: schema.png' }
    expect(chatStreamEventSchema.parse(noticeEvent)).toEqual(noticeEvent)

    const artifactEvent: ChatStreamEvent = {
      type: 'artifact',
      attachment: {
        id: 'att_1',
        messageId: 'msg_1',
        kind: 'artifact',
        filename: 'deck.pptx',
        contentType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
        byteSize: 51200,
        downloadUrl: 'https://s3.local/deck.pptx?sig=1',
        createdAt: '2026-07-14T00:00:00.000Z',
      },
      downloadUrl: 'https://s3.local/deck.pptx?sig=1',
    }
    expect(chatStreamEventSchema.parse(artifactEvent)).toEqual(artifactEvent)

    expect(() => chatStreamEventSchema.parse({ type: 'chunk', text: 'x' })).toThrow()
    expect(() => chatStreamEventSchema.parse({ type: 'token' })).toThrow()
  })
})
