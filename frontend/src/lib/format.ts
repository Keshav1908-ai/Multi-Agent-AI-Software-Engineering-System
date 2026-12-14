import type { AgentName, Outcome, WorkflowStatus } from '../types/api'

export interface AgentMeta {
  name: AgentName
  label: string
  role: string
  color: string
  wash: string
}

export const AGENTS: AgentMeta[] = [
  { name: 'planner', label: 'Planner', role: 'Breaks the requirement into a plan', color: 'var(--color-planner)', wash: 'var(--color-planner-wash)' },
  { name: 'developer', label: 'Developer', role: 'Writes and revises the code', color: 'var(--color-developer)', wash: 'var(--color-developer-wash)' },
  { name: 'tester', label: 'Tester', role: 'Writes tests and runs them in the sandbox', color: 'var(--color-tester)', wash: 'var(--color-tester-wash)' },
  { name: 'reviewer', label: 'Reviewer', role: 'Reviews quality, security and coverage', color: 'var(--color-reviewer)', wash: 'var(--color-reviewer-wash)' },
]

export function agentMeta(name: string | null | undefined): AgentMeta | undefined {
  return AGENTS.find((a) => a.name === name)
}

export const STATUS_LABEL: Record<WorkflowStatus, string> = {
  pending: 'Queued',
  running: 'Running',
  completed: 'Approved',
  failed: 'Not approved',
  error: 'Stopped by an error',
  cancelled: 'Cancelled',
}

export const OUTCOME_LABEL: Record<Outcome, string> = {
  success: 'Tests passed, review approved',
  test_failure: 'Tests failed',
  review_failure: 'Review rejected',
  test_and_review_failure: 'Tests failed and review rejected',
  execution_error: 'Tests could not run',
  agent_error: 'An agent failed',
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '–'
  if (ms < 1000) return `${ms} ms`
  const s = ms / 1000
  if (s < 60) return `${s.toFixed(s < 10 ? 1 : 0)} s`
  const m = Math.floor(s / 60)
  const rest = Math.round(s % 60)
  return `${m} min ${rest} s`
}

export function timeAgo(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return '–'
  const diff = Math.max(0, now - new Date(iso).getTime()) / 1000
  if (diff < 45) return 'just now'
  if (diff < 3600) return `${Math.round(diff / 60)} min ago`
  if (diff < 86400) return `${Math.round(diff / 3600)} h ago`
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export function formatTokens(n: number): string {
  if (n < 1000) return String(n)
  if (n < 1_000_000) return `${(n / 1000).toFixed(1)}k`
  return `${(n / 1_000_000).toFixed(2)}M`
}

export function plural(n: number, word: string, many = `${word}s`): string {
  return `${n} ${n === 1 ? word : many}`
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}
