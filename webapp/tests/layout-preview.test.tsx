import { describe, expect, test } from 'bun:test'
import * as React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'

import { buildConfirmRequest, LayoutPreview } from '../src/features/chat/components/LayoutPreview'
import type { LayoutPreviewState } from '../src/features/chat/use-chat-stream'

const preview: LayoutPreviewState = {
  chatId: 'chat_1',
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
    expect(html).toContain('Не нашлось места — укажите слайд (1–6):')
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

describe('LayoutPreview: язык и подсказки (CC-27 Ф2)', () => {
  test('называет приложенное так, как его прислал сотрудник, и подсказывает диапазон слайдов', () => {
    const preview = {
      chatId: 'c1',
      messageId: 'm1',
      placements: [
        { slide: 1, thesis: 'Отель ЮГРА', imageId: 'фото.jpg', matchConfidence: 0.35, reason: 'тема пересекается: отель' },
        { slide: 11, thesis: 'Готовность объекта', imageId: 'вход.jpg', matchConfidence: 0.2, reason: 'лучшая догадка' },
      ],
      unplaced: [{ imageId: 'здание.jpg', filename: 'здание.jpg', reason: 'не понял, куда поставить: «здание компании» — укажите слайд' }],
    }
    const html = renderToStaticMarkup(
      <LayoutPreview preview={preview} onConfirm={() => {}} disabled={false} />,
    )
    // Заголовок про фотографии тоже, а не только про скриншоты систем.
    expect(html).toContain('Фото и скриншоты — проверьте перед сборкой')
    // Диапазон номеров виден в подсказке, в placeholder и в ограничении поля.
    expect(html).toContain('Не нашлось места — укажите слайд (1–11):')
    expect(html).toContain('placeholder="1–11"')
    expect(html).toContain('max="11"')
    // Внутренняя формулировка «слайд-доказательство» человеку не показывается.
    expect(html).not.toContain('слайда-доказательства')
  })
})
