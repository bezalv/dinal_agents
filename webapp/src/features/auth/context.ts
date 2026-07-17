import type { LoginRequest, RegisterRequest, UserDto } from '@dinal-agents/contracts'
import { createContext } from 'react'

export type AuthContextValue = {
  user: UserDto | null
  isBootstrapping: boolean
  isAuthenticated: boolean
  register: (input: RegisterRequest) => Promise<void>
  login: (input: LoginRequest) => Promise<void>
  logout: () => Promise<void>
  /** Current access token for feature APIs that stream (e.g. chat) and need a Bearer header. */
  getAccessToken: () => string | null
  /** Refresh the session once and return the new token (null if the session expired). */
  refreshAccessToken: () => Promise<string | null>
}

export const AuthContext = createContext<AuthContextValue | null>(null)
