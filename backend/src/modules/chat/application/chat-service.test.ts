import { describe, expect, test } from 'bun:test'

import type { ChatMessageDto, ChatStreamEvent } from '@dinal-agents/contracts'

import type { ModelMessage } from '../domain/message'
import { ChatService } from './chat-service'
import { JobRegistry } from './job-registry'
import type { ChatAgent, ChatRepository, LlmProvider, LlmUsage } from './ports'

// Local fake provider: the application layer must not import infrastructure
// (the real fake provider is exercised by the integration tests).
function fakeProvider(
  options: { reply?: (messages: ModelMessage[]) => string; usage?: LlmUsage; failAfter?: number } = {},
): LlmProvider {
  return {
    async *stream({ messages }) {
      const text = (options.reply ?? (() => 'ответ'))(messages)
      const tokens = text.split(/(\s+)/).filter((part) => part.length > 0)
      let emitted = 0
      for (const token of tokens) {
        if (options.failAfter !== undefined && emitted >= options.failAfter) throw new Error('fake failure')
        yield { type: 'token', text: token }
        emitted += 1
      }
      yield { type: 'done', usage: options.usage ?? { promptTokens: 1, completionTokens: tokens.length, costRub: 0.01 } }
    },
  }
}

const CHAT_AGENT: ChatAgent = {
  slug: 'pr-writer',
  kind: 'chat',
  model: 'test/model',
  systemPrompt: 'SYSTEM',
  availability: 'available',
  contextWindowMessages: 20,
}

const COMING_SOON_AGENT: ChatAgent = {
  slug: 'presenter',
  kind: 'chat',
  model: 'test/model',
  systemPrompt: '',
  availability: 'coming_soon',
  contextWindowMessages: 20,
}

function buildService(overrides: {
  repository: ChatRepository
  provider: ReturnType<typeof fakeProvider>
  getAgent: () => ChatAgent
}): ChatService {
  return new ChatService({
    repository: overrides.repository,
    provider: overrides.provider,
    getAgent: overrides.getAgent,
    jobRegistry: new JobRegistry(),
    deckClient: null,
    attachmentStorage: null,
    artifactMaxBytes: 25 * 1024 * 1024,
    maxPhotos: 20,
  })
}

async function prepareChat(service: ChatService, userId: string, chatId: string, content: string) {
  const prepared = await service.prepareMessage(userId, chatId, { content })
  if (prepared.kind !== 'chat') throw new Error('expected a chat-agent plan')
  return prepared
}

/** Тот же закон, что в Prisma-адаптере: `null` — «этап не тратил», иначе прибавляем. */
function addFakeUsage(
  message: Pick<ChatMessageDto, 'promptTokens' | 'completionTokens' | 'costRub'>,
  usage: { promptTokens: number | null; completionTokens: number | null; costRub: number | null } | undefined,
) {
  const add = (previous: number | null, next: number | null | undefined) =>
    previous == null ? (next ?? null) : previous + (next ?? 0)
  return {
    promptTokens: add(message.promptTokens, usage?.promptTokens),
    completionTokens: add(message.completionTokens, usage?.completionTokens),
    costRub: add(message.costRub, usage?.costRub),
  }
}

