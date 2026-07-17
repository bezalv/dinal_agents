import type { AttachmentDto, ChatMessageDto } from '@dinal-agents/contracts'

import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { Typography } from '@/components/ui/typography'
import { cn } from '@/lib/utils'

type ChatThreadProps = {
  messages: ChatMessageDto[]
  onRetry: (messageId: string) => void
  isStreaming: boolean
  stage: string | null
}

export function ChatThread({ messages, onRetry, isStreaming, stage }: ChatThreadProps) {
  if (messages.length === 0) {
    return (
      <div className="flex flex-1 items-center justify-center p-8">
        <Typography variant="bodySm" tone="muted">
          Напишите первое сообщение — агент ответит.
        </Typography>
      </div>
    )
  }

  return (
    <div className="flex flex-1 flex-col gap-4 p-4">
      {messages.map((message) => (
        <MessageBubble
          key={message.id}
          message={message}
          onRetry={onRetry}
          isStreaming={isStreaming}
          stage={stage}
        />
      ))}
    </div>
  )
}

function MessageBubble({
  message,
  onRetry,
  isStreaming,
  stage,
}: {
  message: ChatMessageDto
  onRetry: (messageId: string) => void
  isStreaming: boolean
  stage: string | null
}) {
  const isUser = message.role === 'user'
  const isWorking = message.role === 'assistant' && message.status === 'streaming' && message.content.length === 0
  const isFailed = message.status === 'failed'
  const artifacts = message.attachments.filter((attachment) => attachment.kind === 'artifact')
  const inputs = message.attachments.filter((attachment) => attachment.kind === 'input')

  return (
    <div
      data-testid="chat-message"
      data-role={message.role}
      data-status={message.status}
      className={cn('flex', isUser ? 'justify-end' : 'justify-start')}
    >
      <div
        className={cn(
          'grid max-w-[80%] gap-2 rounded-2xl px-4 py-2 text-sm',
          isUser ? 'bg-primary text-primary-foreground' : 'bg-muted text-foreground',
          isFailed && 'bg-destructive/10 text-foreground',
        )}
      >
        {inputs.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {inputs.map((attachment) => (
              <span key={attachment.id} className="rounded bg-background/60 px-2 py-0.5 text-xs">
                {attachment.filename}
              </span>
            ))}
          </div>
        )}

        {isWorking ? (
          <span className="flex items-center gap-2 text-muted-foreground">
            <Spinner className="size-3" />
            {stage ?? 'Печатает…'}
          </span>
        ) : (
          message.content.length > 0 && <span className="whitespace-pre-wrap">{message.content}</span>
        )}

        {artifacts.map((artifact) => (
          <ArtifactLink key={artifact.id} artifact={artifact} />
        ))}

        {isFailed && (
          <div className="grid gap-2">
            <Typography variant="bodySm" tone="muted">
              {message.error ?? 'Не удалось получить ответ.'}
            </Typography>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={isStreaming}
              onClick={() => onRetry(message.id)}
              data-testid="retry-button"
            >
              Повторить
            </Button>
          </div>
        )}
      </div>
    </div>
  )
}

function ArtifactLink({ artifact }: { artifact: AttachmentDto }) {
  if (!artifact.downloadUrl) return null
  return (
    <a
      href={artifact.downloadUrl}
      download={artifact.filename}
      data-testid="artifact-download"
      className="inline-flex w-fit items-center gap-2 rounded-md bg-background px-3 py-1.5 text-sm font-medium text-foreground hover:bg-background/80"
    >
      ⬇ Скачать {artifact.filename}
    </a>
  )
}
