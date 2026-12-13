import { NavLink } from 'react-router'
import { useAuth } from '../../auth/useAuth'
import { routes } from '../../router/routes'

export default function Sidebar() {
  const { session } = useAuth()
  const isAdmin = session?.role === 'admin'

  return (
    <aside
      className="border-r border-slate-400/15 bg-surface/85 px-[18px] py-6 max-[800px]:border-r-0 max-[800px]:border-b max-[800px]:px-5 max-[800px]:py-3"
      aria-label="Primary navigation"
    >
      <nav className="flex flex-col gap-2">
        <NavLink
          to={routes.lessons}
          className={({ isActive }) =>
            [
              'flex items-center gap-3 rounded-[14px] border px-4 py-3.5 text-sm font-medium no-underline transition-colors',
              isActive
                ? 'border-emerald-300/30 bg-[linear-gradient(180deg,rgba(61,217,179,0.18),rgba(75,123,255,0.12))] text-foreground'
                : 'border-transparent text-subtle hover:border-slate-400/20 hover:bg-slate-400/5 hover:text-foreground',
            ].join(' ')
          }
        >
          <span className="grid size-6 place-items-center rounded-lg bg-foreground/8 text-xs" aria-hidden="true">
            ▣
          </span>
          Lessons
        </NavLink>

        <NavLink
          to={routes.playground}
          className={({ isActive }) =>
            [
              'flex items-center gap-3 rounded-[14px] border px-4 py-3.5 text-sm font-medium no-underline transition-colors',
              isActive
                ? 'border-emerald-300/30 bg-[linear-gradient(180deg,rgba(61,217,179,0.18),rgba(75,123,255,0.12))] text-foreground'
                : 'border-transparent text-subtle hover:border-slate-400/20 hover:bg-slate-400/5 hover:text-foreground',
            ].join(' ')
          }
        >
          <span className="grid size-6 place-items-center rounded-lg bg-foreground/8 text-xs text-info" aria-hidden="true">◉</span>
          Playground
        </NavLink>

        <NavLink
          to={routes.statistics}
          className={({ isActive }) =>
            [
              'flex items-center gap-3 rounded-[14px] border px-4 py-3.5 text-sm font-medium no-underline transition-colors',
              isActive
                ? 'border-emerald-300/30 bg-[linear-gradient(180deg,rgba(61,217,179,0.18),rgba(75,123,255,0.12))] text-foreground'
                : 'border-transparent text-subtle hover:border-slate-400/20 hover:bg-slate-400/5 hover:text-foreground',
            ].join(' ')
          }
        >
          <span className="grid size-6 place-items-center rounded-lg bg-foreground/8 text-xs text-info" aria-hidden="true">
            ▤
          </span>
          Statistics
        </NavLink>

        <NavLink
          to={routes.settings}
          className={({ isActive }) =>
            [
              'flex items-center gap-3 rounded-[14px] border px-4 py-3.5 text-sm font-medium no-underline transition-colors',
              isActive
                ? 'border-emerald-300/30 bg-[linear-gradient(180deg,rgba(61,217,179,0.18),rgba(75,123,255,0.12))] text-foreground'
                : 'border-transparent text-subtle hover:border-slate-400/20 hover:bg-slate-400/5 hover:text-foreground',
            ].join(' ')
          }
        >
          <span className="grid size-6 place-items-center rounded-lg bg-foreground/8" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
              <path d="M4 7h16M4 17h16" />
              <circle cx="9" cy="7" r="3" fill="currentColor" />
              <circle cx="15" cy="17" r="3" fill="currentColor" />
            </svg>
          </span>
          Settings
        </NavLink>

        {isAdmin && (
          <NavLink
            to={routes.admin}
            className={({ isActive }) =>
              [
                'flex items-center gap-3 rounded-[14px] border px-4 py-3.5 text-sm font-medium no-underline transition-colors',
                isActive
                  ? 'border-emerald-300/30 bg-[linear-gradient(180deg,rgba(61,217,179,0.18),rgba(75,123,255,0.12))] text-foreground'
                  : 'border-transparent text-subtle hover:border-slate-400/20 hover:bg-slate-400/5 hover:text-foreground',
              ].join(' ')
            }
          >
            <span className="grid size-6 place-items-center rounded-lg bg-foreground/8 text-xs text-positive" aria-hidden="true">
              ⚙
            </span>
            Admin Panel
          </NavLink>
        )}
      </nav>
    </aside>
  )
}
