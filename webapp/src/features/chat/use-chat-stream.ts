import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'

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
import { ChatStreamDroppedError } from './stream'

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

/**
 * Оборвалось соединение, а не работа.
 *
 * Сборка презентации идёт на сервере ОТДЕЛЬНО от этого запроса, а поток событий живёт
 * ровно столько, сколько держится HTTP-соединение: его рвут таймаут сервера, прокси,
 * мобильная сеть, спящий ноутбук. Показывать «не удалось отправить» на живой, идущей
 * своим ходом сборке — врать пользователю: работу доведёт до конца переподписка.
 *
 * Молчим ТОЛЬКО про обрыв уже начатого ответа. Если запрос не дошёл вовсе, сообщения
 * на сервере не существует, а введённый текст composer уже стёр — промолчать здесь
 * значит потерять реплику пользователя без единого сигнала.
 */
function isStreamDrop(error: unknown): boolean {
  return error instanceof ChatStreamDroppedError
}

function messageErrorText(error: unknown): string {
  if (error instanceof ApiRequestError) return error.message
  return 'Не удалось отправить сообщение. Попробуйте ещё раз.'
}

/**
 * Показатель прогона вместе с чатом, который его произвёл.
 *
 * Пока ввод в соседнем чате был заглушён общим флагом «идёт поток», двух одновременно
 * активных чатов не бывало и общие слоты сходили с рук. Теперь бывает: этап, жалоба и
 * предупреждения чата A иначе всплывут над чатом B — без единого намёка, чьи они.
 */
type Owned<T> = { chatId: string; value: T }

/** Предпросмотр раскладки (CC-06): job на паузе, ждёт подтверждения кнопками. */
/** Этап работы агента: ключ для шкалы, подпись — для человека. */
export type ChatStage = { key: string; label: string }

export type LayoutPreviewState = {
  /** Чат, которому принадлежит пауза: подтверждать её можно только из него. */
  chatId: string
  messageId: string
  placements: LayoutPlacement[]
  unplaced: LayoutUnplaced[]
}

