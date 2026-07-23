import { describe, expect, test } from 'bun:test'

import {
  attachmentAnalysisSchema,
  attachmentSchema,
  type AttachmentAnalysis,
  type AttachmentDto,
} from './index'

const analyzedPhoto: AttachmentDto = {
  id: 'att_1',
  messageId: 'msg_1',
  kind: 'input',
  filename: 'IMG_2026.png',
  contentType: 'image/png',
  byteSize: 204800,
  downloadUrl: null,
  analysis: {
    kind: 'dashboard',
    topic: 'Реанимировано отказов',
    numbers: ['1 132 269 ₽', '312'],
    confidence: 0.82,
  },
  createdAt: '2026-07-20T00:00:00.000Z',
}

describe('attachment analysis contract', () => {
  test('parses an attachment carrying a vision analysis', () => {
    expect(attachmentSchema.parse(analyzedPhoto)).toEqual(analyzedPhoto)
  })

  test('allows an attachment without analysis (documents / artifacts / not yet analyzed)', () => {
    const { analysis: _analysis, ...withoutAnalysis } = analyzedPhoto
    expect(attachmentSchema.parse(withoutAnalysis)).toEqual(withoutAnalysis)
    // explicit null is also accepted (Json? column mapped to null)
    expect(attachmentSchema.parse({ ...withoutAnalysis, analysis: null }).analysis).toBeNull()
  })

  test('parses a broken/unrecognized image with zero confidence and no numbers', () => {
    const broken: AttachmentAnalysis = { kind: 'unrecognized', topic: 'не распознано', numbers: [], confidence: 0 }
    expect(attachmentAnalysisSchema.parse(broken)).toEqual(broken)
  })

  test('rejects an analysis kind outside the set', () => {
    expect(() =>
      attachmentAnalysisSchema.parse({ kind: 'screenshot', topic: 'x', numbers: [], confidence: 0.5 }),
    ).toThrow()
  })

  test('rejects a confidence outside 0..1', () => {
    expect(() =>
      attachmentAnalysisSchema.parse({ kind: 'photo', topic: 'x', numbers: [], confidence: 1.4 }),
    ).toThrow()
  })

  test('rejects an analysis missing required fields', () => {
    expect(() => attachmentAnalysisSchema.parse({ kind: 'chart', topic: 'x' })).toThrow()
  })
})
