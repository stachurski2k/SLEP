import { useAuth } from '../auth'
import AppSwitcher from './AppSwitcher'
import { secondaryButtonClass, summaryPillClass } from './classes'

export default function Topbar() {
  const { user, isAdmin, logout } = useAuth()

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
      <div className="flex min-w-0 items-center gap-3">
        <span className={`${summaryPillClass} min-w-0 gap-2`} title={user.email}>
          <span className="overflow-hidden text-ellipsis">{user.email}</span>
          {isAdmin ? <span className="text-emerald-300">admin</span> : null}
        </span>
        <button className={secondaryButtonClass} type="button" onClick={() => void logout()}>
          Log out
        </button>
      </div>
    </header>
  )
}
