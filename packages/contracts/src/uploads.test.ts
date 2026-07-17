import { describe, expect, test } from 'bun:test'

import { attachmentSchema, createUploadRequestSchema, createUploadResponseSchema } from './index'

describe('uploads contracts', () => {
  test('accepts allowed content types within the size limit', () => {
    expect(
      createUploadRequestSchema.parse({
        filename: 'brief.docx',
        contentType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        byteSize: 1024,
      }).contentType,
    ).toContain('wordprocessingml')

    for (const contentType of ['text/plain', 'image/jpeg', 'image/png'] as const) {
      expect(createUploadRequestSchema.parse({ filename: 'f', contentType, byteSize: 10 }).contentType).toBe(
        contentType,
      )
    }
  })

  test('rejects disallowed types and oversized uploads', () => {
    expect(() =>
      createUploadRequestSchema.parse({ filename: 'x.exe', contentType: 'application/x-msdownload', byteSize: 10 }),
    ).toThrow()
    expect(() =>
      createUploadRequestSchema.parse({ filename: 'big.png', contentType: 'image/png', byteSize: 10 * 1024 * 1024 + 1 }),
    ).toThrow()
  })

  test('validates the presigned upload response shape', () => {
    const response = {
      key: 'attachments/u1/2026/07/14/id-brief.docx',
      uploadUrl: 'https://s3.local/put?sig=1',
      method: 'PUT' as const,
      headers: { 'Content-Type': 'text/plain', 'x-amz-acl': 'private' },
      contentLength: 1024,
      expiresAt: '2026-07-14T00:00:00.000Z',
    }
    expect(createUploadResponseSchema.parse(response)).toEqual(response)
  })

  test('validates an artifact attachment', () => {
    const attachment = {
      id: 'att_1',
      messageId: 'msg_1',
      kind: 'artifact' as const,
      filename: 'deck.pptx',
      contentType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
      byteSize: 51200,
      downloadUrl: null,
      createdAt: '2026-07-14T00:00:00.000Z',
    }
    expect(attachmentSchema.parse(attachment)).toEqual(attachment)
    expect(() => attachmentSchema.parse({ ...attachment, kind: 'output' })).toThrow()
  })
})
