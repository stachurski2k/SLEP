import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { toast } from 'sonner'
import {
  AUTH_EXPIRED_EVENT,
  AuthContext,
  fetchCurrentUser,
  hasSession,
  logoutRequest,
} from './auth'
import type { AuthContextValue, AuthUser } from './auth'
import LoginPage from './pages/LoginPage'

// Shows the app only to a logged-in user and the login page to everyone else (at any URL, so
// the page asked for opens right after logging in).
export default function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [isLoading, setIsLoading] = useState(hasSession)

  useEffect(() => {
    if (!hasSession()) {
      return
    }
    let isCancelled = false
    fetchCurrentUser()
      .then((currentUser) => {
        if (!isCancelled) setUser(currentUser)
      })
      .catch(() => {
        if (!isCancelled) toast.error('Unable to load your account')
      })
      .finally(() => {
        if (!isCancelled) setIsLoading(false)
      })
    return () => {
      isCancelled = true
    }
  }, [])

  useEffect(() => {
    const handleExpired = () => {
      setUser(null)
      toast.error('Your session has expired, log in again')
    }
    window.addEventListener(AUTH_EXPIRED_EVENT, handleExpired)
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, handleExpired)
  }, [])

  const logout = useCallback(async () => {
    await logoutRequest()
    setUser(null)
  }, [])

  const value = useMemo<AuthContextValue | null>(
    () => (user ? { user, isAdmin: user.role === 'admin', logout } : null),
    [user, logout],
  )

  if (isLoading) {
    return null
  }
  if (!value) {
    return <LoginPage onLoggedIn={setUser} />
  }
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
