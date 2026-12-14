import { useNow } from '../hooks/useNow'
import { agentMeta, formatDuration, OUTCOME_LABEL, plural } from '../lib/format'
import { isTerminal, type AgentRun, type IterationRecord, type WorkflowDetail } from '../types/api'
import { AgentNib } from './primitives'

/**
 * The run ledger: one row per development iteration with the Developer,
 * Tester, Reviewer and the orchestrator's decision. When the decision sends
 * work back, a return line is drawn from the decision to the next row's
 * Developer. Everything shown comes from recorded agent runs and iterations.
 */
export function RunLedger({ detail }: { detail: WorkflowDetail }) {
  const running = detail.agent_runs.some((r) => r.status === 'running')
  const now = useNow(running)
  const finished = isTerminal(detail.status)
  const planner = lastRun(detail.agent_runs, 'planner', 0)

  const lastRunIteration = Math.max(0, ...detail.agent_runs.map((r) => r.iteration))
  const laps = Math.max(detail.iterations.length, lastRunIteration + 1, detail.iteration_count + 1)
  const showLaps = planner?.status === 'succeeded' || detail.agent_runs.some((r) => r.agent !== 'planner')

  return (
    <section aria-label="Run ledger" className="sheet overflow-hidden">
      <div className="hidden grid-cols-[8.5rem_repeat(4,minmax(0,1fr))] gap-3 border-b border-rule px-5 py-2.5 text-sm text-ink-soft md:grid">
        <span />
        <span>Developer</span>
        <span className="col-span-2 flex items-center gap-2">
          Tester and Reviewer
          <span className="text-xs text-ink-faint">run side by side</span>
        </span>
        <span>Decision</span>
      </div>

      <LedgerRow label="Plan" sub="once">
        <div className="md:col-span-4">
          <Station agent="planner" run={planner} now={now} finished={finished} wide />
        </div>
      </LedgerRow>

      {showLaps &&
        Array.from({ length: laps }, (_, i) => {
          const record = detail.iterations.find((it) => it.iteration === i)
          const nextRecord = record?.next_step === 'developer'
          return (
            <div key={i}>
              <LedgerRow
                label={i === 0 ? 'First attempt' : `Correction ${i}`}
                sub={i === 0 ? undefined : `of ${detail.max_iterations}`}
              >
                <Station agent="developer" run={lastRun(detail.agent_runs, 'developer', i)} now={now} finished={finished} />
                <Station agent="tester" run={lastRun(detail.agent_runs, 'tester', i)} now={now} finished={finished} />
                <Station agent="reviewer" run={lastRun(detail.agent_runs, 'reviewer', i)} now={now} finished={finished} />
                <Decision record={record} finished={finished} />
              </LedgerRow>
              {nextRecord && <ReturnLine record={record!} />}
            </div>
          )
        })}
    </section>
  )
}

function lastRun(runs: AgentRun[], agent: string, iteration: number): AgentRun | undefined {
  for (let i = runs.length - 1; i >= 0; i--) {
    if (runs[i].agent === agent && runs[i].iteration === iteration) return runs[i]
  }
  return undefined
}

function LedgerRow({ label, sub, children }: { label: string; sub?: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-1 gap-2 border-b border-rule px-5 py-3 last:border-b-0 md:grid-cols-[8.5rem_repeat(4,minmax(0,1fr))] md:gap-3">
      <div className="pt-1">
        <p className="font-semibold">{label}</p>
        {sub && <p className="text-xs text-ink-faint">{sub}</p>}
      </div>
      {children}
    </div>
  )
}

