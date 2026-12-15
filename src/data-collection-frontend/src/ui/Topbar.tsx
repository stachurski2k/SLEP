import { useAuth } from '../auth'
import { languageLearningLoginUrl } from '../routes'
import { secondaryButtonClass, summaryPillClass } from './classes'

export default function Topbar() {
  const { user, isAdmin, logout } = useAuth()

  return (
    <header className="flex min-h-[76px] items-center justify-between gap-4 border-b border-slate-400/15 bg-[#070b12]/70 px-7 backdrop-blur-[18px] max-[640px]:px-5">
      <div className="flex items-center gap-3.5">
        <span
          className="h-3.5 w-3.5 rounded bg-linear-135 from-[#3dd9b3] to-[#4b7bff] shadow-[0_0_24px_rgba(75,123,255,0.45)]"
          aria-hidden="true"
        />
        <div>
          <p className="m-0 text-[0.72rem] tracking-[0.14em] text-[#738099] uppercase">
            SLEP
          </p>
          <h1 className="m-0 text-2xl font-semibold tracking-normal text-[#f5f7fb]">
            Data collector
          </h1>
        </div>
      </div>
      <div className="flex min-w-0 items-center gap-3">
        <span className={`${summaryPillClass} min-w-0 gap-2`} title={user.email}>
          <span className="overflow-hidden text-ellipsis">{user.email}</span>
          {isAdmin ? <span className="text-emerald-300">admin</span> : null}
        </span>
        <a
          className={`${secondaryButtonClass} inline-flex items-center whitespace-nowrap no-underline`}
          href={languageLearningLoginUrl}
        >
          Language learning ↗
        </a>
        <button className={secondaryButtonClass} type="button" onClick={() => void logout()}>
          Log out
        </button>
      </div>
    </header>
  )
}
