import { createStorageObjectKey, type StorageService } from '../../../storage/service'
import type { AttachmentStorage } from '../application/ports'

const PPTX_CONTENT_TYPE = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'

/** Adapts the S3 StorageService to the chat AttachmentStorage port. */
export function createAttachmentStorage(storage: StorageService): AttachmentStorage {
  return {
    async presignDownload(storageKey) {
      const { downloadUrl } = await storage.createDownloadUrl({ key: storageKey })
      return downloadUrl
    },

    async putArtifact(input) {
      const key = createStorageObjectKey({
        namespace: 'artifacts',
        ownerId: input.ownerId,
        filename: input.filename,
      })
      const upload = await storage.createUploadUrl({
        key,
        contentType: input.contentType || PPTX_CONTENT_TYPE,
        byteSize: input.byteSize,
        visibility: 'private',
      })
      // Stream the artifact straight into S3 — no second in-memory copy.
      const response = await fetch(upload.uploadUrl, {
        method: 'PUT',
        headers: { ...upload.headers, 'Content-Length': String(input.byteSize) },
        body: input.body,
        duplex: 'half',
      } as RequestInit & { duplex: 'half' })
      if (!response.ok) {
        throw new Error(`Не удалось загрузить артефакт в хранилище: HTTP ${response.status}`)
      }
      return { storageKey: key }
    },
  }
}
