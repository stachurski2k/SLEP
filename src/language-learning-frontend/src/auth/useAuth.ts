import { createContext, useContext } from 'react'
import type { AuthResponse } from '../types/auth'
import type { UserAccount } from '../types/user'

export type AuthContextValue = {
  session: AuthResponse | null
  account: UserAccount | null
  isAccountLoading: boolean
  updateAccount: (account: UserAccount) => void
  reloadAccount: () => Promise<void>
  isAuthenticated: boolean
  establishSession: (session: AuthResponse) => void
  logOut: () => Promise<void>
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider.')
  }
  return context
}