export function useChatStream(api: ChatApi, chatId: string) {
  const queryClient = useQueryClient()
  // Сколько потоков идёт в КАЖДОМ чате. Один булев флаг на все чаты гасил ввод и
  // подтверждение раскладки в соседнем чате всё время, пока где-то шла сборка, — а она
  // идёт минутами. Одного id тоже мало: чатов с работой теперь бывает несколько сразу
  // (в том и смысл), и последний старт затирал бы предыдущий — в первом чате ожили бы
  // ввод, «Повторить» и второй наблюдатель поверх живого потока. Счётчик, а не
  // множество: два потока одного чата должны гасить его по одному.
  //
  // Рвать сами потоки при уходе из чата нельзя: транспорт chat-агента сознательно
  // отменяет модель по обрыву клиента (routes.ts, dispatchStream), то есть переход в
  // соседний чат убивал бы живую генерацию вместе с её неучтённым расходом.
  const [streamingChats, setStreamingChats] = useState<Record<string, number>>({})
  const [streamError, setStreamError] = useState<Owned<string> | null>(null)
  // Не только подпись, но и КЛЮЧ этапа: по нему шкала понимает, какие этапы уже позади,
  // а какие впереди. С одной подписью показать можно было только текущий.
  const [stage, setStage] = useState<Owned<ChatStage> | null>(null)
  const [notices, setNotices] = useState<Owned<string[]> | null>(null)
  const [layoutPreview, setLayoutPreview] = useState<LayoutPreviewState | null>(null)

  const isStreaming = (streamingChats[chatId] ?? 0) > 0

  const mine = useCallback(
    <T,>(owned: Owned<T> | null): T | null => (owned?.chatId === chatId ? owned.value : null),
    [chatId],
  )
  /** Сбросить показатель, только если он принадлежит этому чату. */
  const clearMine = useCallback(
    <T,>(owned: Owned<T> | null): Owned<T> | null => (owned?.chatId === chatId ? null : owned),
    [chatId],
  )

  const enterStream = useCallback(() => {
    setStreamingChats((current) => ({ ...current, [chatId]: (current[chatId] ?? 0) + 1 }))
  }, [chatId])

  const leaveStream = useCallback(() => {
    setStreamingChats((current) => {
      const left = (current[chatId] ?? 0) - 1
      const next = { ...current }
      if (left > 0) next[chatId] = left
      else delete next[chatId]
      return next
    })
  }, [chatId])

  // Наблюдатель — единственный поток, который при уходе из чата рвать можно и нужно:
  // он ничего не выполняет, состояние берёт из БД и переподключается сам. Держать его
  // открытым до 255 секунд на каждый пролистанный чат — зря занятые сокеты.
  const observeAbortRef = useRef<AbortController | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    observeAbortRef.current = controller
    return () => controller.abort()
  }, [chatId])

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
    // Гасим только СВОЙ прогон и только СВОЙ этап: пока чат A дописывался, человек мог
    // уйти в B и запустить там свой — чужой спиннер и чужую надпись тушить нельзя.
    leaveStream()
    setStage(clearMine)
    await queryClient.invalidateQueries({ queryKey: chatQueryKeys.chat(chatId) })
    await queryClient.invalidateQueries({ queryKey: chatQueryKeys.chats() })
  }, [chatId, clearMine, leaveStream, queryClient])

  const handleEvent = useCallback(
    (assistantId: string | null, event: ChatStreamEvent) => {
      if (event.type === 'token' && assistantId) appendToMessage(assistantId, event.text)
      else if (event.type === 'stage') setStage({ chatId, value: { key: event.stage, label: event.label } })
      else if (event.type === 'notice') {
        setNotices((current) => ({
          chatId,
          value: current?.chatId === chatId ? [...current.value, event.message] : [event.message],
        }))
      }
      else if (event.type === 'layout_preview' && assistantId) {
        // job на паузе: показываем раскладку на подтверждение. Реальный id сообщения
        // придёт после settle-инвалидации; для optimistic-сообщения хватит текущего.
        setLayoutPreview({ chatId, messageId: assistantId, placements: event.placements, unplaced: event.unplaced })
      }
    },
    [appendToMessage, chatId],
  )

  const send = useCallback(
    async (content: string, attachments: SendMessageAttachment[] = []) => {
      setStreamError(clearMine)
      setNotices(clearMine)
      enterStream()
      const assistant = optimisticMessage(chatId, 'assistant', '', 'streaming')
      patchMessages((messages) => [
        ...messages,
        optimisticMessage(chatId, 'user', content, 'completed'),
        assistant,
      ])
      try {
        await api.streamMessage(chatId, content, attachments, (event) => handleEvent(assistant.id, event))
      } catch (error) {
        if (!isStreamDrop(error)) setStreamError({ chatId, value: messageErrorText(error) })
      } finally {
        await settle()
      }
    },
    [api, chatId, clearMine, enterStream, handleEvent, patchMessages, settle],
  )

  const retry = useCallback(
    async (messageId: string) => {
      setStreamError(clearMine)
      setNotices(clearMine)
      enterStream()
      patchMessages((messages) =>
        messages.map((message) =>
          message.id === messageId ? { ...message, status: 'streaming', content: '', error: null } : message,
        ),
      )
      try {
        await api.retryMessage(chatId, messageId, (event) => handleEvent(messageId, event))
      } catch (error) {
        if (!isStreamDrop(error)) setStreamError({ chatId, value: messageErrorText(error) })
      } finally {
        await settle()
      }
    },
    [api, chatId, clearMine, enterStream, handleEvent, patchMessages, settle],
  )

  /** Reconnect to a still-running job (e.g. after reload). Closes immediately if done. */
  const observe = useCallback(
    async (messageId: string) => {
      enterStream()
      try {
        await api.observeJob(
          chatId,
          messageId,
          (event) => {
            // Жалобу гасим ТОЛЬКО когда наблюдение реально прицепилось и события пошли.
            // Гасить её на старте нельзя: цикл переподписки срабатывает и на
            // оптимистичном сообщении, которого на сервере ещё (или уже) нет, и стирал
            // бы настоящую ошибку отправки раньше, чем её успеют прочитать.
            setStreamError(clearMine)
            handleEvent(messageId, event)
          },
          observeAbortRef.current?.signal,
        )
      } catch {
        // ignore — the chat query still reflects the persisted state
      } finally {
        await settle()
      }
    },
    [api, chatId, clearMine, enterStream, handleEvent, settle],
  )

  /** CC-06: восстановить предпросмотр по persisted-раскладке (обрыв вкладки/реальный id). */
  const restoreLayout = useCallback(
    async (messageId: string) => {
      try {
        const layout = await api.getLayout(chatId, messageId)
        setLayoutPreview({ chatId, messageId, placements: layout.placements, unplaced: layout.unplaced })
      } catch {
        // раскладка уже не ждёт (подтверждена/провалена) — предпросмотр не нужен
      }
    },
    [api, chatId],
  )

  /** CC-06: подтвердить раскладку (с правками) и достримить рендер до артефакта. */
  const confirmLayout = useCallback(
    async (messageId: string, request: ConfirmLayoutRequest) => {
      setStreamError(clearMine)
      enterStream()
      setLayoutPreview(null)
      try {
        await api.confirmLayout(chatId, messageId, request, (event) => handleEvent(messageId, event))
      } catch (error) {
        // Рендер после подтверждения — самый долгий этап, обрыв на нём штатен ровно так
        // же, как на отправке: доводит работу переподписка, а не этот запрос.
        if (!isStreamDrop(error)) setStreamError({ chatId, value: messageErrorText(error) })
      } finally {
        await settle()
      }
    },
    [api, chatId, clearMine, enterStream, handleEvent, settle],
  )

  return {
    isStreaming,
    streamError: mine(streamError),
    stage: mine(stage),
    notices: mine(notices) ?? [],
    // Пауза чужого чата наружу не выходит. Пока ввод в соседнем чате был заглушён общим
    // `isStreaming`, кнопка «Подтвердить» тоже была неактивна и прятала это; теперь
    // соседний чат живой, и нажатие ушло бы на /api/chats/<текущий>/messages/<чужой> —
    // то есть в 404. Возврат в свой чат показывает раскладку снова: она не стёрта.
    layoutPreview: layoutPreview?.chatId === chatId ? layoutPreview : null,
    send,
    retry,
    observe,
    restoreLayout,
    confirmLayout,
  }
}
