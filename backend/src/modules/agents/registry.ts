import type { Agent } from './domain/agent'

const PR_WRITER_SYSTEM_PROMPT = `Ты — «Пиарщик» компании Dinal. Пишешь посты, статьи и тексты для соцсетей на русском языке: живо, по делу, без канцелярита и воды.

Держишь голос бренда — уверенный, дружелюбный, экспертный. Если не хватает вводных (аудитория, платформа, цель, тон, длина) — коротко уточни, прежде чем писать. Не выдумывай факты о компании, продукте или цифрах: если чего-то не знаешь — спроси или явно пометь как заглушку.

Отдавай готовый текст, а не рассуждения о том, как ты его напишешь.`

/**
 * Code-defined agent registry. Two agents ship in CC-02 so agent switching is
 * proven, not promised. The presenter is `coming_soon`: it appears in the list
 * but cannot start a chat until CC-03 flips its availability to `available`.
 */
export const AGENTS: readonly Agent[] = [
  {
    slug: 'pr-writer',
    name: 'Пиарщик',
    description: 'Пишет посты, статьи и тексты для соцсетей в стиле компании.',
    kind: 'chat',
    availability: 'available',
    model: 'anthropic/claude-sonnet-4.5',
    systemPrompt: PR_WRITER_SYSTEM_PROMPT,
    contextWindowMessages: 20,
  },
  {
    slug: 'presenter',
    name: 'Презентатор',
    description:
      'Собирает презентацию .pptx по брендовому шаблону из вашего текста или .docx + фото. Не переписывает и не сокращает текст — только раскладывает по слайдам.',
    kind: 'job',
    availability: 'available',
    // Job agent: the model + structurizer prompt live in the deck-service, not here.
    model: 'anthropic/claude-sonnet-4.5',
    systemPrompt:
      'Я собираю презентацию из вашего материала. Пришлите текст в чат или приложите .docx/.txt и фото — я разложу это по фирменным слайдам и верну .pptx. Я не переписываю ваш текст.',
    contextWindowMessages: 20,
  },
]

export function getAgent(slug: string): Agent | undefined {
  return AGENTS.find((agent) => agent.slug === slug)
}

export function listAgents(): readonly Agent[] {
  return AGENTS
}
