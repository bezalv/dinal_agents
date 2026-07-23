import { z } from 'zod'

import {
  agentsListResponseSchema,
  apiErrorSchema,
  chatDetailResponseSchema,
  chatsListResponseSchema,
  confirmLayoutRequestSchema,
  createChatRequestSchema,
  createUploadRequestSchema,
  createUploadResponseSchema,
  layoutPlacementSchema,
  layoutUnplacedSchema,
  renameChatRequestSchema,
  sendMessageRequestSchema,
  type AgentsListResponse,
  type ChatDetailResponse,
  type ChatsListResponse,
  type ChatStreamEvent,
  type ConfirmLayoutRequest,
  type CreateChatRequest,
  type RenameChatRequest,
  type SendMessageAttachment,
} from '@dinal-agents/contracts'

import { ApiRequestError, HttpClient } from '@/platform/api'
import { readSseStream } from './stream'

const baseUrl = (import.meta.env?.VITE_API_URL ?? 'http://localhost:3000').replace(/\/$/, '')

// CC-06: предпросмотр раскладки приостановленного presenter-job (persisted на backend).
export const layoutResponseSchema = z.object({
  placements: z.array(layoutPlacementSchema),
  unplaced: z.array(layoutUnplacedSchema),
})
export type LayoutResponse = z.infer<typeof layoutResponseSchema>

type ChatApiOptions = {
  getAccessToken: () => string | null
  refreshAccessToken: () => Promise<string | null>
}

function authHeaders(token: string | null): Record<string, string> | undefined {
  return token ? { Authorization: `Bearer ${token}` } : undefined
}

export class ChatApi {
  private readonly options: ChatApiOptions
  private readonly http: HttpClient

  constructor(options: ChatApiOptions, http = new HttpClient()) {
    this.options = options
    this.http = http
  }

  listAgents(): Promise<AgentsListResponse> {
    return this.authorized((token) =>
      this.http.request('/api/agents', agentsListResponseSchema, { headers: authHeaders(token) }),
    )
  }

  listChats(): Promise<ChatsListResponse> {
    return this.authorized((token) =>
      this.http.request('/api/chats', chatsListResponseSchema, { headers: authHeaders(token) }),
    )
  }

  getChat(chatId: string): Promise<ChatDetailResponse> {
    return this.authorized((token) =>
      this.http.request(`/api/chats/${chatId}`, chatDetailResponseSchema, { headers: authHeaders(token) }),
    )
  }

  createChat(input: CreateChatRequest): Promise<ChatDetailResponse> {
    const body = createChatRequestSchema.parse(input)
    return this.authorized((token) =>
      this.http.request('/api/chats', chatDetailResponseSchema, {
        method: 'POST',
        body,
        headers: authHeaders(token),
      }),
    )
  }

  renameChat(chatId: string, input: RenameChatRequest): Promise<ChatDetailResponse> {
    const body = renameChatRequestSchema.parse(input)
    return this.authorized((token) =>
      this.http.request(`/api/chats/${chatId}`, chatDetailResponseSchema, {
        method: 'PATCH',
        body,
        headers: authHeaders(token),
      }),
    )
  }

  async deleteChat(chatId: string): Promise<void> {
    await this.authorized((token) =>
      this.http.raw(`/api/chats/${chatId}`, { method: 'DELETE', headers: authHeaders(token) }),
    )
  }

  /** Presign + direct-upload a file to S3, returning the attachment reference. */
  async uploadFile(file: File): Promise<SendMessageAttachment> {
    const request = createUploadRequestSchema.parse({
      filename: file.name,
      contentType: file.type,
      byteSize: file.size,
    })
    const presign = await this.authorized((token) =>
      this.http.request('/api/uploads', createUploadResponseSchema, {
        method: 'POST',
        body: request,
        headers: authHeaders(token),
      }),
    )
    const put = await fetch(presign.uploadUrl, { method: presign.method, headers: presign.headers, body: file })
    if (!put.ok) {
      throw new ApiRequestError(put.status, 'INTERNAL_ERROR', 'Не удалось загрузить файл')
    }
    return { key: presign.key, filename: file.name, contentType: request.contentType, byteSize: file.size }
  }

