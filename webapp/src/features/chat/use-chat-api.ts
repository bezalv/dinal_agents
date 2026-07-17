import { useMemo } from 'react'

import { useAuth } from '@/features/auth'
import { ChatApi } from './api'

/** Builds a ChatApi bound to the current auth session (Bearer token + refresh). */
export function useChatApi(): ChatApi {
  const { getAccessToken, refreshAccessToken } = useAuth()
  return useMemo(() => new ChatApi({ getAccessToken, refreshAccessToken }), [getAccessToken, refreshAccessToken])
}
