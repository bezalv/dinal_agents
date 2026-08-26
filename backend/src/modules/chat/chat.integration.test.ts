import { afterAll, beforeEach, describe, expect, test } from 'bun:test'

import type { ChatStreamEvent } from '@dinal-agents/contracts'

import { createApp } from '../../app'
import { createPrisma } from '../../db'
import type { AppEnv } from '../../env'
import type { DeckClient, LlmProvider } from './index'
import { createPrismaChatRepository } from './infrastructure/chat-repository'
import { createFakeDeckClient } from './infrastructure/deck-fake'
import { createFakeLlmProvider } from './infrastructure/fake-provider'

const databaseUrl = process.env.TEST_DATABASE_URL
const maybeDescribe = databaseUrl ? describe : describe.skip

maybeDescribe('chat API integration', () => {
  const env: AppEnv = {
    PORT: 3000,
    DATABASE_URL: databaseUrl!,
    JWT_SECRET: '12345678901234567890123456789012',
    CORS_ORIGINS: ['http://localhost:5173'],
    ACCESS_TOKEN_TTL_SECONDS: 60,
    REFRESH_TOKEN_TTL_DAYS: 30,
    COOKIE_SECURE: false,
    SPACES_UPLOAD_MAX_BYTES: 10 * 1024 * 1024,
    SPACES_UPLOAD_URL_TTL_SECONDS: 900,
    SPACES_DOWNLOAD_URL_TTL_SECONDS: 300,
    SPACES_PUBLIC_CACHE_CONTROL: 'public, max-age=31536000, immutable',
    POLZA_API_KEY: 'test-polza-key',
    POLZA_BASE_URL: 'https://polza.ai/api/v1',
    CHAT_LLM_FAKE: true,
    SPACES_REGION: 'us-east-1',
    SPACES_BUCKET: 'dinal-agents',
    SPACES_ENDPOINT: 'http://localhost:9000',
    SPACES_ACCESS_KEY_ID: 'minioadmin',
    SPACES_SECRET_ACCESS_KEY: 'minioadmin',
    SPACES_FORCE_PATH_STYLE: true,
    DECK_SERVICE_URL: 'http://127.0.0.1:8787',
    DECK_FAKE: true,
    DECK_ARTIFACT_MAX_BYTES: 25 * 1024 * 1024,
    ATTACHMENT_MAX_PHOTOS: 20,
  }
  const prisma = createPrisma(databaseUrl!)

  const buildApp = (provider?: LlmProvider, deckClient?: DeckClient) =>
    createApp({
      env,
      prisma,
      chatProvider: provider ?? createFakeLlmProvider(),
      deckClient: deckClient ?? createFakeDeckClient(),
    })

  let emailSeq = 0
  const uniqueEmail = () => `chat-user-${(emailSeq += 1)}@example.com`

  const authHeaders = (token: string) => ({ Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' })

  async function register(app: ReturnType<typeof buildApp>): Promise<string> {
    const response = await app.request('/api/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: uniqueEmail(), password: 'password123' }),
    })
    expect(response.status).toBe(201)
    return (await response.json()).accessToken as string
  }

  function createChat(app: ReturnType<typeof buildApp>, token: string, agentSlug = 'pr-writer') {
    return app.request('/api/chats', {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({ agentSlug }),
    })
  }

  async function sendMessage(app: ReturnType<typeof buildApp>, token: string, chatId: string, content: string) {
    const response = await app.request(`/api/chats/${chatId}/messages`, {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({ content }),
    })
    return { response, events: parseSse(await response.text()) }
  }

  function parseSse(text: string): ChatStreamEvent[] {
    return text
      .split('\n')
      .filter((line) => line.startsWith('data:'))
      .map((line) => JSON.parse(line.slice('data:'.length).trim()) as ChatStreamEvent)
  }

  beforeEach(async () => {
    await prisma.message.deleteMany()
    await prisma.chat.deleteMany()
    await prisma.authSession.deleteMany()
    await prisma.user.deleteMany()
  })

  afterAll(async () => {
    await prisma.$disconnect()
  })

  test('supports the full chat CRUD lifecycle', async () => {
    const app = buildApp()
    const token = await register(app)

    const created = await createChat(app, token)
    expect(created.status).toBe(201)
    const { chat } = await created.json()
    expect(chat.agentSlug).toBe('pr-writer')
    expect(chat.messages).toHaveLength(0)

    const list = await app.request('/api/chats', { headers: authHeaders(token) })
    expect((await list.json()).chats).toHaveLength(1)

    const renamed = await app.request(`/api/chats/${chat.id}`, {
      method: 'PATCH',
      headers: authHeaders(token),
      body: JSON.stringify({ title: 'Мой чат' }),
    })
    expect((await renamed.json()).chat.title).toBe('Мой чат')

    const deleted = await app.request(`/api/chats/${chat.id}`, { method: 'DELETE', headers: authHeaders(token) })
    expect(deleted.status).toBe(204)

    const gone = await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })
    expect(gone.status).toBe(404)
  })

  test('creates a chat with the available presenter job agent', async () => {
    const app = buildApp()
    const token = await register(app)
    const response = await createChat(app, token, 'presenter')
    expect(response.status).toBe(201)
    expect((await response.json()).chat.agentSlug).toBe('presenter')
  })

  test('returns 404 for an unknown agent slug', async () => {
    const app = buildApp()
    const token = await register(app)
    const response = await createChat(app, token, 'does-not-exist')
    expect(response.status).toBe(404)
  })

  test("reports another user's chat as not found, never 403", async () => {
    const app = buildApp()
    const ownerToken = await register(app)
    const intruderToken = await register(app)
    const { chat } = await (await createChat(app, ownerToken)).json()

    const response = await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(intruderToken) })
    expect(response.status).toBe(404)
  })

  test('streams a reply, titles the chat, and persists usage', async () => {
    const app = buildApp(
      createFakeLlmProvider({
        reply: () => 'Готовый пост про запуск',
        usage: { promptTokens: 20, completionTokens: 6, costRub: 0.05 },
      }),
    )
    const token = await register(app)
    const { chat } = await (await createChat(app, token)).json()

    const { response, events } = await sendMessage(app, token, chat.id, 'Напиши пост про запуск')
    expect(response.status).toBe(200)
    expect(response.headers.get('content-type')).toContain('text/event-stream')
    expect(events.some((event) => event.type === 'token')).toBe(true)
    expect(events.at(-1)?.type).toBe('done')

    const reloaded = await (await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })).json()
    expect(reloaded.chat.title).toBe('Напиши пост про запуск')
    expect(reloaded.chat.messages).toHaveLength(2)
    const assistant = reloaded.chat.messages.find((message: { role: string }) => message.role === 'assistant')
    expect(assistant.status).toBe('completed')
    expect(assistant.content).toContain('Готовый пост')
    expect(assistant.promptTokens).toBe(20)
    expect(assistant.completionTokens).toBe(6)
    expect(assistant.costRub).toBe(0.05)
  })

  test('on provider failure saves the partial reply as failed and emits an error event', async () => {
    const app = buildApp(createFakeLlmProvider({ reply: () => 'один два три четыре пять', failAfter: 2 }))
    const token = await register(app)
    const { chat } = await (await createChat(app, token)).json()

    const { events } = await sendMessage(app, token, chat.id, 'Привет')
    expect(events.at(-1)?.type).toBe('error')

    const reloaded = await (await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })).json()
    const assistant = reloaded.chat.messages.find((message: { role: string }) => message.role === 'assistant')
    expect(assistant.status).toBe('failed')
    expect(assistant.content.length).toBeGreaterThan(0) // partial (already paid for) preserved
    expect(assistant.error).toBeTruthy()
  })

  test('a client abort saves the partial reply as failed, not left streaming', async () => {
    const app = buildApp(createFakeLlmProvider({ reply: () => 'один два три четыре', abortAfter: 1 }))
    const token = await register(app)
    const { chat } = await (await createChat(app, token)).json()

    const { events } = await sendMessage(app, token, chat.id, 'Привет')
    expect(events.at(-1)?.type).toBe('error')

    const reloaded = await (await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })).json()
    const assistant = reloaded.chat.messages.find((message: { role: string }) => message.role === 'assistant')
    expect(assistant.status).toBe('failed')
  })

  test('retry re-runs a failed message to completion', async () => {
    let call = 0
    const scripted: LlmProvider = {
      async *stream() {
        call += 1
        if (call === 1) throw new Error('first attempt fails')
        yield { type: 'token', text: 'Успех' }
        yield { type: 'done', usage: { promptTokens: 5, completionTokens: 1, costRub: 0.02 } }
      },
    }
    const app = buildApp(scripted)
    const token = await register(app)
    const { chat } = await (await createChat(app, token)).json()

    const first = await sendMessage(app, token, chat.id, 'Привет')
    expect(first.events.at(-1)?.type).toBe('error')

    const afterFail = await (await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })).json()
    const failed = afterFail.chat.messages.find((message: { role: string }) => message.role === 'assistant')
    expect(failed.status).toBe('failed')

    const retry = await app.request(`/api/chats/${chat.id}/messages/${failed.id}/retry`, {
      method: 'POST',
      headers: authHeaders(token),
    })
    const retryEvents = parseSse(await retry.text())
    expect(retryEvents.at(-1)?.type).toBe('done')

    const afterRetry = await (await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })).json()
    const assistants = afterRetry.chat.messages.filter((message: { role: string }) => message.role === 'assistant')
    expect(assistants).toHaveLength(1) // regenerated in place, no duplicate
    expect(assistants[0].status).toBe('completed')
    expect(assistants[0].content).toBe('Успех')
  })

  // --- CC-03: uploads + presenter job agent ---

  const docContentType = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

  test('issues a presigned upload URL and rejects unsupported types', async () => {
    const app = buildApp()
    const token = await register(app)

    const ok = await app.request('/api/uploads', {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({ filename: 'brief.docx', contentType: docContentType, byteSize: 1024 }),
    })
    expect(ok.status).toBe(201)
    const body = await ok.json()
    expect(body.key).toContain('attachments/')
    expect(body.uploadUrl.startsWith('http')).toBe(true)

    const bad = await app.request('/api/uploads', {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({ filename: 'x.exe', contentType: 'application/x-msdownload', byteSize: 10 }),
    })
    expect(bad.status).toBe(400)
  })

  test('presenter job: streams stages, stores the artifact + usage, download link is live', async () => {
    const app = buildApp(undefined, createFakeDeckClient())
    const token = await register(app)
    const { chat } = await (await createChat(app, token, 'presenter')).json()

    const response = await app.request(`/api/chats/${chat.id}/messages`, {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({ content: 'Материал: рассказ про запуск продукта.' }),
    })
    expect(response.status).toBe(200)
    const events = parseSse(await response.text())
    expect(events.some((event) => event.type === 'stage')).toBe(true)
    expect(events.some((event) => event.type === 'artifact')).toBe(true)
    expect(events.at(-1)?.type).toBe('done')

    const reloaded = await (await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })).json()
    const assistant = reloaded.chat.messages.find((message: { role: string }) => message.role === 'assistant')
    expect(assistant.status).toBe('completed')
    expect(assistant.costRub).toBe(0.31)
    const artifact = assistant.attachments.find((attachment: { kind: string }) => attachment.kind === 'artifact')
    expect(artifact.filename).toBe('deck.pptx')
    expect(artifact.downloadUrl.startsWith('http')).toBe(true)

    const download = await fetch(artifact.downloadUrl)
    expect(download.status).toBe(200)
  })

  test('presenter job: warns about photos not matched by name', async () => {
    const app = buildApp(undefined, createFakeDeckClient({ missingPhotos: ['schema.png'] }))
    const token = await register(app)
    const { chat } = await (await createChat(app, token, 'presenter')).json()

    const response = await app.request(`/api/chats/${chat.id}/messages`, {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({ content: 'Материал с [фото: schema.png].' }),
    })
    const events = parseSse(await response.text())
    const notice = events.find((event) => event.type === 'notice')
    expect(notice).toBeDefined()
    expect((notice as { message: string }).message).toContain('schema.png')
  })

  test('presenter job: deck failure fails the message; retry recovers', async () => {
    let attempt = 0
    const flaky: DeckClient = {
      async *generate() {
        attempt += 1
        yield { type: 'stage', stage: 'extract' }
        if (attempt === 1) throw new Error('deck-service down')
        yield { type: 'stage', stage: 'render' }
        yield {
          type: 'done',
          artifactId: 'retry-artifact',
          byteSize: 7,
          slides: 3,
          usage: { promptTokens: 1, completionTokens: 1, costRub: 0.1 },
          missingPhotos: [],
          simplifiedSlides: [],
        }
      },
      // Эти тесты гоняют job без фото — двухфазный путь (CC-06) здесь не используется.
      async *plan() {
        throw new Error('plan не используется в этом тесте')
      },
      async *renderDeck() {
        throw new Error('renderDeck не используется в этом тесте')
      },
      async openArtifact() {
        return new Response(new TextEncoder().encode('PK fake')).body as ReadableStream<Uint8Array>
      },
    }
    const app = buildApp(undefined, flaky)
    const token = await register(app)
    const { chat } = await (await createChat(app, token, 'presenter')).json()

    const first = parseSse(
      await (
        await app.request(`/api/chats/${chat.id}/messages`, {
          method: 'POST',
          headers: authHeaders(token),
          body: JSON.stringify({ content: 'текст материала' }),
        })
      ).text(),
    )
    expect(first.at(-1)?.type).toBe('error')

    const afterFail = await (await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })).json()
    const failed = afterFail.chat.messages.find((message: { role: string }) => message.role === 'assistant')
    expect(failed.status).toBe('failed')
    // Сотруднику — что случилось и что делают дальше; внутренности («KeyError: 'role'»,
    // имена модулей, стектрейс) остаются в логе (CC-26 -> CC-27 Ф2).
    expect(failed.error).toBe('Не получилось собрать презентацию, мы уже разбираемся.')
    expect(failed.error).not.toContain('deck-service')

    const retry = parseSse(
      await (
        await app.request(`/api/chats/${chat.id}/messages/${failed.id}/retry`, {
          method: 'POST',
          headers: authHeaders(token),
        })
      ).text(),
    )
    expect(retry.at(-1)?.type).toBe('done')

    const afterRetry = await (await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })).json()
    const assistants = afterRetry.chat.messages.filter((message: { role: string }) => message.role === 'assistant')
    expect(assistants).toHaveLength(1)
    expect(assistants[0].status).toBe('completed')
  })

  test('presenter job: warns that chat text is ignored when a document is attached', async () => {
    const app = buildApp(undefined, createFakeDeckClient())
    const token = await register(app)
    const { chat } = await (await createChat(app, token, 'presenter')).json()

    const docBytes = new TextEncoder().encode('Материал документа для презентации.')
    const presign = await (
      await app.request('/api/uploads', {
        method: 'POST',
        headers: authHeaders(token),
        body: JSON.stringify({ filename: 'brief.txt', contentType: 'text/plain', byteSize: docBytes.byteLength }),
      })
    ).json()
    const put = await fetch(presign.uploadUrl, { method: presign.method, headers: presign.headers, body: docBytes })
    expect(put.ok).toBe(true)

    const response = await app.request(`/api/chats/${chat.id}/messages`, {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({
        content: 'этот текст должен быть проигнорирован',
        attachments: [
          { key: presign.key, filename: 'brief.txt', contentType: 'text/plain', byteSize: docBytes.byteLength },
        ],
      }),
    })
    const events = parseSse(await response.text())
    const notice = events.find((event) => event.type === 'notice')
    expect(notice).toBeDefined()
    expect((notice as { message: string }).message).toContain('проигнорирован')
    expect(events.at(-1)?.type).toBe('done')
  })

  test('rejects an attachment key not owned by the user', async () => {
    const app = buildApp()
    const token = await register(app)
    const { chat } = await (await createChat(app, token, 'presenter')).json()

    const response = await app.request(`/api/chats/${chat.id}/messages`, {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({
        content: '',
        attachments: [
          { key: 'attachments/someone-else/x-brief.docx', filename: 'brief.docx', contentType: docContentType, byteSize: 100 },
        ],
      }),
    })
    expect(response.status).toBe(400)
  })

  test('a client disconnect does not cancel a running job', async () => {
    let release = () => {}
    const gate = new Promise<void>((resolve) => {
      release = resolve
    })
    const gatedDeck: DeckClient = {
      async *generate() {
        yield { type: 'stage', stage: 'extract' }
        yield { type: 'stage', stage: 'compose' }
        await gate // block before finishing — the "tab" closes here
        yield { type: 'stage', stage: 'render' }
        yield {
          type: 'done',
          artifactId: 'gated-artifact',
          byteSize: 7,
          slides: 3,
          usage: { promptTokens: 1, completionTokens: 1, costRub: 0.2 },
          missingPhotos: [],
          simplifiedSlides: [],
        }
      },
      async *plan() {
        throw new Error('plan не используется в этом тесте')
      },
      async *renderDeck() {
        throw new Error('renderDeck не используется в этом тесте')
      },
      async openArtifact() {
        return new Response(new TextEncoder().encode('PK fake')).body as ReadableStream<Uint8Array>
      },
    }
    const app = buildApp(undefined, gatedDeck)
    const token = await register(app)
    const { chat } = await (await createChat(app, token, 'presenter')).json()

    // Fire the job and walk away WITHOUT reading the SSE stream: the run is
    // detached (void runJob), so it must finish and persist on its own.
    await app.request(`/api/chats/${chat.id}/messages`, {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({ content: 'материал' }),
    })
    await new Promise((resolve) => setTimeout(resolve, 100)) // let the run reach the gate
    release() // no observer is reading — the run keeps going regardless

    let status: string | undefined
    for (let i = 0; i < 80; i += 1) {
      const reloaded = await (await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })).json()
      status = reloaded.chat.messages.find((message: { role: string }) => message.role === 'assistant')?.status
      if (status === 'completed') break
      await new Promise((resolve) => setTimeout(resolve, 50))
    }
    expect(status).toBe('completed')
  })

  // --- CC-06: пауза предпросмотра раскладки + подтверждение ---

  /** Presign выдаёт валидный ключ attachments/<userId>/… — сам файл фейку не нужен. */
  async function presignPhotoKey(app: ReturnType<typeof buildApp>, token: string, filename: string) {
    const response = await app.request('/api/uploads', {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({ filename, contentType: 'image/png', byteSize: 2048 }),
    })
    expect(response.status).toBe(201)
    return (await response.json()).key as string
  }

  async function startPausedPresenterJob(app: ReturnType<typeof buildApp>, token: string) {
    const { chat } = await (await createChat(app, token, 'presenter')).json()
    const key = await presignPhotoKey(app, token, 'IMG_2026.png')
    const response = await app.request(`/api/chats/${chat.id}/messages`, {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({
        content: 'Продающий текст с доказательством на 1 132 269 ₽.',
        attachments: [{ key, filename: 'IMG_2026.png', contentType: 'image/png', byteSize: 2048 }],
      }),
    })
    const events = parseSse(await response.text())
    const reloaded = await (await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })).json()
    const assistant = reloaded.chat.messages.find((message: { role: string }) => message.role === 'assistant')
    return { chat, events, assistant }
  }

  test('presenter job with photos pauses on layout preview, caches vision, survives sweep', async () => {
    const app = buildApp()
    const token = await register(app)
    const { chat, events, assistant } = await startPausedPresenterJob(app, token)

    // стрим закончился предпросмотром, а не done — job на паузе
    const preview = events.find((event) => event.type === 'layout_preview')
    expect(preview).toBeDefined()
    expect((preview as { placements: { imageId: string }[] }).placements[0]?.imageId).toBe('IMG_2026.png')
    expect(events.some((event) => event.type === 'done')).toBe(false)
    expect(assistant.status).toBe('awaiting_layout')

    // кэш vision сохранён в Attachment.analysis (повторный прогон зрение не платит)
    const stored = await prisma.attachment.findFirst({ where: { filename: 'IMG_2026.png' } })
    expect(stored?.analysis).toMatchObject({ kind: 'dashboard' })

    // «обрыв вкладки»: раскладка восстанавливается отдельным GET (persisted)
    const layout = await (
      await app.request(`/api/chats/${chat.id}/messages/${assistant.id}/layout`, { headers: authHeaders(token) })
    ).json()
    expect(layout.placements[0]).toMatchObject({ imageId: 'IMG_2026.png', matchConfidence: 0.9 })

    // зомби-sweep НЕ трогает легитимную паузу (пережила бы рестарт backend)
    const swept = await prisma.message.updateMany({
      where: { status: { in: ['pending', 'streaming'] } },
      data: { status: 'failed' },
    })
    void swept
    const still = await prisma.message.findUniqueOrThrow({ where: { id: assistant.id } })
    expect(still.status).toBe('awaiting_layout')
  })

  test('confirm-layout applies edits and resumes to a live artifact', async () => {
    const app = buildApp()
    const token = await register(app)
    const { chat, assistant } = await startPausedPresenterJob(app, token)

    const confirm = await app.request(`/api/chats/${chat.id}/messages/${assistant.id}/confirm-layout`, {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({ confirm: true, reassignments: [{ imageId: 'IMG_2026.png', slide: 1 }] }),
    })
    expect(confirm.status).toBe(200)
    const events = parseSse(await confirm.text())
    expect(events.some((event) => event.type === 'stage' && event.stage === 'render')).toBe(true)
    expect(events.some((event) => event.type === 'artifact')).toBe(true)
    expect(events.at(-1)?.type).toBe('done')

    const reloaded = await (await app.request(`/api/chats/${chat.id}`, { headers: authHeaders(token) })).json()
    const finished = reloaded.chat.messages.find((message: { role: string }) => message.role === 'assistant')
    expect(finished.status).toBe('completed')
    const artifact = finished.attachments.find((attachment: { kind: string }) => attachment.kind === 'artifact')
    expect(artifact.downloadUrl.startsWith('http')).toBe(true)
    expect((await fetch(artifact.downloadUrl)).status).toBe(200)

    // Расход СУММИРУЕТСЯ по этапам. Платных этапов два — планирование (0.21 у фейка) и
    // сборка (0.05), — и завершение не должно затирать первый вторым. Раньше в базе
    // оставался null при реально потраченных деньгах, и отчёт по расходам строить было
    // не на чем.
    expect(Number(finished.costRub)).toBeCloseTo(0.26, 5)
    expect(finished.promptTokens).toBe(40)
    expect(finished.completionTokens).toBe(80)

    // правка сотрудника легла в persisted-спеку: shot переехал на слайд 1
    const row = await prisma.message.findUniqueOrThrow({ where: { id: assistant.id } })
    const layout = row.pendingLayout as { spec: { slides: { blocks?: { type?: string; source?: string }[] }[] } }
    expect(layout.spec.slides[0]?.blocks?.some((b) => b.type === 'shot' && b.source === 'IMG_2026.png')).toBe(true)

    // повторное подтверждение — 409 (раскладка уже не ждёт)
    const again = await app.request(`/api/chats/${chat.id}/messages/${assistant.id}/confirm-layout`, {
      method: 'POST',
      headers: authHeaders(token),
      body: JSON.stringify({ confirm: true }),
    })
    expect(again.status).toBe(409)
  })

  test('колода, отбракованная по размеру, не уносит с собой оплаченный рендер', async () => {
    // Между «deck-сервис вернул done» и «сообщение completed» есть работа, способная
    // упасть: проверка размера, выгрузка в S3, вложение. Провал пишется через
    // failAssistantMessage, который расход не сохраняет, — значит расход обязан быть
    // записан раньше, иначе оплаченный рендер исчезает из отчёта.
    const app = createApp({
      env: { ...env, DECK_ARTIFACT_MAX_BYTES: 1 },
      prisma,
      chatProvider: createFakeLlmProvider(),
      deckClient: createFakeDeckClient(),
    })
    const token = await register(app)
    const { chat } = await (await createChat(app, token, 'presenter')).json()

    const events = parseSse(
      await (
        await app.request(`/api/chats/${chat.id}/messages`, {
          method: 'POST',
          headers: authHeaders(token),
          body: JSON.stringify({ content: 'текст материала' }),
        })
      ).text(),
    )
    expect(events.at(-1)?.type).toBe('error')

    const assistant = await prisma.message.findFirstOrThrow({
      where: { chatId: chat.id, role: 'assistant' },
    })
    expect(assistant.status).toBe('failed')
    expect(Number(assistant.costRub)).toBeCloseTo(0.31, 5)
    expect(assistant.promptTokens).toBe(40)
  })

  test('повтор после оплаченного плана копит расход, а не обнуляет его', async () => {
    // Самый обидный сценарий отчёта: план отработал и деньги ушли, рендер упал,
    // сотрудник нажал «Повторить». Если повтор чистит колонки, оплаченный план
    // пропадает из отчёта — при том, что провайдеру за него уже заплачено.
    const fake = createFakeDeckClient()
    let renderAttempt = 0
    const flakyRender: DeckClient = {
      ...fake,
      async *renderDeck(input) {
        renderAttempt += 1
        if (renderAttempt === 1) throw new Error('deck-service упал на рендере')
        yield* fake.renderDeck(input)
      },
    }
    const app = buildApp(undefined, flakyRender)
    const token = await register(app)
    const { chat, assistant } = await startPausedPresenterJob(app, token)

    const confirmUrl = `/api/chats/${chat.id}/messages/${assistant.id}/confirm-layout`
    const confirmBody = { method: 'POST', headers: authHeaders(token), body: JSON.stringify({ confirm: true }) }

    const failedRender = parseSse(await (await app.request(confirmUrl, confirmBody)).text())
    expect(failedRender.at(-1)?.type).toBe('error')

    // Рендер провалился — но расход плана обязан остаться на сообщении.
    const afterFail = await prisma.message.findUniqueOrThrow({ where: { id: assistant.id } })
    expect(afterFail.status).toBe('failed')
    expect(Number(afterFail.costRub)).toBeCloseTo(0.21, 5)

    const retry = parseSse(
      await (
        await app.request(`/api/chats/${chat.id}/messages/${assistant.id}/retry`, {
          method: 'POST',
          headers: authHeaders(token),
        })
      ).text(),
    )
    // Фото есть — повтор идёт тем же двухфазным путём и снова встаёт на паузу.
    expect(retry.some((event) => event.type === 'layout_preview')).toBe(true)

    const afterSecondPlan = await prisma.message.findUniqueOrThrow({ where: { id: assistant.id } })
    expect(afterSecondPlan.status).toBe('awaiting_layout')
    // Планов оплачено два — значит и в отчёте их два, а не последний.
    expect(Number(afterSecondPlan.costRub)).toBeCloseTo(0.42, 5)

    const done = parseSse(await (await app.request(confirmUrl, confirmBody)).text())
    expect(done.at(-1)?.type).toBe('done')

    const finished = await prisma.message.findUniqueOrThrow({ where: { id: assistant.id } })
    expect(finished.status).toBe('completed')
    expect(Number(finished.costRub)).toBeCloseTo(0.47, 5) // 0.21 + 0.21 + 0.05
    expect(finished.promptTokens).toBe(70) // 30 + 30 + 10
    expect(finished.completionTokens).toBe(140) // 60 + 60 + 20
  })

  test('снятие паузы и повтор — захват прогона: выигрывает ровно один вызов', async () => {
    // Накопление расхода верно только пока на сообщение приходится один пишущий прогон.
    // Держат это не проверки в сервисе (они читают снимок и устаревают), а условие по
    // статусу внутри самой записи: двойной клик или вторая вкладка иначе запустят два
    // рендера — два артефакта и двойная стоимость.
    //
    // Проверяем контракт репозитория напрямую: настоящая гонка двух HTTP-запросов
    // недетерминирована и в тесте переплетается не всегда, а гарантия нужна железная.
    const app = buildApp()
    const token = await register(app)
    const { assistant } = await startPausedPresenterJob(app, token)
    const repository = createPrismaChatRepository(prisma)

    const layout = await repository.getPendingLayout(assistant.id)
    expect(await repository.resumeAssistantFromLayout(assistant.id, layout)).not.toBeNull()
    expect(await repository.resumeAssistantFromLayout(assistant.id, layout)).toBeNull()

    // Тот же захват на повторе: два «Повторить» не запустят два прогона.
    await repository.failAssistantMessage(assistant.id, { content: '', error: 'рендер упал' })
    expect(await repository.restartAssistantMessage(assistant.id, 'model-x')).not.toBeNull()
    expect(await repository.restartAssistantMessage(assistant.id, 'model-x')).toBeNull()
  })

  test('confirm-layout is owner-guarded and photo-less jobs skip the pause', async () => {
    const app = buildApp()
    const owner = await register(app)
    const { chat, assistant } = await startPausedPresenterJob(app, owner)

    const intruder = await register(app)
    const foreign = await app.request(`/api/chats/${chat.id}/messages/${assistant.id}/confirm-layout`, {
      method: 'POST',
      headers: authHeaders(intruder),
      body: JSON.stringify({ confirm: true }),
    })
    expect(foreign.status).toBe(404)

    // job без фото — одношаговый, паузы нет (регрессия CC-03 держится)
    const { chat: plain } = await (await createChat(app, owner, 'presenter')).json()
    const response = await app.request(`/api/chats/${plain.id}/messages`, {
      method: 'POST',
      headers: authHeaders(owner),
      body: JSON.stringify({ content: 'текст без скринов' }),
    })
    const events = parseSse(await response.text())
    expect(events.some((event) => event.type === 'layout_preview')).toBe(false)
    expect(events.at(-1)?.type).toBe('done')
  })
})
