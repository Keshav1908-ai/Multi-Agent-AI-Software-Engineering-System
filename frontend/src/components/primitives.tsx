import type { ReactNode } from 'react'
import { agentMeta, STATUS_LABEL } from '../lib/format'
import type { ApiError } from '../services/api'
import type { WorkflowStatus } from '../types/api'

const STATUS_COLOR: Record<WorkflowStatus, string> = {
  pending: 'var(--color-ink-faint)',
  running: 'var(--color-planner)',
  completed: 'var(--color-pass)',
  failed: 'var(--color-fail)',
  error: 'var(--color-fail)',
  cancelled: 'var(--color-ink-faint)',
}

export function StatusBadge({ status, size = 'sm' }: { status: WorkflowStatus; size?: 'sm' | 'lg' }) {
  const color = STATUS_COLOR[status]
  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full border font-semibold whitespace-nowrap ${
        size === 'lg' ? 'px-3 py-1 text-sm' : 'px-2.5 py-0.5 text-xs'
      }`}
      style={{ color, borderColor: `color-mix(in srgb, ${color} 35%, transparent)` }}
    >
      <span
        className={`size-2 rounded-full ${status === 'running' ? 'nib-live' : ''}`}
        style={{ background: color, color }}
        aria-hidden
      />
      {STATUS_LABEL[status]}
    </span>
  )
}

export function AgentNib({ agent, live = false, size = 10 }: { agent: string; live?: boolean; size?: number }) {
  const meta = agentMeta(agent)
  const color = meta?.color ?? 'var(--color-ink-faint)'
  return (
    <span
      aria-hidden
      className={`inline-block shrink-0 rounded-full ${live ? 'nib-live' : ''}`}
      style={{ width: size, height: size, background: color, color }}
    />
  )
}

export function AgentLabel({ agent, live = false }: { agent: string; live?: boolean }) {
  const meta = agentMeta(agent)
  return (
    <span className="inline-flex items-center gap-2 font-semibold" style={{ color: meta?.color }}>
      <AgentNib agent={agent} live={live} />
      {meta?.label ?? agent}
    </span>
  )
}

export function ErrorNotice({ error, action }: { error: ApiError | string; action?: ReactNode }) {
  const message = typeof error === 'string' ? error : error.describe()
  return (
    <div
      role="alert"
      className="flex items-start justify-between gap-4 rounded-lg border px-4 py-3 text-sm"
      style={{ borderColor: 'var(--color-fail)', background: 'var(--color-fail-wash)', color: 'var(--color-fail)' }}
    >
      <p>{message}</p>
      {action}
    </div>
  )
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-rule-strong px-6 py-10 text-center">
      <p className="font-semibold">{title}</p>
      {children && <div className="mt-2 text-sm text-ink-soft">{children}</div>}
    </div>
  )
}

export function Loading({ label = 'Loading' }: { label?: string }) {
  return (
    <p className="py-10 text-center text-sm text-ink-faint" aria-live="polite">
      {label}…
    </p>
  )
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-sm text-ink-soft">{label}</dt>
      <dd className="mt-0.5 text-2xl font-semibold tracking-tight tabular-nums">{value}</dd>
      {hint && <dd className="text-xs text-ink-faint">{hint}</dd>}
    </div>
  )
}

export function SectionTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-3 flex items-baseline justify-between gap-4">
      <h2 className="text-lg font-semibold tracking-tight">{children}</h2>
      {aside && <div className="text-sm text-ink-soft">{aside}</div>}
    </div>
  )
}
