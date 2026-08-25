import type { AttachmentDto, ChatMessageDto } from '@dinal-agents/contracts'

import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { Typography } from '@/components/ui/typography'
import { cn } from '@/lib/utils'
import type { ChatStage } from '../use-chat-stream'

/**
 * Путь, который проходит материал сотрудника. Показываем его ЦЕЛИКОМ и отмечаем текущий
 * шаг: сборка идёт минутами, и одна строка «Компоную» на пустом экране не отвечает на
 * единственный вопрос человека — работает оно вообще или зависло (CC-26).
 *
 * Порядок здесь, а не на сервере: это представление. Сервер называет этапы (`label`),
 * шкала лишь знает, в каком порядке они идут.
 */
const DECK_STAGES = ['extract', 'analyze', 'compose', 'render'] as const
const DECK_STAGE_LABELS: Record<string, string> = {
  extract: 'Читаю документ',
  analyze: 'Смотрю фото',
  compose: 'Продумываю структуру',
  render: 'Собираю слайды',
}

function StageTrack({ stage }: { stage: ChatStage }) {
  const current = DECK_STAGES.indexOf(stage.key as (typeof DECK_STAGES)[number])
  // Этап не из колодного пути (обычный чат) — показываем как есть, шкале взяться неоткуда.
  if (current < 0) {
    return (
      <Typography variant="bodySm" tone="muted">
        {stage.label}
      </Typography>
    )
  }
  return (
    <ol className="grid gap-1" data-testid="stage-track">
      {DECK_STAGES.map((key, index) => (
        <li key={key} data-testid={`stage-${key}`} data-state={
          index < current ? 'done' : index === current ? 'current' : 'ahead'
        }>
          <Typography
            variant={index === current ? 'bodySmMedium' : 'bodySm'}
            tone={index === current ? 'default' : 'muted'}
            className={cn(index > current && 'opacity-50')}
          >
            {index < current ? '✓ ' : index === current ? '→ ' : '· '}
            {DECK_STAGE_LABELS[key] ?? key}
          </Typography>
        </li>
      ))}
    </ol>
  )
}

type ChatThreadProps = {
  messages: ChatMessageDto[]
  onRetry: (messageId: string) => void
  isStreaming: boolean
  stage: ChatStage | null
  /** Чат агента, который собирает колоду: повтор здесь стоит денег. */
  isDeckChat: boolean
}

export function ChatThread({ messages, onRetry, isStreaming, stage, isDeckChat }: ChatThreadProps) {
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
          isDeckChat={isDeckChat}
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
  isDeckChat,
}: {
  message: ChatMessageDto
  onRetry: (messageId: string) => void
  isStreaming: boolean
  stage: ChatStage | null
  isDeckChat: boolean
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
          <div className="flex items-start gap-2 text-muted-foreground">
            <Spinner className="mt-1 size-3 shrink-0" />
            {stage ? <StageTrack stage={stage} /> : <span>Печатает…</span>}
          </div>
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
            {/* Повтор сборки — это заново оплаченная работа модели. Сотрудник вправе
                знать это ДО нажатия: на живом прогоне (CC-26) неудачная сборка стоила
                27 ₽, и кнопка предлагала повторить их молча. */}
            {isDeckChat && (
              <Typography variant="bodySm" tone="muted" data-testid="retry-cost-notice">
                Повтор запустит сборку заново — она платная.
              </Typography>
            )}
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