function Station({
  agent,
  run,
  now,
  finished,
  wide = false,
}: {
  agent: string
  run: AgentRun | undefined
  now: number
  finished: boolean
  wide?: boolean
}) {
  const meta = agentMeta(agent)!
  if (!run) {
    return (
      <div className="flex min-h-[4.5rem] items-center gap-2 rounded-md border border-dashed border-rule-strong px-3 text-sm text-ink-faint">
        <span className="md:hidden">{meta.label}:</span>
        {finished ? 'Not run' : 'Waiting'}
      </div>
    )
  }
  const live = run.status === 'running'
  const failed = run.status === 'failed'
  const elapsed = live ? now - new Date(run.started_at).getTime() : run.duration_ms
  return (
    <div
      className="min-h-[4.5rem] rounded-md border border-t-[3px] px-3 py-2 text-sm"
      style={{
        borderColor: failed ? 'var(--color-fail)' : live ? meta.color : 'var(--color-rule)',
        borderTopColor: failed ? 'var(--color-fail)' : meta.color,
        background: live ? meta.wash : failed ? 'var(--color-fail-wash)' : 'var(--color-sheet)',
      }}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 font-semibold" style={{ color: meta.color }}>
          <AgentNib agent={agent} live={live} size={8} />
          {meta.label}
        </span>
        <span className="text-xs tabular-nums text-ink-faint">{formatDuration(elapsed)}</span>
      </div>
      <p className={`mt-1 text-ink-soft ${wide ? '' : 'line-clamp-2'}`} style={failed ? { color: 'var(--color-fail)' } : undefined}>
        {live ? run.activity : failed ? run.error : run.summary}
      </p>
    </div>
  )
}

function Decision({ record, finished }: { record: IterationRecord | undefined; finished: boolean }) {
  if (!record) {
    return (
      <div className="flex min-h-[4.5rem] items-center rounded-md border border-dashed border-rule-strong px-3 text-sm text-ink-faint">
        {finished ? 'No decision' : 'Waits for tests and review'}
      </div>
    )
  }
  const ok = record.outcome === 'success'
  const color = ok ? 'var(--color-pass)' : 'var(--color-fail)'
  const next =
    record.next_step === 'complete' ? 'Approved' : record.next_step === 'developer' ? 'Sent back to the Developer' : 'Stopped'
  return (
    <div className="min-h-[4.5rem] rounded-md border border-rule bg-sheet px-3 py-2 text-sm">
      <p className="font-semibold" style={{ color }}>
        {next}
      </p>
      <p className="mt-1 text-ink-soft">{OUTCOME_LABEL[record.outcome]}</p>
      {record.tests_total > 0 && (
        <p className="text-xs tabular-nums text-ink-faint">
          {record.tests_passed}/{record.tests_total} tests passed
        </p>
      )}
    </div>
  )
}

function ReturnLine({ record }: { record: IterationRecord }) {
  const parts: string[] = []
  if (record.tests_failed > 0) parts.push(plural(record.tests_failed, 'failing test'))
  if (record.blocking_findings > 0) parts.push(plural(record.blocking_findings, 'blocking finding'))
  if (record.outcome === 'execution_error') parts.push('test run error')
  if (record.review_decision === 'rejected' && record.blocking_findings === 0) parts.push('review rejected')
  return (
    <div className="hidden border-b border-rule px-5 md:grid md:grid-cols-[8.5rem_repeat(4,minmax(0,1fr))] md:gap-3" aria-hidden>
      <div />
      <div className="relative col-span-4 h-8">
        <svg className="absolute inset-0 h-full w-full overflow-visible" viewBox="0 0 100 32" preserveAspectRatio="none">
          <path
            d="M 87.5 0 V 14 H 12.5 V 32"
            fill="none"
            stroke="var(--color-ink-faint)"
            strokeWidth="1.25"
            strokeDasharray="4 3"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        <span
          className="absolute bottom-0 h-0 w-0 -translate-x-1/2 border-x-[5px] border-t-[6px] border-x-transparent"
          style={{ left: '12.5%', borderTopColor: 'var(--color-ink-faint)' }}
        />
        <span className="absolute left-1/2 top-[14px] -translate-x-1/2 -translate-y-1/2 bg-sheet px-2 text-xs text-ink-soft">
          Feedback: {parts.join(', ') || 'changes requested'}
        </span>
      </div>
    </div>
  )
}
