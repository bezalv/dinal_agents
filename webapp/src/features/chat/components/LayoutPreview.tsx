import { useState } from 'react'

import type { ConfirmLayoutRequest } from '@dinal-agents/contracts'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Typography } from '@/components/ui/typography'
import type { LayoutPreviewState } from '../use-chat-stream'

/**
 * Собрать confirm-запрос из правок сотрудника поверх предложенной раскладки.
 * Чистая функция (тестируется без DOM): перестановка размещённого считается только
 * при реально изменённом слайде; назначение слайда неразмещённому — добавляет его.
 */
export function buildConfirmRequest(
  preview: LayoutPreviewState,
  slideEdits: Record<string, number>,
  removed: Set<string>,
): ConfirmLayoutRequest {
  const placedIds = new Set(preview.placements.flatMap((p) => (p.imageId ? [p.imageId] : [])))
  const reassignments = Object.entries(slideEdits)
    .filter(([imageId]) => !removed.has(imageId))
    .filter(([imageId, slide]) => {
      const placement = preview.placements.find((p) => p.imageId === imageId)
      return placement ? placement.slide !== slide : !placedIds.has(imageId)
    })
    .map(([imageId, slide]) => ({ imageId, slide }))
  return {
    confirm: true,
    ...(reassignments.length > 0 ? { reassignments } : {}),
    ...(removed.size > 0 ? { remove: [...removed] } : {}),
  }
}

/**
 * Предпросмотр раскладки скринов (CC-06): «скрин → слайд · почему» + не размещённые.
 * MVP — структурные действия кнопками (переставить номер слайда, убрать, добавить
 * отложенный), НЕ визуальный редактор. Подтверждение уходит отдельным эндпоинтом.
 */
export function LayoutPreview({
  preview,
  onConfirm,
  disabled,
}: {
  preview: LayoutPreviewState
  onConfirm: (messageId: string, request: ConfirmLayoutRequest) => void
  disabled: boolean
}) {
  // Правки сотрудника поверх предложенной раскладки: imageId -> целевой слайд / убрать.
  const [slideEdits, setSlideEdits] = useState<Record<string, number>>({})
  const [removed, setRemoved] = useState<Set<string>>(new Set())

  const toggleRemoved = (imageId: string) => {
    setRemoved((current) => {
      const next = new Set(current)
      if (next.has(imageId)) next.delete(imageId)
      else next.add(imageId)
      return next
    })
  }

  const setSlide = (imageId: string, raw: string) => {
    const slide = Number.parseInt(raw, 10)
    setSlideEdits((current) => {
      const next = { ...current }
      if (Number.isNaN(slide) || slide < 1) delete next[imageId]
      else next[imageId] = slide
      return next
    })
  }

  const confirm = () => {
    onConfirm(preview.messageId, buildConfirmRequest(preview, slideEdits, removed))
  }

  return (
    <div className="border-b bg-muted/40 px-4 py-3" data-testid="layout-preview">
      <Typography variant="bodySm" className="font-medium">
        Раскладка скриншотов — проверьте перед сборкой
      </Typography>

      <ul className="mt-2 space-y-2">
        {preview.placements.map((placement) =>
          placement.imageId ? (
            <li key={placement.imageId} className="flex flex-wrap items-center gap-2" data-testid="layout-placement">
              <Typography variant="bodySm" className={removed.has(placement.imageId) ? 'line-through opacity-50' : ''}>
                {placement.imageId} → слайд {placement.slide} · {placement.thesis}
              </Typography>
              <Typography variant="bodySm" tone="muted">
                {placement.reason} ({Math.round(placement.matchConfidence * 100)}%)
              </Typography>
              <span className="ml-auto flex items-center gap-2">
                <Input
                  type="number"
                  min={1}
                  defaultValue={placement.slide}
                  onChange={(event) => setSlide(placement.imageId!, event.target.value)}
                  className="h-7 w-20"
                  aria-label={`Слайд для ${placement.imageId}`}
                  data-testid={`layout-slide-${placement.imageId}`}
                />
                <Button type="button" variant="ghost" size="sm" onClick={() => toggleRemoved(placement.imageId!)}>
                  {removed.has(placement.imageId) ? 'Вернуть' : 'Убрать'}
                </Button>
              </span>
            </li>
          ) : null,
        )}
      </ul>

      {preview.unplaced.length > 0 ? (
        <div className="mt-3">
          <Typography variant="bodySm" tone="muted">
            Не размещены:
          </Typography>
          <ul className="mt-1 space-y-1">
            {preview.unplaced.map((item) => (
              <li key={item.imageId} className="flex flex-wrap items-center gap-2" data-testid="layout-unplaced">
                <Typography variant="bodySm">
                  {item.filename} — {item.reason}
                </Typography>
                <span className="ml-auto flex items-center gap-2">
                  <Typography variant="bodySm" tone="muted">
                    → слайд
                  </Typography>
                  <Input
                    type="number"
                    min={1}
                    placeholder="—"
                    onChange={(event) => setSlide(item.imageId, event.target.value)}
                    className="h-7 w-20"
                    aria-label={`Слайд для ${item.filename}`}
                    data-testid={`layout-assign-${item.imageId}`}
                  />
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="mt-3">
        <Button type="button" onClick={confirm} disabled={disabled} data-testid="layout-confirm">
          Собрать колоду
        </Button>
      </div>
    </div>
  )
}
