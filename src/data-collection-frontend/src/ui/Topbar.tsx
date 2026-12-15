import { useContext } from 'react'
import { AuthContext } from '../auth'
import { languageLearningLoginUrl } from '../routes'
import AppSwitcher from './AppSwitcher'
import { secondaryButtonClass, summaryPillClass } from './classes'

// Also shown on the login page, where there is no user yet: then only the app switcher and title.
export default function Topbar() {
  const auth = useContext(AuthContext)

  return (
    <header className="relative z-20 flex min-h-[76px] items-center justify-between gap-4 border-b border-slate-400/15 bg-[#070b12]/70 px-7 backdrop-blur-[18px] max-[640px]:px-5">
      <div className="flex items-center gap-3.5">
        <AppSwitcher />
        <div>
          <p className="m-0 text-[0.72rem] tracking-[0.14em] text-[#738099] uppercase">
            SLEP
          </p>
          <h1 className="m-0 text-2xl font-semibold tracking-normal text-[#f5f7fb]">
            Data collector
          </h1>
        </div>
      </div>
      {auth ? (
        <div className="flex min-w-0 items-center gap-3">
          <span className={`${summaryPillClass} min-w-0 gap-2`} title={auth.user.email}>
            <span className="overflow-hidden text-ellipsis">{auth.user.email}</span>
            {auth.isAdmin ? <span className="text-emerald-300">admin</span> : null}
          </span>
          <a
            className={`${secondaryButtonClass} inline-flex items-center whitespace-nowrap no-underline`}
            href={languageLearningLoginUrl}
          >
            Language learning ↗
          </a>
          <button className={secondaryButtonClass} type="button" onClick={() => void auth.logout()}>
            Log out
          </button>
        </div>
      ) : null}
    </header>
  )
}
