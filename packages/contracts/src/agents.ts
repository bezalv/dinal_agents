import { z } from 'zod'

export const agentKindSchema = z.enum(['chat', 'job'])
export const agentAvailabilitySchema = z.enum(['available', 'coming_soon'])

export const agentSchema = z.object({
  slug: z.string(),
  name: z.string(),
  description: z.string(),
  kind: agentKindSchema,
  availability: agentAvailabilitySchema,
})

export const agentsListResponseSchema = z.object({
  agents: z.array(agentSchema),
})

export type AgentKind = z.infer<typeof agentKindSchema>
export type AgentAvailability = z.infer<typeof agentAvailabilitySchema>
export type AgentDto = z.infer<typeof agentSchema>
export type AgentsListResponse = z.infer<typeof agentsListResponseSchema>
