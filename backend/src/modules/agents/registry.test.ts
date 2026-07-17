import { describe, expect, test } from 'bun:test'

import { toAgentDto } from './domain/agent'
import { getAgent, listAgents } from './registry'

describe('agents registry', () => {
  test('lists both first-version agents', () => {
    expect([...listAgents().map((agent) => agent.slug)].sort()).toEqual(['pr-writer', 'presenter'])
  })

  test('exposes pr-writer as an available chat agent with a context window', () => {
    const agent = getAgent('pr-writer')
    expect(agent?.kind).toBe('chat')
    expect(agent?.availability).toBe('available')
    expect(agent?.model).toBe('anthropic/claude-sonnet-4.5')
    expect(agent?.systemPrompt.length).toBeGreaterThan(0)
    expect(agent?.contextWindowMessages).toBeGreaterThan(0)
  })

  test('registers presenter as an available job agent', () => {
    const agent = getAgent('presenter')
    expect(agent?.kind).toBe('job')
    expect(agent?.availability).toBe('available')
  })

  test('returns undefined for an unknown slug', () => {
    expect(getAgent('does-not-exist')).toBeUndefined()
  })

  test('public DTO omits the system prompt and model', () => {
    const dto = toAgentDto(getAgent('pr-writer')!)
    expect(Object.keys(dto).sort()).toEqual(['availability', 'description', 'kind', 'name', 'slug'])
  })
})
