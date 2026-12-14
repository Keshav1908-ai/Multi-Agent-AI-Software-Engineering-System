import { useNow } from '../hooks/useNow'
import { AGENTS, agentMeta, formatDuration, formatTokens } from '../lib/format'
import type { WorkflowDetail, WorkflowEvent } from '../types/api'
import { AgentNib, SectionTitle } from './primitives'

export function AgentPanels({ detail }: { detail: WorkflowDetail }) {
  const live = detail.agents.some((a) => a.status === 'running')
  const now = useNow(live)
  return (
    <div className="grid gap-px overflow-hidden rounded-[10px] border border-rule bg-rule md:grid-cols-2">
      {AGENTS.map((meta) => {
        const view = detail.agents.find((a) => a.agent === meta.name)
        const runs = detail.agent_runs.filter((r) => r.agent === meta.name)
        const running = view?.status === 'running'
        const last = view?.last_run
        const tokens = runs.reduce((sum, r) => sum + r.input_tokens + r.output_tokens, 0)
        return (
          <article key={meta.name} className="bg-sheet p-5" aria-label={`${meta.label} agent`}>
            <header className="flex items-start justify-between gap-3">
              <div>
                <h3 className="flex items-center gap-2 text-base font-semibold" style={{ color: meta.color }}>
                  <AgentNib agent={meta.name} live={running} />
                  {meta.label}
                </h3>
                <p className="mt-0.5 text-sm text-ink-soft">{meta.role}</p>
              </div>
              <span className="text-sm text-ink-soft">{agentStateLabel(view?.status)}</span>
            </header>

            <p className="mt-4 min-h-[2.75rem] text-sm">
              {running && last ? (
                <>
                  {last.activity}
                  <span className="ml-2 tabular-nums text-ink-faint">
                    {formatDuration(now - new Date(last.started_at).getTime())}
                  </span>
                </>
              ) : last?.status === 'failed' ? (
                <span style={{ color: 'var(--color-fail)' }}>{last.error}</span>
              ) : (
                last?.summary ?? <span className="text-ink-faint">Has not run yet.</span>
              )}
            </p>

            <dl className="mt-4 grid grid-cols-3 gap-3 border-t border-rule pt-3 text-sm">
              <div>
                <dt className="text-ink-faint">Runs</dt>
                <dd className="font-semibold tabular-nums">{view?.runs ?? 0}</dd>
              </div>
              <div>
                <dt className="text-ink-faint">Time</dt>
                <dd className="font-semibold tabular-nums">{formatDuration(view?.total_duration_ms ?? 0)}</dd>
              </div>
              <div>
                <dt className="text-ink-faint">Tokens</dt>
                <dd className="font-semibold tabular-nums">{tokens ? formatTokens(tokens) : '–'}</dd>
              </div>
            </dl>

            {runs.length > 0 && (
              <ol className="mt-3 space-y-1 text-sm">
                {runs.map((run) => (
                  <li key={run.id} className="flex gap-3">
                    <span className="w-24 shrink-0 text-ink-faint">
                      {run.iteration === 0 ? 'First attempt' : `Correction ${run.iteration}`}
                    </span>
                    <span className="min-w-0 flex-1 truncate" title={run.error ?? run.summary ?? run.activity}>
                      {run.status === 'running' ? run.activity : run.error ?? run.summary}
                    </span>
                    <span className="shrink-0 tabular-nums text-ink-faint">{formatDuration(run.duration_ms)}</span>
                  </li>
                ))}
              </ol>
            )}
          </article>
        )
      })}
    </div>
  )
}

function agentStateLabel(status: string | undefined): string {
  switch (status) {
    case 'running':
      return 'Working'
    case 'succeeded':
      return 'Done'
    case 'failed':
      return 'Failed'
    default:
      return 'Idle'
  }
}

const EVENT_HIDDEN = new Set(['agent.progress'])

export function ActivityFeed({ events }: { events: WorkflowEvent[] }) {
  const visible = events.filter((e) => !EVENT_HIDDEN.has(e.type)).slice().reverse()
  return (
    <section>
      <SectionTitle aside={`${visible.length} events`}>Activity</SectionTitle>
      <ol className="sheet max-h-[28rem] divide-y divide-rule overflow-auto" aria-live="polite">
        {visible.map((event) => {
          const meta = agentMeta(event.agent)
          const failed = event.type === 'agent.failed'
          return (
            <li key={event.seq} className="flex gap-3 px-4 py-2.5 text-sm">
              <time className="w-16 shrink-0 tabular-nums text-ink-faint" dateTime={event.timestamp}>
                {new Date(event.timestamp).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' })}
              </time>
              <span className="w-24 shrink-0 font-semibold" style={{ color: meta?.color ?? 'var(--color-ink-soft)' }}>
                {meta?.label ?? (event.agent === 'orchestrator' ? 'Orchestrator' : 'Workflow')}
              </span>
              <span className="min-w-0 flex-1" style={failed ? { color: 'var(--color-fail)' } : undefined}>
                {describeEvent(event)}
              </span>
            </li>
          )
        })}
      </ol>
    </section>
  )
}

function describeEvent(event: WorkflowEvent): string {
  switch (event.type) {
    case 'agent.started':
      return `Started: ${event.message}`
    case 'agent.completed':
      return `Finished: ${event.message}`
    case 'agent.failed':
      return `Failed: ${event.message}`
    default:
      return event.message
  }
}
