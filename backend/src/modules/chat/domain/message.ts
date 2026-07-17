import type { MessageRole } from '@dinal-agents/contracts'

const TITLE_MAX_LENGTH = 50

/** A chat title is the first user message, trimmed to ~50 chars. No extra LLM call. */
export function deriveTitle(content: string): string {
  const normalized = content.trim().replace(/\s+/g, ' ')
  if (normalized.length === 0) return 'Новый чат'
  if (normalized.length <= TITLE_MAX_LENGTH) return normalized
  return `${normalized.slice(0, TITLE_MAX_LENGTH).trimEnd()}…`
}

export type ModelMessage = {
  role: 'system' | 'user' | 'assistant'
  content: string
}

export type HistoryMessage = {
  role: MessageRole
  content: string
}

/**
 * Messages sent to the model: the system prompt first, then the last
 * `windowMessages` history entries. Capping history stops per-response cost from
 * growing quadratically as a chat gets longer.
 */
export function buildModelMessages(
  systemPrompt: string,
  history: readonly HistoryMessage[],
  windowMessages: number,
): ModelMessage[] {
  const recent = windowMessages > 0 ? history.slice(-windowMessages) : [...history]
  return [
    { role: 'system', content: systemPrompt },
    ...recent.map((message) => ({ role: message.role, content: message.content })),
  ]
}
