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
  const chat = chatQuery.data?.chat ?? null
  const messages = chat?.messages ?? []
  const activeAgentKind = agents.find((agent) => agent.slug === chat?.agentSlug)?.kind ?? 'chat'

  const bottomRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages.length, stream.isStreaming])

  // Reconnect: if a job left an assistant message mid-run (e.g. after reload),
  // observe it to completion. Guarded so we subscribe once per message.
  const observedRef = useRef<string | null>(null)
  useEffect(() => {
    if (stream.isStreaming) return
    const running = messages.find((message) => message.role === 'assistant' && message.status === 'streaming')
    if (!running || observedRef.current === running.id) return
    observedRef.current = running.id
    void stream.observe(running.id)
  }, [messages, stream])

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
              disabled={stream.isStreaming}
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
                  isStreaming={stream.isStreaming}
                  stage={stream.stage}
                />
                <div ref={bottomRef} />
              </>
            )}
          </div>

          {activeChatId ? (
            <MessageComposer
              onSend={stream.send}
              onUpload={(file) => api.uploadFile(file)}
              disabled={stream.isStreaming || !chat}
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
