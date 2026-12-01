import { type ReactNode, useCallback, useEffect, useState } from 'react'
import { logout as apiLogout } from '../api/auth'
import { fetchMyAccount } from '../api/users'
import { toast } from 'sonner'
import type { AuthResponse } from '../types/auth'
import type { UserAccount } from '../types/user'
import { clearStoredSession, getStoredSession, setStoredSession } from './storage'
import { AuthContext } from './useAuth'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AuthResponse | null>(() => getStoredSession())
  const [accountResult, setAccountResult] = useState<{
    userId: string
    data: UserAccount | null
  } | null>(null)
  const userId = session?.userId
  const account = userId && accountResult?.userId === userId ? accountResult.data : null
  const isAccountLoading = !!userId && accountResult?.userId !== userId

  const updateAccount = useCallback((data: UserAccount) => {
    if (userId && getStoredSession()?.userId === userId) {
      setAccountResult({ userId, data })
    }
  }, [userId])

  const reloadAccount = useCallback(async () => {
    if (!userId) return
    try {
      const data = await fetchMyAccount()
      if (getStoredSession()?.userId !== userId) return
      setAccountResult({ userId, data })
    } catch (error) {
      if (getStoredSession()?.userId !== userId) return
      setAccountResult({ userId, data: null })
      toast.error(error instanceof Error ? error.message : 'Could not load account settings.')
    }
  }, [userId])

  useEffect(() => {
    if (!userId) return
    const request = new AbortController()
    void fetchMyAccount(request.signal).then((data) => {
      if (!request.signal.aborted && getStoredSession()?.userId === userId) {
        setAccountResult({ userId, data })
      }
    }).catch((error: unknown) => {
      if (!request.signal.aborted && getStoredSession()?.userId === userId) {
        setAccountResult({ userId, data: null })
        toast.error(error instanceof Error ? error.message : 'Could not load account settings.')
      }
    })
    return () => request.abort()
  }, [userId])

  useEffect(() => {
    document.documentElement.dataset.theme = account?.theme ?? 'dark'
  }, [account?.theme])

  const establishSession = useCallback((nextSession: AuthResponse) => {
    setAccountResult(null)
    setStoredSession(nextSession)
    setSession(nextSession)
  }, [])

  const logOut = useCallback(async () => {
    const refreshToken = session?.tokens.refreshToken ?? getStoredSession()?.tokens.refreshToken
    clearStoredSession()
    setSession(null)
    setAccountResult(null)
    if (refreshToken) {
      await apiLogout(refreshToken).catch(() => undefined)
    }
  }, [session])

  useEffect(() => {
    const handleAuthExpired = () => {
      clearStoredSession()
      setSession(null)
      setAccountResult(null)
    }

    window.addEventListener('slep:auth-expired', handleAuthExpired)
    return () => window.removeEventListener('slep:auth-expired', handleAuthExpired)
  }, [])

  return (
    <AuthContext.Provider
      value={{
        session,
        account,
        isAccountLoading,
        updateAccount,
        reloadAccount,
        isAuthenticated: session !== null,
        establishSession,
        logOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}
