import type { AgentDto, ChatSummaryDto } from '@dinal-agents/contracts'

import { Button } from '@/components/ui/button'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Skeleton } from '@/components/ui/skeleton'
import { Typography } from '@/components/ui/typography'
import { cn } from '@/lib/utils'

type ChatSidebarProps = {
  agents: AgentDto[]
  chats: ChatSummaryDto[]
  activeChatId: string | null
  selectedAgent: string
  onSelectedAgentChange: (slug: string) => void
  onNewChat: () => void
  onSelectChat: (chatId: string) => void
  isCreating: boolean
  isLoading: boolean
}

export function ChatSidebar({
  agents,
  chats,
  activeChatId,
  selectedAgent,
  onSelectedAgentChange,
  onNewChat,
  onSelectChat,
  isCreating,
  isLoading,
}: ChatSidebarProps) {
  return (
    <aside className="flex w-full flex-col gap-4 border-b bg-muted/30 p-4 md:w-72 md:border-b-0 md:border-r">
      <div className="grid gap-2">
        <Typography variant="label" tone="muted">
          Агент
        </Typography>
        <NativeSelect
          data-testid="agent-select"
          value={selectedAgent}
          onChange={(event) => onSelectedAgentChange(event.target.value)}
          disabled={isLoading || agents.length === 0}
        >
          {agents.map((agent) => (
            <NativeSelectOption
              key={agent.slug}
              value={agent.slug}
              disabled={agent.availability !== 'available'}
            >
              {agent.name}
              {agent.availability !== 'available' ? ' (скоро)' : ''}
            </NativeSelectOption>
          ))}
        </NativeSelect>
        <Button type="button" onClick={onNewChat} disabled={isCreating || !selectedAgent} data-testid="new-chat-button">
          Новый чат
        </Button>
      </div>

      <div className="min-h-0 flex-1">
        {isLoading ? (
          <div className="grid gap-2">
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
          </div>
        ) : chats.length === 0 ? (
          <Typography variant="bodySm" tone="muted">
            Чатов пока нет. Создайте первый.
          </Typography>
        ) : (
          <ScrollArea className="h-full max-h-[50vh] md:max-h-full">
            <ul className="grid gap-1 pr-2">
              {chats.map((chat) => (
                <li key={chat.id}>
                  <button
                    type="button"
                    data-testid="chat-list-item"
                    onClick={() => onSelectChat(chat.id)}
                    className={cn(
                      'w-full truncate rounded-md px-3 py-2 text-left text-sm transition-colors',
                      chat.id === activeChatId
                        ? 'bg-secondary text-secondary-foreground'
                        : 'hover:bg-muted text-foreground',
                    )}
                  >
                    {chat.title}
                  </button>
                </li>
              ))}
            </ul>
          </ScrollArea>
        )}
      </div>
    </aside>
  )
}