function createInMemoryRepository(): ChatRepository & { messages: ChatMessageDto[] } {
  const chats = new Map<string, { id: string; userId: string; agentSlug: string; title: string }>()
  const messages: ChatMessageDto[] = []
  const pendingLayouts = new Map<string, unknown>()
  let seq = 0
  const nextId = (prefix: string) => `${prefix}_${(seq += 1)}`
  const iso = () => new Date(seq * 1000).toISOString()

  function summary(chatId: string) {
    const chat = chats.get(chatId)!
    return { id: chat.id, agentSlug: chat.agentSlug, title: chat.title, createdAt: iso(), updatedAt: iso() }
  }
  function withMessages(chatId: string) {
    return { ...summary(chatId), messages: messages.filter((m) => m.chatId === chatId) }
  }
  function newMessage(input: Partial<ChatMessageDto> & { chatId: string; role: ChatMessageDto['role'] }) {
    const message: ChatMessageDto = {
      id: nextId('msg'),
      chatId: input.chatId,
      role: input.role,
      content: input.content ?? '',
      status: input.status ?? 'completed',
      model: input.model ?? null,
      promptTokens: input.promptTokens ?? null,
      completionTokens: input.completionTokens ?? null,
      costRub: input.costRub ?? null,
      error: input.error ?? null,
      attachments: [],
      createdAt: iso(),
    }
    messages.push(message)
    return message
  }

  return {
    messages,
    async createChat(input) {
      const id = nextId('chat')
      chats.set(id, { id, userId: input.userId, agentSlug: input.agentSlug, title: input.title })
      return withMessages(id)
    },
    async listChatsByUser(userId) {
      return [...chats.values()].filter((c) => c.userId === userId).map((c) => summary(c.id))
    },
    async getChatForUser(userId, chatId) {
      const chat = chats.get(chatId)
      if (!chat || chat.userId !== userId) return null
      return withMessages(chatId)
    },
    async renameChatForUser(userId, chatId, title) {
      const chat = chats.get(chatId)
      if (!chat || chat.userId !== userId) return null
      chat.title = title
      return withMessages(chatId)
    },
    async deleteChatForUser(userId, chatId) {
      const chat = chats.get(chatId)
      if (!chat || chat.userId !== userId) return false
      chats.delete(chatId)
      return true
    },
    async appendUserMessage(input) {
      if (input.title) chats.get(input.chatId)!.title = input.title
      return newMessage({ chatId: input.chatId, role: 'user', content: input.content, status: 'completed' })
    },
    async startAssistantMessage(input) {
      return newMessage({ chatId: input.chatId, role: 'assistant', status: 'streaming', model: input.model })
    },
    // Фейк повторяет правила Prisma-адаптера: захват по статусу и НАКОПЛЕНИЕ расхода.
    // Разойдись он с продом — юнит-тесты job-флоу считали бы деньги иначе, чем боевая
    // база, и расхождение всплыло бы только в проде.
    async restartAssistantMessage(messageId, model) {
      const message = messages.find((m) => m.id === messageId)!
      if (message.status !== 'failed') return null
      Object.assign(message, { status: 'streaming', content: '', error: null, model })
      return message
    },
    async completeAssistantMessage(messageId, update) {
      const message = messages.find((m) => m.id === messageId)!
      Object.assign(message, { status: 'completed', content: update.content, ...addFakeUsage(message, update) })
      return message
    },
    async addAssistantUsage(messageId, usage) {
      const message = messages.find((m) => m.id === messageId)!
      Object.assign(message, addFakeUsage(message, usage))
    },
    async failAssistantMessage(messageId, input) {
      const message = messages.find((m) => m.id === messageId)!
      Object.assign(message, { status: 'failed', content: input.content, error: input.error })
      return message
    },
    async addInputAttachments() {},
    async createArtifactAttachment(messageId) {
      return messages.find((m) => m.id === messageId)!
    },
    async getChatAttachmentKeys() {
      return []
    },
    async failInflightMessages() {
      return 0
    },
    // --- CC-06: пауза предпросмотра (unit-тесты чат-агента её не используют; job-флоу
    // с реальным Prisma покрывает интеграционный тест) ---
    async getInputAttachments() {
      return []
    },
    async setAttachmentAnalyses() {},
    async pauseAssistantForLayout(messageId, pendingLayout) {
      const message = messages.find((m) => m.id === messageId)!
      Object.assign(message, { status: 'awaiting_layout' })
      pendingLayouts.set(messageId, pendingLayout)
      return message
    },
    async getPendingLayout(messageId) {
      const message = messages.find((m) => m.id === messageId)
      if (!message || message.status !== 'awaiting_layout') return null
      return pendingLayouts.get(messageId) ?? null
    },
    async resumeAssistantFromLayout(messageId, pendingLayout) {
      const message = messages.find((m) => m.id === messageId)!
      if (message.status !== 'awaiting_layout') return null
      Object.assign(message, { status: 'streaming' })
      pendingLayouts.set(messageId, pendingLayout)
      return message
    },
  }
}

async function collect(stream: AsyncGenerator<ChatStreamEvent>): Promise<ChatStreamEvent[]> {
  const events: ChatStreamEvent[] = []
  for await (const event of stream) events.push(event)
  return events
}

