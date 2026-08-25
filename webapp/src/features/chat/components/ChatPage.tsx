import { useEffect, useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import { Typography } from '@/components/ui/typography'
import { ApiRequestError } from '@/platform/api'
import { ChatSidebar } from './ChatSidebar'
import { ChatThread } from './ChatThread'
import { LayoutPreview } from './LayoutPreview'
import { MessageComposer } from './MessageComposer'
import { observeDelayMs, type ObserveAttempt, type ObservePlan } from '../reconnect'
import { useChatApi } from '../use-chat-api'
import { useChatStream } from '../use-chat-stream'
import {
  useAgentsQuery,
  useChatQuery,
  useChatsQuery,
  useCreateChatMutation,
  useDeleteChatMutation,
  useRenameChatMutation,
} from '../queries'

export function ChatPage() {
  const api = useChatApi()
  const agentsQuery = useAgentsQuery(api, true)
  const chatsQuery = useChatsQuery(api, true)
  const createChat = useCreateChatMutation(api)
  const deleteChat = useDeleteChatMutation(api)
  const renameChat = useRenameChatMutation(api)

  const [selectedAgent, setSelectedAgent] = useState('')
  const [activeChatId, setActiveChatId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const agents = agentsQuery.data?.agents ?? []
  const chats = chatsQuery.data?.chats ?? []

  useEffect(() => {
    if (selectedAgent || agents.length === 0) return
    setSelectedAgent((agents.find((agent) => agent.availability === 'available') ?? agents[0]).slug)
  }, [agents, selectedAgent])

  useEffect(() => {
    if (activeChatId || chats.length === 0) return
    setActiveChatId(chats[0].id)
  }, [activeChatId, chats])

  const chatQuery = useChatQuery(api, activeChatId)
  const stream = useChatStream(api, activeChatId ?? '')
  // Разбираем на части сразу: эффект переподписки ниже обязан зависеть от стабильного
  // колбэка, а не от объекта `stream`, нового при каждом рендере. Пока зависимость была
  // записана как `stream.observe`, правило exhaustive-deps требовало добавить `stream`
  // целиком — а это ровно та поломка, от которой эффект и защищается.
  const { isStreaming, observe } = stream
  const chat = chatQuery.data?.chat ?? null
  const messages = chat?.messages ?? []
  const activeAgentKind = agents.find((agent) => agent.slug === chat?.agentSlug)?.kind ?? 'chat'

  const bottomRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages.length, isStreaming])

  // Reconnect: if a job left an assistant message mid-run (e.g. after reload),
  // observe it to completion.
  //
  // Подписка возможна ПОВТОРНО на то же сообщение: поток рвётся по таймауту сервера
  // каждые несколько минут, а сборка колоды идёт дольше. Паузу между попытками считает
  // `observeDelayMs`, а сама попытка ставится таймером — чтобы пропущенная попытка была
  // ОТЛОЖЕНА, а не потеряна. Зависимости здесь намеренно только примитив и стабильный
  // колбэк: пока эффект держался на объекте `stream`, новом при каждом рендере, любая
  // мемоизация возвращаемого значения хука молча выключила бы переподключение.
  const runningMessageId =
    messages.find((message) => message.role === 'assistant' && message.status === 'streaming')?.id ?? null

  const attemptRef = useRef<ObserveAttempt | null>(null)
  const plannedRef = useRef<ObservePlan | null>(null)
  useEffect(() => {
    // Пока идёт рефетч, `messages` — неустоявшийся кэш: сразу после отправки в нём
    // висит оптимистичное сообщение с клиентским id, которого на сервере нет. Решать
    // по нему — значит наблюдать за несуществующим прогоном (404) на каждой отправке.
    if (isStreaming || chatQuery.isFetching || !runningMessageId) {
      if (!runningMessageId) plannedRef.current = null
      return
    }
    // Паузу назначаем ОДИН раз на попытку и потом только дожидаемся. Эффект
    // перезапускается на каждом рефетче — в том числе по возврату фокуса в окно, — и
    // пересчёт схлопнул бы выросшую паузу до минимума, едва с прошлой попытки набежит
    // «здоровый» интервал. Тогда обещание «лежачий сервер не станет потоком запросов»
    // держалось бы только на юнит-тесте чистой функции, но не в живом браузере.
    const now = Date.now()
    const planned = plannedRef.current
    const plan: ObservePlan =
      planned?.messageId === runningMessageId
        ? planned
        : {
            messageId: runningMessageId,
            plannedAt: now,
            delayMs: observeDelayMs(attemptRef.current, runningMessageId, now),
          }
    plannedRef.current = plan

    const timer = setTimeout(
      () => {
        plannedRef.current = null
        attemptRef.current = { messageId: plan.messageId, startedAt: Date.now(), delayMs: plan.delayMs }
        void observe(plan.messageId)
      },
      Math.max(0, plan.plannedAt + plan.delayMs - now),
    )
    return () => clearTimeout(timer)
  }, [runningMessageId, isStreaming, chatQuery.isFetching, observe])

  // CC-06: job на паузе предпросмотра. Раскладка persisted — восстанавливаем её и после
  // обрыва вкладки, и после settle (optimistic id меняется на настоящий id сообщения).
  const restoredRef = useRef<string | null>(null)
  useEffect(() => {
    const awaiting = messages.find(
      (message) => message.role === 'assistant' && message.status === 'awaiting_layout',
    )
    if (!awaiting || restoredRef.current === awaiting.id) return
    restoredRef.current = awaiting.id
    void stream.restoreLayout(awaiting.id)
  }, [messages, stream])

  const handleNewChat = async () => {
    setActionError(null)
    try {
      const created = await createChat.mutateAsync({ agentSlug: selectedAgent })
      setActiveChatId(created.chat.id)
    } catch (error) {
      setActionError(error instanceof ApiRequestError ? error.message : 'Не удалось создать чат.')
    }
  }

  const handleDelete = async () => {
    if (!activeChatId) return
    await deleteChat.mutateAsync(activeChatId).catch(() => undefined)
    setActiveChatId(null)
  }

  const bannerError = actionError ?? stream.streamError

  return (
    <section className="mx-auto flex w-full max-w-6xl flex-col md:h-[calc(100svh-4rem)]">
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <ChatSidebar
          agents={agents}
          chats={chats}
          activeChatId={activeChatId}
          selectedAgent={selectedAgent}
          onSelectedAgentChange={setSelectedAgent}
          onNewChat={handleNewChat}
          onSelectChat={setActiveChatId}
          isCreating={createChat.isPending}
          isLoading={agentsQuery.isLoading || chatsQuery.isLoading}
        />

        <div className="flex min-h-0 flex-1 flex-col">
          {activeChatId && chat ? (
            <ChatHeader
              title={chat.title}
              onRename={(title) => renameChat.mutate({ chatId: activeChatId, title })}
              onDelete={handleDelete}
              isDeleting={deleteChat.isPending}
            />
          ) : null}

          {bannerError ? (
            <div className="border-b bg-destructive/10 px-4 py-2">
              <Typography variant="bodySm" tone="muted">
                {bannerError}
              </Typography>
            </div>
          ) : null}

          {stream.notices.map((notice, index) => (
            <div key={index} className="border-b bg-amber-500/10 px-4 py-2">
              <Typography variant="bodySm" tone="muted">
                {notice}
              </Typography>
            </div>
          ))}

          {stream.layoutPreview ? (
            <LayoutPreview
              preview={stream.layoutPreview}
              onConfirm={(messageId, request) => void stream.confirmLayout(messageId, request)}
              disabled={isStreaming}
            />
          ) : null}

          <div className="min-h-0 flex-1 overflow-y-auto">
            {!activeChatId ? (
              <div className="flex h-full items-center justify-center p-8">
                <Typography variant="bodySm" tone="muted">
                  Выберите чат слева или создайте новый.
                </Typography>
              </div>
            ) : chatQuery.isLoading ? (
              <div className="flex h-full items-center justify-center p-8">
                <Spinner />
              </div>
            ) : (
              <>
                <ChatThread
                  messages={messages}
                  onRetry={stream.retry}
                  isStreaming={isStreaming}
                  stage={stream.stage}
                  isDeckChat={activeAgentKind === 'job'}
                />
                <div ref={bottomRef} />
              </>
            )}
          </div>

          {activeChatId ? (
            <MessageComposer
              onSend={stream.send}
              onUpload={(file) => api.uploadFile(file)}
              disabled={isStreaming || !chat}
              allowAttachments={activeAgentKind === 'job'}
            />
          ) : null}
        </div>
      </div>
    </section>
  )
}

function ChatHeader({
  title,
  onRename,
  onDelete,
  isDeleting,
}: {
  title: string
  onRename: (title: string) => void
  onDelete: () => void
  isDeleting: boolean
}) {
  const [isEditing, setIsEditing] = useState(false)
  const [draft, setDraft] = useState(title)

  useEffect(() => {
    setDraft(title)
  }, [title])

  const save = () => {
    const next = draft.trim()
    if (next.length > 0 && next !== title) onRename(next)
    setIsEditing(false)
  }

  return (
    <div className="flex items-center gap-3 border-b px-4 py-3">
      {isEditing ? (
        <Input
          autoFocus
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onBlur={save}
          onKeyDown={(event) => {
            if (event.key === 'Enter') save()
            if (event.key === 'Escape') setIsEditing(false)
          }}
          className="h-8 max-w-sm"
          data-testid="chat-title-input"
        />
      ) : (
        <button type="button" onClick={() => setIsEditing(true)} className="truncate text-left">
          <Typography variant="h6" className="truncate">
            {title}
          </Typography>
        </button>
      )}
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="ml-auto text-muted-foreground"
        onClick={onDelete}
        disabled={isDeleting}
      >
        Удалить
      </Button>
    </div>
  )
}
