import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useState } from 'react'

import type {
  ChatDetailResponse,
  ChatMessageDto,
  ChatStreamEvent,
  ConfirmLayoutRequest,
  LayoutPlacement,
  LayoutUnplaced,
  SendMessageAttachment,
} from '@dinal-agents/contracts'

import { ApiRequestError } from '@/platform/api'
import type { ChatApi } from './api'
import { chatQueryKeys } from './queries'

type ChatDetailData = ChatDetailResponse | undefined

function optimisticMessage(
  chatId: string,
  role: ChatMessageDto['role'],
  content: string,
  status: ChatMessageDto['status'],
): ChatMessageDto {
  return {
    id: crypto.randomUUID(),
    chatId,
    role,
    content,
    status,
    model: null,
    promptTokens: null,
    completionTokens: null,
    costRub: null,
    error: null,
    attachments: [],
    createdAt: new Date().toISOString(),
  }
}

function messageErrorText(error: unknown): string {
  if (error instanceof ApiRequestError) return error.message
  return 'Не удалось отправить сообщение. Попробуйте ещё раз.'
}

/** Предпросмотр раскладки (CC-06): job на паузе, ждёт подтверждения кнопками. */
export type LayoutPreviewState = {
  messageId: string
  placements: LayoutPlacement[]
  unplaced: LayoutUnplaced[]
}

export function useChatStream(api: ChatApi, chatId: string) {
  const queryClient = useQueryClient()
  const [isStreaming, setIsStreaming] = useState(false)
  const [streamError, setStreamError] = useState<string | null>(null)
  const [stage, setStage] = useState<string | null>(null)
  const [notices, setNotices] = useState<string[]>([])
  const [layoutPreview, setLayoutPreview] = useState<LayoutPreviewState | null>(null)

  const patchMessages = useCallback(
    (patch: (messages: ChatMessageDto[]) => ChatMessageDto[]) => {
      queryClient.setQueryData<ChatDetailData>(chatQueryKeys.chat(chatId), (old) =>
        old ? { chat: { ...old.chat, messages: patch(old.chat.messages) } } : old,
      )
    },
    [chatId, queryClient],
  )

  const appendToMessage = useCallback(
    (messageId: string, text: string) => {
      patchMessages((messages) =>
        messages.map((message) => (message.id === messageId ? { ...message, content: message.content + text } : message)),
      )
    },
    [patchMessages],
  )

  const settle = useCallback(async () => {
    setIsStreaming(false)
    setStage(null)
    await queryClient.invalidateQueries({ queryKey: chatQueryKeys.chat(chatId) })
    await queryClient.invalidateQueries({ queryKey: chatQueryKeys.chats() })
  }, [chatId, queryClient])

  const handleEvent = useCallback(
    (assistantId: string | null, event: ChatStreamEvent) => {
      if (event.type === 'token' && assistantId) appendToMessage(assistantId, event.text)
      else if (event.type === 'stage') setStage(event.label)
      else if (event.type === 'notice') setNotices((current) => [...current, event.message])
      else if (event.type === 'layout_preview' && assistantId) {
        // job на паузе: показываем раскладку на подтверждение. Реальный id сообщения
        // придёт после settle-инвалидации; для optimistic-сообщения хватит текущего.
        setLayoutPreview({ messageId: assistantId, placements: event.placements, unplaced: event.unplaced })
      }
    },
    [appendToMessage],
  )

  const send = useCallback(
    async (content: string, attachments: SendMessageAttachment[] = []) => {
      setStreamError(null)
      setNotices([])
      setIsStreaming(true)
      const assistant = optimisticMessage(chatId, 'assistant', '', 'streaming')
      patchMessages((messages) => [
        ...messages,
        optimisticMessage(chatId, 'user', content, 'completed'),
        assistant,
      ])
      try {
        await api.streamMessage(chatId, content, attachments, (event) => handleEvent(assistant.id, event))
      } catch (error) {
        setStreamError(messageErrorText(error))
      } finally {
        await settle()
      }
    },
    [api, chatId, handleEvent, patchMessages, settle],
  )

  const retry = useCallback(
    async (messageId: string) => {
      setStreamError(null)
      setNotices([])
      setIsStreaming(true)
      patchMessages((messages) =>
        messages.map((message) =>
          message.id === messageId ? { ...message, status: 'streaming', content: '', error: null } : message,
        ),
      )
      try {
        await api.retryMessage(chatId, messageId, (event) => handleEvent(messageId, event))
      } catch (error) {
        setStreamError(messageErrorText(error))
      } finally {
        await settle()
      }
    },
    [api, chatId, handleEvent, patchMessages, settle],
  )

  /** Reconnect to a still-running job (e.g. after reload). Closes immediately if done. */
  const observe = useCallback(
    async (messageId: string) => {
      setIsStreaming(true)
      try {
        await api.observeJob(chatId, messageId, (event) => handleEvent(messageId, event))
      } catch {
        // ignore — the chat query still reflects the persisted state
      } finally {
        await settle()
      }
    },
    [api, chatId, handleEvent, settle],
  )

  /** CC-06: восстановить предпросмотр по persisted-раскладке (обрыв вкладки/реальный id). */
  const restoreLayout = useCallback(
    async (messageId: string) => {
      try {
        const layout = await api.getLayout(chatId, messageId)
        setLayoutPreview({ messageId, placements: layout.placements, unplaced: layout.unplaced })
      } catch {
        // раскладка уже не ждёт (подтверждена/провалена) — предпросмотр не нужен
      }
    },
    [api, chatId],
  )

  /** CC-06: подтвердить раскладку (с правками) и достримить рендер до артефакта. */
  const confirmLayout = useCallback(
    async (messageId: string, request: ConfirmLayoutRequest) => {
      setStreamError(null)
      setIsStreaming(true)
      setLayoutPreview(null)
      try {
        await api.confirmLayout(chatId, messageId, request, (event) => handleEvent(messageId, event))
      } catch (error) {
        setStreamError(messageErrorText(error))
      } finally {
        await settle()
      }
    },
    [api, chatId, handleEvent, settle],
  )

  return {
    isStreaming,
    streamError,
    stage,
    notices,
    layoutPreview,
    send,
    retry,
    observe,
    restoreLayout,
    confirmLayout,
  }
}
