import type { ConfirmLayoutRequest } from '@dinal-agents/contracts'

import { ChatFailure } from './errors'

/**
 * Правки раскладки предпросмотра (CC-06): перестановка/удаление скринов в спеке колоды.
 *
 * Спека для backend непрозрачна (контракт deck-сервиса), но `shot`-блоки — общий язык:
 * `{ type: 'shot', source: <имя файла> }` внутри `slides[].blocks[]`. Правки структурные
 * (двигаем/убираем блоки целиком), текст слайдов не трогается — дословность не задета.
 */

type ShotBlock = { type?: unknown; source?: unknown; region?: unknown } & Record<string, unknown>
type SlideLike = { blocks?: ShotBlock[] } & Record<string, unknown>
type SpecLike = { slides?: SlideLike[] } & Record<string, unknown>

function isShotOf(block: ShotBlock, imageId: string): boolean {
  return block.type === 'shot' && block.source === imageId
}

/** Применить подтверждение сотрудника к спеке. Возвращает НОВУЮ спеку (вход не мутируется). */
export function applyLayoutEdits(spec: unknown, request: ConfirmLayoutRequest): unknown {
  const cloned = JSON.parse(JSON.stringify(spec)) as SpecLike
  const slides = cloned.slides
  if (!Array.isArray(slides) || slides.length === 0) {
    throw new ChatFailure('invalid_layout_edit', 'Раскладка повреждена: в спеке нет слайдов.')
  }

  const removeShot = (imageId: string): ShotBlock | undefined => {
    for (const slide of slides) {
      const blocks = slide.blocks ?? []
      const index = blocks.findIndex((block) => isShotOf(block, imageId))
      if (index >= 0) return blocks.splice(index, 1)[0]
    }
    return undefined
  }

  for (const imageId of request.remove ?? []) {
    // Удаление отсутствующего скрина — не ошибка (идемпотентность повторного подтверждения).
    removeShot(imageId)
  }

  for (const edit of request.reassignments ?? []) {
    const target = slides[edit.slide - 1]
    if (!target) {
      throw new ChatFailure('invalid_layout_edit', `Слайда ${edit.slide} нет в колоде.`)
    }
    // Переставляемый скрин мог быть неразмещённым (unplaced) — тогда создаём shot заново.
    const shot = removeShot(edit.imageId) ?? { type: 'shot', source: edit.imageId }
    shot.region = shot.region ?? 'right'
    target.blocks = [...(target.blocks ?? []), shot]
  }

  return cloned
}
