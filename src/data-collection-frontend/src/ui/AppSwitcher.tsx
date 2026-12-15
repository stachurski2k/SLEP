import { useEffect, useRef, useState } from 'react'

// SLEP applications in the switcher behind the logo tile. The same list lives in
// src/language-learning-frontend/src/components/layout/AppSwitcher.tsx and docs/site/assets/apps.js: change all three.
// Each URL is built from the hostname this page was opened on, so it works on localhost and on the server.
const apps = [
  { id: 'data-collection', name: 'Data collector', letter: 'D', protocol: 'https', port: 3444 },
  { id: 'language-learning', name: 'Sign language learning', letter: 'S', protocol: 'https', port: 3443 },
  { id: 'docs', name: 'Documentation', letter: '?', protocol: 'http', port: 8088 },
] as const

const CURRENT_APP = 'data-collection'
const MENU_ID = 'app-switcher-menu'
const tileClass =
  'grid place-items-center rounded-xl bg-[linear-gradient(135deg,#39d5ab,#4778ff)] font-bold text-white'

function appUrl(app: (typeof apps)[number]) {
  return `${app.protocol}://${window.location.hostname}:${app.port}/`
}

export default function AppSwitcher() {
  const [isOpen, setIsOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const currentApp = apps.find((app) => app.id === CURRENT_APP)!

  useEffect(() => {
    if (!isOpen) {
      return
    }
    const closeOnOutsideClick = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) {
        setIsOpen(false)
      }
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setIsOpen(false)
        buttonRef.current?.focus()
      }
    }
    document.addEventListener('mousedown', closeOnOutsideClick)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('mousedown', closeOnOutsideClick)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [isOpen])

  return (
    <div ref={rootRef} className="relative shrink-0">
      <button
        ref={buttonRef}
        type="button"
        className="flex cursor-pointer items-center gap-1.5 rounded-[14px] text-[#738099] hover:brightness-110"
        aria-haspopup="true"
        aria-expanded={isOpen}
        aria-controls={MENU_ID}
        aria-label="Switch SLEP application"
        onClick={() => setIsOpen((open) => !open)}
      >
        <span
          className={`${tileClass} size-10 text-lg shadow-[0_0_24px_rgba(75,123,255,0.4)]`}
          aria-hidden="true"
        >
          {currentApp.letter}
        </span>
        <span className={`text-[28px] leading-none transition ${isOpen ? 'rotate-180' : ''}`} aria-hidden="true">
          ▾
        </span>
      </button>
      {isOpen && (
        <div
          id={MENU_ID}
          className="absolute top-[calc(100%+10px)] left-0 z-30 w-72 rounded-[18px] border border-slate-400/15 bg-[linear-gradient(180deg,rgba(17,24,35,0.96),rgba(10,15,23,0.96))] p-2 shadow-[0_24px_60px_rgba(0,0,0,0.28),inset_0_1px_0_rgba(255,255,255,0.03)]"
        >
          <p className="m-0 px-2.5 pt-1.5 pb-2 text-[0.72rem] tracking-[0.14em] text-[#738099] uppercase">
            SLEP apps
          </p>
          {apps.map((app) => {
            const url = appUrl(app)
            const isCurrent = app.id === CURRENT_APP
            return (
              <a
                key={app.id}
                href={isCurrent ? '/' : url}
                aria-current={isCurrent ? 'true' : undefined}
                className={[
                  'flex items-center gap-3 rounded-xl border p-2.5 no-underline transition-colors',
                  isCurrent
                    ? 'border-emerald-300/30 bg-[linear-gradient(180deg,rgba(61,217,179,0.18),rgba(75,123,255,0.12))]'
                    : 'border-transparent hover:border-slate-400/20 hover:bg-slate-400/5',
                ].join(' ')}
              >
                <span className={`${tileClass} size-7 rounded-[9px] text-[13px]`} aria-hidden="true">
                  {app.letter}
                </span>
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-[#f5f7fb]">{app.name}</span>
                  <span className="block text-xs text-[#738099]">{url.replace(/\/$/, '')}</span>
                </span>
              </a>
            )
          })}
        </div>
      )}
    </div>
  )
}
