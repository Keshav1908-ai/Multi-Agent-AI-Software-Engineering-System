import { NavLink, Outlet } from 'react-router-dom'
import { useResource } from '../hooks/useResource'
import { api } from '../services/api'

const NAV = [
  { to: '/', label: 'Workflows', end: true },
  { to: '/new', label: 'New project', end: false },
]

export function AppShell() {
  const health = useResource(() => api.health(), [])
  const h = health.data
  const llmReady = h ? h.llm.anthropic_credentials_detected || !h.llm.providers.includes('anthropic') : undefined

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:m-2 focus:rounded focus:bg-sheet focus:p-2">
        Skip to content
      </a>
      <aside className="border-b border-rule bg-sheet lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:border-r lg:border-b-0">
        <div className="flex items-center justify-between gap-4 px-5 py-4 lg:block lg:py-6">
          <NavLink to="/" className="block">
            <span className="flex items-center gap-2.5 text-xl font-bold tracking-tight">
              <Mark />
              Relay
            </span>
            <span className="mt-1 hidden text-xs leading-snug text-ink-soft lg:block">
              Four AI agents that plan, write, test and review software together.
            </span>
          </NavLink>
          <nav aria-label="Main" className="flex gap-1 lg:mt-8 lg:flex-col">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `rounded-md px-3 py-2 text-sm font-semibold ${isActive ? 'bg-ink text-sheet' : 'text-ink-soft hover:bg-paper hover:text-ink'}`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </div>
        <div className="hidden px-5 pb-6 text-xs text-ink-soft lg:mt-auto lg:block">
          {health.error ? (
            <p style={{ color: 'var(--color-fail)' }}>Backend unreachable</p>
          ) : h ? (
            <ul className="space-y-1.5">
              <li className="flex items-center gap-2">
                <Dot ok />
                API {h.version}
              </li>
              <li className="flex items-center gap-2">
                <Dot ok={llmReady} />
                {llmReady ? 'LLM credentials found' : 'No LLM credentials'}
              </li>
              <li className="flex items-center gap-2">
                <Dot ok={h.sandbox.type !== ''} />
                Sandbox: {h.sandbox.type === 'process' ? 'isolated process' : h.sandbox.type}
              </li>
            </ul>
          ) : null}
        </div>
      </aside>
      <main id="main" className="min-w-0 px-5 py-8 sm:px-8 lg:px-12">
        <Outlet />
      </main>
    </div>
  )
}

function Dot({ ok }: { ok?: boolean }) {
  return (
    <span
      aria-hidden
      className="size-1.5 rounded-full"
      style={{ background: ok ? 'var(--color-pass)' : ok === false ? 'var(--color-fail)' : 'var(--color-ink-faint)' }}
    />
  )
}

function Mark() {
  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden>
      <circle cx="6" cy="6" r="3.2" fill="var(--color-planner)" />
      <circle cx="16" cy="6" r="3.2" fill="var(--color-developer)" />
      <circle cx="16" cy="16" r="3.2" fill="var(--color-tester)" />
      <circle cx="6" cy="16" r="3.2" fill="var(--color-reviewer)" />
    </svg>
  )
}
