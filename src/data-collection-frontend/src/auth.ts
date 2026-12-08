import { createContext, useContext } from 'react'

export type UserRole = 'user' | 'admin'

export type AuthUser = {
  id: number
  email: string
  role: UserRole
  created_at: string
}

// Who added or owns a record; null when unknown (e.g. the account was deleted).
export type UserRef = {
  id: number
  email: string
}

type Tokens = {
  access_token: string
  refresh_token: string
}

type AuthResponse = Tokens & {
  user: AuthUser
}

const STORAGE_KEY = 'slep-dc-session'
// Sent when the session ended on its own (refresh token expired or revoked).
export const AUTH_EXPIRED_EVENT = 'slep-dc:auth-expired'

function readTokens(): Tokens | null {
  try {
    const value = localStorage.getItem(STORAGE_KEY)
    return value ? (JSON.parse(value) as Tokens) : null
  } catch {
    return null
  }
}

function storeTokens(tokens: Tokens | null) {
  try {
    if (tokens) {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ access_token: tokens.access_token, refresh_token: tokens.refresh_token }),
      )
    } else {
      localStorage.removeItem(STORAGE_KEY)
    }
  } catch {
    // Without storage the session lasts until the page is reloaded.
  }
}

let memoryTokens: Tokens | null = readTokens()

function setTokens(tokens: Tokens | null) {
  memoryTokens = tokens
  storeTokens(tokens)
}

export function hasSession() {
  return memoryTokens !== null
}

// One refresh at a time: requests that got 401 together wait for the same new tokens.
let refreshing: Promise<boolean> | null = null

async function refreshTokens(): Promise<boolean> {
  const refreshToken = memoryTokens?.refresh_token
  if (!refreshToken) {
    return false
  }
  try {
    const response = await fetch('/api/v1/auth/refresh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken }),
    })
    if (response.ok) {
      setTokens((await response.json()) as Tokens)
      return true
    }
    if (response.status === 401) {
      setTokens(null)
      window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT))
    }
    return false
  } catch {
    return false
  }
}

function withAccessToken(options: RequestInit | undefined): RequestInit {
  const headers = new Headers(options?.headers)
  if (memoryTokens) {
    headers.set('Authorization', `Bearer ${memoryTokens.access_token}`)
  }
  return { ...options, headers }
}

// fetch for the API: sends the access token and, when it has expired, refreshes it once and
// repeats the request.
export async function authFetch(url: string, options?: RequestInit): Promise<Response> {
  const response = await fetch(url, withAccessToken(options))
  if (response.status !== 401 || !memoryTokens) {
    return response
  }
  if (!refreshing) {
    refreshing = refreshTokens().finally(() => {
      refreshing = null
    })
  }
  return (await refreshing) ? fetch(url, withAccessToken(options)) : response
}

async function postAuth(path: string, body: object): Promise<AuthResponse> {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = typeof data?.detail === 'string' ? data.detail : null
    throw new Error(detail ?? 'Authentication failed')
  }
  const auth = data as AuthResponse
  setTokens(auth)
  return auth
}

export async function loginRequest(email: string, password: string) {
  return (await postAuth('/api/v1/auth/login', { email, password })).user
}

export async function registerRequest(email: string, password: string) {
  return (await postAuth('/api/v1/auth/register', { email, password })).user
}

export async function logoutRequest() {
  const refreshToken = memoryTokens?.refresh_token
  setTokens(null)
  if (refreshToken) {
    // Revokes the refresh token; the session ends here even if this fails.
    await fetch('/api/v1/auth/logout', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken }),
    }).catch(() => undefined)
  }
}

// The logged-in user, read again on every start (the role may have changed meanwhile).
export async function fetchCurrentUser(): Promise<AuthUser | null> {
  const response = await authFetch('/api/v1/auth/me')
  if (response.status === 401) {
    setTokens(null)
    return null
  }
  if (!response.ok) {
    throw new Error(`Unable to load the account (${response.status})`)
  }
  return (await response.json()) as AuthUser
}

export type AuthContextValue = {
  user: AuthUser
  isAdmin: boolean
  logout: () => Promise<void>
}

export const AuthContext = createContext<AuthContextValue | null>(null)

// Only inside the logged-in part of the app (AuthProvider renders the login page otherwise).
export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext)
  if (!value) {
    throw new Error('useAuth must be used inside AuthProvider')
  }
  return value
}
