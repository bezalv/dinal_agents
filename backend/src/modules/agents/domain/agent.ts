import type { AgentAvailability, AgentDto, AgentKind } from '@dinal-agents/contracts'

/**
 * An agent is defined in code (not in the database). A chat stores only its
 * `slug`. `kind` distinguishes streaming chat agents from long-running job
 * agents; `availability` gates agents whose implementation is not ready yet.
 */
export type Agent = {
  slug: string
  name: string
  description: string
  kind: AgentKind
  availability: AgentAvailability
  model: string
  systemPrompt: string
  /** Max number of prior messages sent to the model (caps quadratic cost growth). */
  contextWindowMessages: number
}

/** Public projection: never leaks the system prompt or model to clients. */
export function toAgentDto(agent: Agent): AgentDto {
  return {
    slug: agent.slug,
    name: agent.name,
    description: agent.description,
    kind: agent.kind,
    availability: agent.availability,
  }
}
