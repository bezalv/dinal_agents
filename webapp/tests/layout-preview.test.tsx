import { describe, expect, test } from 'bun:test'
import * as React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'

import { buildConfirmRequest, LayoutPreview } from '../src/features/chat/components/LayoutPreview'
import type { LayoutPreviewState } from '../src/features/chat/use-chat-stream'

const preview: LayoutPreviewState = {
  messageId: 'msg_1',
  placements: [
    {
      slide: 6,
      thesis: 'Отказы · результат',
      imageId: 'IMG_2026.png',
      matchConfidence: 0.9,
      reason: 'совпали числа: 1132269',
    },
  ],
  unplaced: [{ imageId: 'снимок.jpg', filename: 'снимок.jpg', reason: 'нет подходящего тезиса' }],
}

describe('LayoutPreview (CC-06)', () => {
  test('renders placements, unplaced list, and the confirm button', () => {
    const html = renderToStaticMarkup(
      <LayoutPreview preview={preview} onConfirm={() => {}} disabled={false} />,
    )
    expect(html).toContain('IMG_2026.png → слайд 6')
    expect(html).toContain('Отказы · результат')
    expect(html).toContain('совпали числа: 1132269 (90%)')
    expect(html).toContain('Не размещены:')
    expect(html).toContain('снимок.jpg — нет подходящего тезиса')
    expect(html).toContain('data-testid="layout-confirm"')
  })

  test('plain confirm carries no edits', () => {
    expect(buildConfirmRequest(preview, {}, new Set())).toEqual({ confirm: true })
  })

  test('changed slide becomes a reassignment; unchanged slide does not', () => {
    expect(buildConfirmRequest(preview, { 'IMG_2026.png': 6 }, new Set())).toEqual({ confirm: true })
    expect(buildConfirmRequest(preview, { 'IMG_2026.png': 8 }, new Set())).toEqual({
      confirm: true,
      reassignments: [{ imageId: 'IMG_2026.png', slide: 8 }],
    })
  })

  test('assigning a slide to an unplaced image adds it to the deck', () => {
    expect(buildConfirmRequest(preview, { 'снимок.jpg': 3 }, new Set())).toEqual({
      confirm: true,
      reassignments: [{ imageId: 'снимок.jpg', slide: 3 }],
    })
  })

  test('removal wins over a pending slide edit', () => {
    expect(buildConfirmRequest(preview, { 'IMG_2026.png': 8 }, new Set(['IMG_2026.png']))).toEqual({
      confirm: true,
      remove: ['IMG_2026.png'],
    })
  })
})
