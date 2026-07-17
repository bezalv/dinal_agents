import { describe, expect, test } from 'bun:test'

import { agentSchema, agentsListResponseSchema, type AgentDto } from './index'

const validAgent: AgentDto = {
  slug: 'pr-writer',
  name: 'Пиарщик',
  description: 'Пишет посты и статьи в стиле компании.',
  kind: 'chat',
  availability: 'available',
}

describe('agents contracts', () => {
  test('parses a valid agent', () => {
    expect(agentSchema.parse(validAgent)).toEqual(validAgent)
  })

  test('accepts the job kind and coming_soon availability', () => {
    const presenter: AgentDto = {
      slug: 'presenter',
      name: 'Презентатор',
      description: 'Готовит презентации.',
      kind: 'job',
      availability: 'coming_soon',
    }
    expect(agentSchema.parse(presenter)).toEqual(presenter)
  })

  test('rejects unknown kind or availability', () => {
    expect(() => agentSchema.parse({ ...validAgent, kind: 'assistant' })).toThrow()
    expect(() => agentSchema.parse({ ...validAgent, availability: 'deprecated' })).toThrow()
  })

  test('validates the agents list response', () => {
    expect(agentsListResponseSchema.parse({ agents: [validAgent] })).toEqual({
      agents: [validAgent],
    })
    expect(() => agentsListResponseSchema.parse({ agents: [{ slug: 'x' }] })).toThrow()
  })
})
