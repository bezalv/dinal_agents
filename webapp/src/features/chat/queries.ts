import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { CreateChatRequest, RenameChatRequest } from '@dinal-agents/contracts'

import type { ChatApi } from './api'

export const chatQueryKeys = {
  all: ['chat'] as const,
  agents: () => [...chatQueryKeys.all, 'agents'] as const,
  chats: () => [...chatQueryKeys.all, 'chats'] as const,
  chat: (chatId: string) => [...chatQueryKeys.all, 'chat', chatId] as const,
}

export function useAgentsQuery(api: ChatApi, enabled: boolean) {
  return useQuery({
    queryKey: chatQueryKeys.agents(),
    enabled,
    queryFn: () => api.listAgents(),
    staleTime: 5 * 60_000,
  })
}

export function useChatsQuery(api: ChatApi, enabled: boolean) {
  return useQuery({
    queryKey: chatQueryKeys.chats(),
    enabled,
    queryFn: () => api.listChats(),
  })
}

export function useChatQuery(api: ChatApi, chatId: string | null) {
  return useQuery({
    queryKey: chatQueryKeys.chat(chatId ?? '__none__'),
    enabled: Boolean(chatId),
    queryFn: () => api.getChat(chatId as string),
  })
}

export function useCreateChatMutation(api: ChatApi) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: CreateChatRequest) => api.createChat(input),
    onSuccess: (response) => {
      queryClient.setQueryData(chatQueryKeys.chat(response.chat.id), response)
      void queryClient.invalidateQueries({ queryKey: chatQueryKeys.chats() })
    },
  })
}

export function useRenameChatMutation(api: ChatApi) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: { chatId: string } & RenameChatRequest) =>
      api.renameChat(input.chatId, { title: input.title }),
    onSuccess: (response) => {
      queryClient.setQueryData(chatQueryKeys.chat(response.chat.id), response)
      void queryClient.invalidateQueries({ queryKey: chatQueryKeys.chats() })
    },
  })
}

export function useDeleteChatMutation(api: ChatApi) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (chatId: string) => api.deleteChat(chatId),
    onSuccess: (_data, chatId) => {
      queryClient.removeQueries({ queryKey: chatQueryKeys.chat(chatId) })
      void queryClient.invalidateQueries({ queryKey: chatQueryKeys.chats() })
    },
  })
}
