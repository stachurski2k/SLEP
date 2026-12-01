import { useState, type FormEvent } from 'react'
import { toast } from 'sonner'
import { saveMySettings } from '../../api/users'
import { useAuth } from '../../auth/useAuth'
import { inputClass, panelClass, primaryButtonClass } from '../../components/ui/classes'
import type { AccountSettings, UserAccount } from '../../types/user'

const dailyGoalOptions = [1, 10, 30, 50]

export default function SettingsPage() {
  const { account, isAccountLoading, reloadAccount } = useAuth()

  return (
    <section className="mx-auto w-full max-w-3xl py-2">
      <h2 className="m-0 text-3xl font-semibold tracking-tight text-foreground">Settings</h2>
      {isAccountLoading ? (
        <div className="flex min-h-64 items-center justify-center" role="status" aria-label="Loading settings">
          <span className="size-8 animate-spin rounded-full border-3 border-emerald-400 border-t-transparent" />
        </div>
      ) : account ? (
        <SettingsForm key={account.id} account={account} />
      ) : (
        <button type="button" className={`${primaryButtonClass} mt-6`} onClick={() => void reloadAccount()}>
          Reload settings
        </button>
      )}
    </section>
  )
}

function getSettings(account: UserAccount): AccountSettings {
  return {
    displayName: account.displayName,
    country: account.country,
    theme: account.theme,
    notificationsEnabled: account.notificationsEnabled,
    dailyGoal: account.dailyGoal,
  }
}

function SettingsForm({ account }: { account: UserAccount }) {
  const { updateAccount } = useAuth()
  const [form, setForm] = useState<AccountSettings>(() => getSettings(account))
  const [isSaving, setIsSaving] = useState(false)
  const isDirty = JSON.stringify(form) !== JSON.stringify(getSettings(account))

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (isSaving) return
    const displayName = form.displayName.trim()
    if (!displayName) {
      toast.error('Enter a display name.')
      return
    }
    if (!dailyGoalOptions.includes(form.dailyGoal)) {
      toast.error('Choose a daily goal.')
      return
    }
    setIsSaving(true)
    try {
      const saved = await saveMySettings({
        ...form,
        displayName,
        country: form.country?.trim().toUpperCase() || null,
      })
      updateAccount(saved)
      setForm(getSettings(saved))
      toast.success('Settings saved.')
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Could not save settings.')
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <form className="mt-6 grid gap-5" onSubmit={(event) => void handleSave(event)} aria-busy={isSaving}>
      <fieldset disabled={isSaving} className={`${panelClass} m-0 min-w-0 p-5 sm:p-6`}>
        <legend className="sr-only">Profile</legend>
        <h3 className="m-0 text-lg font-semibold text-foreground">Profile</h3>
        <p className="mt-1 mb-5 break-all text-sm text-muted">{account.email}</p>
        <div className="grid gap-5 sm:grid-cols-[minmax(0,1fr)_160px]">
          <label className="grid gap-2 text-sm font-medium text-foreground">
            Display name
            <input
              className={`${inputClass} w-full`}
              autoComplete="nickname"
              name="displayName"
              required
              maxLength={100}
              value={form.displayName}
              onChange={(event) => setForm({ ...form, displayName: event.target.value })}
            />
          </label>
          <label className="grid gap-2 text-sm font-medium text-foreground">
            Country code
            <input
              className={`${inputClass} w-full uppercase`}
              autoComplete="country"
              name="country"
              placeholder="PL"
              maxLength={2}
              pattern="[A-Za-z]{2}"
              title="Two-letter country code, e.g. PL, GB or US. Leave blank to clear."
              value={form.country ?? ''}
              onChange={(event) => setForm({ ...form, country: event.target.value.toUpperCase() || null })}
            />
          </label>
        </div>
      </fieldset>

      <fieldset disabled={isSaving} className={`${panelClass} m-0 grid min-w-0 gap-5 p-5 sm:p-6`}>
        <legend className="sr-only">Preferences</legend>
        <h3 className="m-0 text-lg font-semibold text-foreground">Preferences</h3>
        <div className="grid gap-5 sm:grid-cols-2">
          <label className="grid cursor-pointer gap-2 text-sm font-medium text-foreground">
            Dark mode
            <span className="flex min-h-12 items-center">
              <input
                className="peer sr-only"
                type="checkbox"
                role="switch"
                name="theme"
                checked={form.theme === 'dark'}
                onChange={(event) => setForm({ ...form, theme: event.target.checked ? 'dark' : 'light' })}
              />
              <span
                aria-hidden="true"
                className="relative h-6 w-11 rounded-full bg-slate-400/30 transition-colors after:absolute after:top-0.5 after:left-0.5 after:size-5 after:rounded-full after:bg-white after:shadow-sm after:transition-transform peer-checked:bg-emerald-500 peer-checked:after:translate-x-5 peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-emerald-300 peer-disabled:opacity-50 motion-reduce:after:transition-none"
              />
            </span>
          </label>
          <label className="grid gap-2 text-sm font-medium text-foreground">
            Daily goal (XP)
            <select
              className={`${inputClass} w-full`}
              name="dailyGoal"
              required
              value={dailyGoalOptions.includes(form.dailyGoal) ? form.dailyGoal : ''}
              onChange={(event) => setForm({ ...form, dailyGoal: Number(event.target.value) })}
            >
              {!dailyGoalOptions.includes(form.dailyGoal) && (
                <option value="" disabled>Choose a daily goal</option>
              )}
              {dailyGoalOptions.map((goal) => (
                <option key={goal} value={goal}>{goal} XP</option>
              ))}
            </select>
          </label>
        </div>
        <label className="flex cursor-pointer items-center gap-2 border-t border-slate-400/15 pt-5 text-sm font-medium text-foreground">
          Notifications
          <input
            className="size-5 cursor-pointer accent-emerald-500"
            type="checkbox"
            name="notificationsEnabled"
            checked={form.notificationsEnabled}
            onChange={(event) => setForm({ ...form, notificationsEnabled: event.target.checked })}
          />
        </label>
      </fieldset>

      <div className="flex flex-wrap justify-end gap-3">
        <button
          type="button"
          className="min-h-12 cursor-pointer rounded-[14px] border border-slate-400/20 px-5 text-sm font-medium text-muted transition hover:text-foreground disabled:cursor-not-allowed disabled:opacity-50"
          disabled={isSaving || !isDirty}
          onClick={() => setForm(getSettings(account))}
        >
          Cancel
        </button>
        <button type="submit" className={`${primaryButtonClass} text-sm`} disabled={isSaving || !isDirty}>
          {isSaving ? 'Saving…' : 'Save changes'}
        </button>
      </div>
    </form>
  )
}
