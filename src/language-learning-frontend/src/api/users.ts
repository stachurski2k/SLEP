import type { AccountSettings, UserAccount } from '../types/user'
import { authenticatedFetch, parseApiError } from './client'

export async function fetchMyAccount(signal?: AbortSignal): Promise<UserAccount> {
  const response = await authenticatedFetch('/api/v1/users/me', { signal })
  if (!response.ok) {
    throw new Error(await parseApiError(response, 'Could not load account settings.'))
  }
  return response.json() as Promise<UserAccount>
}

export async function saveMySettings(settings: AccountSettings): Promise<UserAccount> {
  const response = await authenticatedFetch('/api/v1/users/me', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(settings),
  })
  if (!response.ok) {
    throw new Error(await parseApiError(response, 'Could not save account settings.'))
  }
  return response.json() as Promise<UserAccount>
}