  async streamMessage(
    chatId: string,
    content: string,
    attachments: SendMessageAttachment[],
    onEvent: (event: ChatStreamEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    const body = sendMessageRequestSchema.parse({
      content: content.length > 0 ? content : undefined,
      attachments: attachments.length > 0 ? attachments : undefined,
    })
    await this.streamPost(`/api/chats/${chatId}/messages`, body, onEvent, signal)
  }

  async retryMessage(
    chatId: string,
    messageId: string,
    onEvent: (event: ChatStreamEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    await this.streamPost(`/api/chats/${chatId}/messages/${messageId}/retry`, undefined, onEvent, signal)
  }

  /** CC-06: раскладка приостановленного job (восстановление предпросмотра после обрыва). */
  getLayout(chatId: string, messageId: string): Promise<LayoutResponse> {
    return this.authorized((token) =>
      this.http.request(`/api/chats/${chatId}/messages/${messageId}/layout`, layoutResponseSchema, {
        headers: authHeaders(token),
      }),
    )
  }

  /** CC-06: подтверждение раскладки кнопками — запускает рендер и стримит его события. */
  async confirmLayout(
    chatId: string,
    messageId: string,
    request: ConfirmLayoutRequest,
    onEvent: (event: ChatStreamEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    const body = confirmLayoutRequestSchema.parse(request)
    await this.streamPost(`/api/chats/${chatId}/messages/${messageId}/confirm-layout`, body, onEvent, signal)
  }

  /** Reconnect: observe a still-running job's remaining events (SSE, GET). */
  async observeJob(
    chatId: string,
    messageId: string,
    onEvent: (event: ChatStreamEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    const path = `/api/chats/${chatId}/messages/${messageId}/stream`
    let response = await this.rawStreamGet(path, this.options.getAccessToken(), signal)
    if (response.status === 401) {
      const refreshed = await this.options.refreshAccessToken()
      response = await this.rawStreamGet(path, refreshed, signal)
    }
    if (!response.ok || !response.body) throw await toStreamError(response)
    await readSseStream(response.body, onEvent)
  }

  private rawStreamGet(path: string, token: string | null, signal?: AbortSignal): Promise<Response> {
    return fetch(`${baseUrl}${path}`, { method: 'GET', credentials: 'include', headers: { ...authHeaders(token) }, signal })
  }

  private async streamPost(
    path: string,
    body: unknown,
    onEvent: (event: ChatStreamEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    let response = await this.rawStream(path, body, this.options.getAccessToken(), signal)
    if (response.status === 401) {
      const refreshed = await this.options.refreshAccessToken()
      response = await this.rawStream(path, body, refreshed, signal)
    }
    if (!response.ok || !response.body) {
      throw await toStreamError(response)
    }
    await readSseStream(response.body, onEvent)
  }

  private rawStream(path: string, body: unknown, token: string | null, signal?: AbortSignal): Promise<Response> {
    return fetch(`${baseUrl}${path}`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...authHeaders(token) },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
  }

  private async authorized<T>(run: (token: string | null) => Promise<T>): Promise<T> {
    try {
      return await run(this.options.getAccessToken())
    } catch (error) {
      if (error instanceof ApiRequestError && error.status === 401) {
        const refreshed = await this.options.refreshAccessToken()
        if (refreshed) return run(refreshed)
      }
      throw error
    }
  }
}

async function toStreamError(response: Response): Promise<ApiRequestError> {
  try {
    const parsed = apiErrorSchema.parse(await response.json())
    return new ApiRequestError(response.status, parsed.error.code, parsed.error.message)
  } catch {
    return new ApiRequestError(response.status, 'INTERNAL_ERROR', `Request failed with status ${response.status}`)
  }
}
