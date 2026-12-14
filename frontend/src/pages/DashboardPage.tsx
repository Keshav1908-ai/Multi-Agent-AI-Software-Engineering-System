import { Link } from 'react-router-dom'
import { AgentNib, Empty, ErrorNotice, StatusBadge } from '../components/primitives'
import { RequirementComposer } from '../components/RequirementComposer'
import { useNow } from '../hooks/useNow'
import { useResource } from '../hooks/useResource'
import { AGENTS, agentMeta, formatDuration, formatTokens, timeAgo } from '../lib/format'
import { api } from '../services/api'
import type { StatsResponse, WorkflowSummary } from '../types/api'

export function DashboardPage() {
  // Refresh lists every few seconds while something is running.
  const stats = useResource(() => api.stats(), [])
  const active = (stats.data?.active ?? 0) > 0
  const tick = useNow(active, 3000)
  const workflows = useResource(() => api.listWorkflows(30), [Math.floor(tick / 3000)])
  const liveStats = useResource(() => api.stats(), [Math.floor(tick / 3000)])
  const s = liveStats.data ?? stats.data

  return (
    <div className="mx-auto max-w-6xl space-y-12">
      <section className="grid gap-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,3fr)] lg:items-start">
        <div>
          <h1 className="max-w-[18ch] text-4xl font-bold leading-[1.05] tracking-tight sm:text-5xl">
            Describe the software. Watch four agents build it.
          </h1>
          <p className="mt-4 max-w-[60ch] text-ink-soft">
            The Planner breaks your requirement into tasks, the Developer writes the code, the Tester runs real pytest
            suites in an isolated sandbox, and the Reviewer decides whether it is good enough. Failures go back to the
            Developer until both pass.
          </p>
          <div className="mt-8">
            <RequirementComposer compact />
          </div>
        </div>
        <AgentRoster stats={s} />
      </section>

      {stats.error && <ErrorNotice error={stats.error} />}
      {s && s.total > 0 && <StatsStrip stats={s} />}

      <section>
        <div className="mb-3 flex items-baseline justify-between">
          <h2 className="text-lg font-semibold tracking-tight">Recent workflows</h2>
          {active && <span className="text-sm text-ink-soft">Updating live</span>}
        </div>
        {workflows.error ? (
          <ErrorNotice error={workflows.error} />
        ) : workflows.data && workflows.data.length === 0 ? (
          <Empty title="No workflows yet">Describe a piece of software above to start the first one.</Empty>
        ) : (
          <WorkflowTable rows={workflows.data ?? []} />
        )}
      </section>
    </div>
  )
}

function AgentRoster({ stats }: { stats: StatsResponse | undefined }) {
  return (
    <aside aria-label="Agents" className="sheet divide-y divide-rule">
      {AGENTS.map((meta) => {
        const a = stats?.agents.find((x) => x.agent === meta.name)
        const running = (a?.running ?? 0) > 0
        return (
          <div key={meta.name} className="flex items-start gap-3 px-5 py-4">
            <span className="mt-1.5">
              <AgentNib agent={meta.name} live={running} />
            </span>
            <div className="min-w-0 flex-1">
              <p className="font-semibold" style={{ color: meta.color }}>
                {meta.label}
              </p>
              <p className="text-sm text-ink-soft">{meta.role}</p>
            </div>
            <div className="text-right text-xs text-ink-faint">
              {running ? (
                <span style={{ color: meta.color }}>Working now</span>
              ) : (
                <>
                  <p className="tabular-nums">{a?.runs ?? 0} runs</p>
                  {a?.avg_duration_ms != null && <p className="tabular-nums">avg {formatDuration(a.avg_duration_ms)}</p>}
                </>
              )}
            </div>
          </div>
        )
      })}
    </aside>
  )
}

function StatsStrip({ stats }: { stats: StatsResponse }) {
  const items = [
    { label: 'Workflows', value: stats.total },
    { label: 'Running', value: stats.active },
    { label: 'Approved', value: stats.by_status.completed },
    { label: 'Not approved or stopped', value: stats.by_status.failed + stats.by_status.error },
    { label: 'Approval rate', value: stats.success_rate == null ? '–' : `${stats.success_rate}%` },
    { label: 'Avg. iterations', value: stats.avg_iterations ?? '–' },
    { label: 'Tokens used', value: formatTokens(stats.tokens.input_tokens + stats.tokens.output_tokens) },
  ]
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-4 border-y border-rule py-5 sm:grid-cols-4 lg:grid-cols-7">
      {items.map((item) => (
        <div key={item.label}>
          <dt className="text-sm text-ink-soft">{item.label}</dt>
          <dd className="text-xl font-semibold tabular-nums">{item.value}</dd>
        </div>
      ))}
    </dl>
  )
}

function WorkflowTable({ rows }: { rows: WorkflowSummary[] }) {
  return (
    <div className="sheet overflow-x-auto">
      <table className="w-full min-w-[46rem] text-sm">
        <thead className="text-left text-ink-soft">
          <tr className="border-b border-rule">
            <th className="px-4 py-2.5 font-normal">Requirement</th>
            <th className="px-2 py-2.5 font-normal">Status</th>
            <th className="px-2 py-2.5 font-normal">Tests</th>
            <th className="px-2 py-2.5 font-normal">Review</th>
            <th className="px-2 py-2.5 font-normal">Rounds</th>
            <th className="px-4 py-2.5 text-right font-normal">Updated</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-rule">
          {rows.map((w) => {
            const current = agentMeta(w.current_agent)
            return (
              <tr key={w.workflow_id} className="hover:bg-paper/60">
                <td className="max-w-0 px-4 py-3">
                  <Link to={`/workflows/${w.workflow_id}`} className="block truncate font-semibold hover:underline">
                    {w.project_name ?? w.title}
                  </Link>
                  <p className="truncate text-ink-faint">
                    {current ? (
                      <span style={{ color: current.color }}>{current.label} is working</span>
                    ) : (
                      w.title
                    )}
                  </p>
                </td>
                <td className="px-2 py-3">
                  <StatusBadge status={w.status} />
                </td>
                <td className="px-2 py-3 tabular-nums">
                  {w.tests ? (
                    <span style={{ color: w.tests.failed ? 'var(--color-fail)' : 'var(--color-pass)' }}>
                      {w.tests.passed}/{w.tests.total}
                    </span>
                  ) : (
                    <span className="text-ink-faint">–</span>
                  )}
                </td>
                <td className="px-2 py-3">
                  {w.review_decision ? (
                    <span style={{ color: w.review_decision === 'approved' ? 'var(--color-pass)' : 'var(--color-fail)' }}>
                      {w.review_decision === 'approved' ? 'Approved' : 'Rejected'}
                    </span>
                  ) : (
                    <span className="text-ink-faint">–</span>
                  )}
                </td>
                <td className="px-2 py-3 tabular-nums">
                  {w.iteration_count}/{w.max_iterations}
                </td>
                <td className="px-4 py-3 text-right text-ink-soft">{timeAgo(w.updated_at)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