describe('ChatService', () => {
  test('creates a chat only for an available agent', async () => {
    const repository = createInMemoryRepository()
    const service = buildService({ repository, provider: fakeProvider(), getAgent: () => CHAT_AGENT })
    const { chat } = await service.createChat('user_1', 'pr-writer')
    expect(chat.agentSlug).toBe('pr-writer')
    expect(chat.messages).toHaveLength(0)
  })

  test('rejects creating a chat with a coming_soon agent (422 path)', async () => {
    const repository = createInMemoryRepository()
    const service = buildService({ repository, provider: fakeProvider(), getAgent: () => COMING_SOON_AGENT })
    await expect(service.createChat('user_1', 'presenter')).rejects.toMatchObject({ kind: 'agent_not_available' })
  })

  test('streams tokens, sets the title, and persists usage on completion', async () => {
    const repository = createInMemoryRepository()
    const service = buildService({ repository, provider: fakeProvider({ reply: () => 'Готовый пост', usage: { promptTokens: 30, completionTokens: 5, costRub: 0.42 } }), getAgent: () => CHAT_AGENT })
    const { chat } = await service.createChat('user_1', 'pr-writer')

    const prepared = await prepareChat(service, 'user_1', chat.id, 'Напиши пост про запуск')
    const events = await collect(service.streamReply(prepared))

    expect(events.filter((e) => e.type === 'token').map((e) => (e as { text: string }).text).join('')).toBe('Готовый пост')
    const done = events.at(-1)
    expect(done?.type).toBe('done')

    const assistant = repository.messages.find((m) => m.role === 'assistant')!
    expect(assistant.status).toBe('completed')
    expect(assistant.content).toBe('Готовый пост')
    expect(assistant.costRub).toBe(0.42)
    expect(assistant.promptTokens).toBe(30)

    const renamed = (await service.getChat('user_1', chat.id)).chat
    expect(renamed.title).toBe('Напиши пост про запуск')
  })

  test('sends the system prompt first and caps history to the context window', async () => {
    const repository = createInMemoryRepository()
    let seen: ModelMessage[] = []
    const service = buildService({
      repository,
      provider: fakeProvider({ reply: (messages) => { seen = messages; return 'ok' } }),
      getAgent: () => ({ ...CHAT_AGENT, contextWindowMessages: 2 }),
    })
    const { chat } = await service.createChat('user_1', 'pr-writer')
    // Seed three prior completed messages directly.
    for (const content of ['a', 'b', 'c']) {
      await repository.appendUserMessage({ chatId: chat.id, content })
    }

    const prepared = await prepareChat(service, 'user_1', chat.id, 'latest')
    await collect(service.streamReply(prepared))

    expect(seen[0]).toEqual({ role: 'system', content: 'SYSTEM' })
    expect(seen).toHaveLength(3) // system + 2 windowed
    expect(seen.at(-1)?.content).toBe('latest')
  })

  test('on provider failure marks the message failed with the partial text and emits an error event', async () => {
    const repository = createInMemoryRepository()
    const service = buildService({ repository, provider: fakeProvider({ reply: () => 'один два три', failAfter: 1 }), getAgent: () => CHAT_AGENT })
    const { chat } = await service.createChat('user_1', 'pr-writer')

    const prepared = await prepareChat(service, 'user_1', chat.id, 'hi')
    const events = await collect(service.streamReply(prepared))

    expect(events.at(-1)?.type).toBe('error')
    const assistant = repository.messages.find((m) => m.role === 'assistant')!
    expect(assistant.status).toBe('failed')
    expect(assistant.content.length).toBeGreaterThan(0) // partial text preserved
    expect(assistant.error).toBeTruthy()
  })

  test('reports another user\'s chat as not found', async () => {
    const repository = createInMemoryRepository()
    const service = buildService({ repository, provider: fakeProvider(), getAgent: () => CHAT_AGENT })
    const { chat } = await service.createChat('owner', 'pr-writer')
    await expect(service.getChat('intruder', chat.id)).rejects.toMatchObject({ kind: 'chat_not_found' })
  })
})
