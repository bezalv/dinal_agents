import { useRef, useState, type KeyboardEvent } from 'react'

import type { SendMessageAttachment } from '@dinal-agents/contracts'

import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { Typography } from '@/components/ui/typography'

type MessageComposerProps = {
  onSend: (content: string, attachments: SendMessageAttachment[]) => void
  onUpload: (file: File) => Promise<SendMessageAttachment>
  disabled: boolean
  allowAttachments: boolean
}

const ACCEPT = '.docx,.txt,image/jpeg,image/png'

export function MessageComposer({ onSend, onUpload, disabled, allowAttachments }: MessageComposerProps) {
  const [value, setValue] = useState('')
  const [attachments, setAttachments] = useState<SendMessageAttachment[]>([])
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  const submit = () => {
    const content = value.trim()
    if ((content.length === 0 && attachments.length === 0) || disabled || uploading) return
    onSend(content, attachments)
    setValue('')
    setAttachments([])
  }

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      submit()
    }
  }

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return
    setUploadError(null)
    setUploading(true)
    try {
      const uploaded = await Promise.all(Array.from(files).map((file) => onUpload(file)))
      setAttachments((current) => [...current, ...uploaded])
    } catch {
      setUploadError('Не удалось загрузить файл. Проверьте тип и размер (≤10 МБ).')
    } finally {
      setUploading(false)
      if (fileInput.current) fileInput.current.value = ''
    }
  }

  return (
    <div className="grid gap-2 border-t bg-background p-4">
      {attachments.length > 0 && (
        <div className="flex flex-wrap gap-2" data-testid="composer-attachments">
          {attachments.map((attachment) => (
            <span
              key={attachment.key}
              className="flex items-center gap-1 rounded-md bg-muted px-2 py-1 text-xs text-foreground"
            >
              {attachment.filename}
              <button
                type="button"
                className="text-muted-foreground hover:text-foreground"
                onClick={() => setAttachments((current) => current.filter((item) => item.key !== attachment.key))}
                aria-label={`Убрать ${attachment.filename}`}
              >
                ×
              </button>
            </span>
          ))}
        </div>
      )}
      {uploadError && (
        <Typography variant="bodySm" tone="muted">
          {uploadError}
        </Typography>
      )}
      <div className="flex items-end gap-2">
        {allowAttachments && (
          <>
            <input
              ref={fileInput}
              type="file"
              accept={ACCEPT}
              multiple
              className="hidden"
              data-testid="composer-file-input"
              onChange={(event) => void handleFiles(event.target.files)}
            />
            <Button
              type="button"
              variant="outline"
              disabled={disabled || uploading}
              onClick={() => fileInput.current?.click()}
              data-testid="composer-attach"
            >
              {uploading ? 'Загрузка…' : 'Файл'}
            </Button>
          </>
        )}
        <Textarea
          data-testid="composer-input"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Напишите сообщение…"
          rows={2}
          className="max-h-40 min-h-[44px] flex-1 resize-none"
        />
        <Button
          type="button"
          onClick={submit}
          disabled={disabled || uploading || (value.trim().length === 0 && attachments.length === 0)}
          data-testid="composer-send"
        >
          Отправить
        </Button>
      </div>
    </div>
  )
}
