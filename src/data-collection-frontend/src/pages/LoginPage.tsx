import { useState } from 'react'
import type { FormEvent } from 'react'
import { toast } from 'sonner'
import { loginRequest, registerRequest } from '../auth'
import type { AuthUser } from '../auth'
import Topbar from '../ui/Topbar'
import {
  fieldControlClass,
  fieldLabelClass,
  panelClass,
  primaryButtonClass,
} from '../ui/classes'

type AuthMode = 'login' | 'register'

const MIN_PASSWORD_LENGTH = 5
// Created by the users migration; shown for development, like in the learning app.
const DEFAULT_ADMIN_EMAIL = 'admin@admin.pl'
const DEFAULT_ADMIN_PASSWORD = 'admin'

const tabClass = (isActive: boolean) =>
  [
    'cursor-pointer rounded-[10px] py-2 text-sm font-medium transition',
    isActive
      ? 'bg-slate-400/15 text-[#f5f7fb] shadow-sm'
      : 'text-[#738099] hover:text-[#f5f7fb]',
  ].join(' ')

type LoginPageProps = {
  onLoggedIn: (user: AuthUser) => void
}

export default function LoginPage({ onLoggedIn }: LoginPageProps) {
  const [mode, setMode] = useState<AuthMode>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [passwordConfirmation, setPasswordConfirmation] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  const fillAdminCredentials = () => {
    setMode('login')
    setEmail(DEFAULT_ADMIN_EMAIL)
    setPassword(DEFAULT_ADMIN_PASSWORD)
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const trimmedEmail = email.trim()

    if (mode === 'register') {
      if (password.length < MIN_PASSWORD_LENGTH) {
        toast.error(`The password needs at least ${MIN_PASSWORD_LENGTH} characters`)
        return
      }
      if (password !== passwordConfirmation) {
        toast.error('The passwords do not match')
        return
      }
    }

    setIsSubmitting(true)
    try {
      const user =
        mode === 'login'
          ? await loginRequest(trimmedEmail, password)
          : await registerRequest(trimmedEmail, password)
      onLoggedIn(user)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Authentication failed')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="grid min-h-screen grid-rows-[auto_1fr] bg-[radial-gradient(circle_at_top_left,rgba(52,211,153,0.12),transparent_28%),radial-gradient(circle_at_top_right,rgba(59,130,246,0.14),transparent_30%),linear-gradient(180deg,rgba(12,18,28,0.96),rgba(8,12,18,1))]">
      <Topbar />
      <div className="grid place-items-center p-5">
        <form
          className={`${panelClass} w-full max-w-[440px] p-8`}
          onSubmit={(event) => void handleSubmit(event)}
        >
          <div className="mb-7 flex items-center gap-3.5">
            <span
              className="h-3.5 w-3.5 rounded bg-linear-135 from-[#3dd9b3] to-[#4b7bff] shadow-[0_0_24px_rgba(75,123,255,0.45)]"
              aria-hidden="true"
            />
            <div>
              <p className="m-0 text-[0.72rem] tracking-[0.14em] text-[#738099] uppercase">SLEP</p>
              <h1 className="m-0 text-2xl font-semibold text-[#f5f7fb]">Data collector</h1>
            </div>
          </div>

          <div className="mb-6 grid grid-cols-2 gap-1.5 rounded-[14px] border border-slate-400/15 bg-[#070b12]/60 p-1">
            <button type="button" className={tabClass(mode === 'login')} onClick={() => setMode('login')}>
              Log in
            </button>
            <button
              type="button"
              className={tabClass(mode === 'register')}
              onClick={() => setMode('register')}
            >
              Create account
            </button>
          </div>

          <div className="grid gap-4">
            <label className="grid gap-2">
              <span className={fieldLabelClass}>Email</span>
              <input
                className={fieldControlClass}
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                autoComplete="email"
                required
                autoFocus
              />
            </label>
            <label className="grid gap-2">
              <span className={fieldLabelClass}>Password</span>
              <input
                className={fieldControlClass}
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                minLength={mode === 'register' ? MIN_PASSWORD_LENGTH : undefined}
                required
              />
            </label>
            {mode === 'register' ? (
              <label className="grid gap-2">
                <span className={fieldLabelClass}>Confirm password</span>
                <input
                  className={fieldControlClass}
                  type="password"
                  value={passwordConfirmation}
                  onChange={(event) => setPasswordConfirmation(event.target.value)}
                  autoComplete="new-password"
                  minLength={MIN_PASSWORD_LENGTH}
                  required
                />
              </label>
            ) : null}
          </div>

          <button
            className={`${primaryButtonClass} mt-7 w-full`}
            type="submit"
            disabled={isSubmitting}
          >
            {mode === 'login'
              ? isSubmitting
                ? 'Logging in…'
                : 'Log in'
              : isSubmitting
                ? 'Creating account…'
                : 'Create account'}
          </button>

          <div className="mt-5 flex items-center justify-between gap-3 rounded-[14px] border border-slate-400/10 bg-[#070b12]/60 px-3.5 py-2.5 text-xs text-[#738099]">
            <span>
              Default admin: <strong className="text-[#a8b0c3]">{DEFAULT_ADMIN_EMAIL}</strong> /{' '}
              <strong className="text-[#a8b0c3]">{DEFAULT_ADMIN_PASSWORD}</strong>
            </span>
            <button
              type="button"
              onClick={fillAdminCredentials}
              className="cursor-pointer font-medium text-emerald-300 hover:underline"
            >
              Fill
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
