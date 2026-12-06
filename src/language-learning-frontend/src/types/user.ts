import type { UserRole } from './auth'

export type Theme = 'light' | 'dark'

export type AccountSettings = {
  displayName: string
  country: string | null
  notificationsEnabled: boolean
  theme: Theme
  dailyGoal: number
}

export type UserAccount = AccountSettings & {
  id: string
  email: string
  username: string
  role: UserRole
  createdAt: string
}
