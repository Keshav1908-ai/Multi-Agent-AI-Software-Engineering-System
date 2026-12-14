import { lazy, Suspense, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ActivityFeed, AgentPanels } from '../components/AgentActivity'
import { PlanView } from '../components/PlanView'
import { ErrorNotice, Loading, StatusBadge } from '../components/primitives'
import { ResultView } from '../components/ResultView'
import { ReviewView } from '../components/ReviewView'
import { RunLedger } from '../components/RunLedger'
import { TestsView } from '../components/TestsView'
import { useNow } from '../hooks/useNow'
import { useWorkflowLive, type Connection } from '../hooks/useWorkflowLive'
import { formatDuration, timeAgo } from '../lib/format'
import { api, ApiError } from '../services/api'
import { isTerminal } from '../types/api'

// Monaco is large; load the code viewer only when its tab opens.
const CodeView = lazy(() => import('../components/CodeView').then((m) => ({ default: m.CodeView })))

const TABS = [
  { id: 'activity', label: 'Agents' },
  { id: 'plan', label: 'Plan' },
  { id: 'code', label: 'Code' },
  { id: 'tests', label: 'Tests' },
  { id: 'review', label: 'Review' },
  { id: 'result', label: 'Result' },
] as const
type TabId = (typeof TABS)[number]['id']

export function WorkflowPage() {
  const { id = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const tab = (TABS.find((t) => t.id === params.get('tab'))?.id ?? 'activity') as TabId
  const { detail, error, connection, refresh } = useWorkflowLive(id)
  const [cancelError, setCancelError] = useState<ApiError>()
  const [showFull, setShowFull] = useState(false)
  const running = detail ? !isTerminal(detail.status) : false
  const now = useNow(running)

  // Artifacts refetch only when an agent finishes or the status changes.
  const artifactKey = useMemo(
    () => (detail ? `${detail.status}:${detail.agent_runs.filter((r) => r.status !== 'running').length}` : ''),
    [detail],
  )

  if (error && !detail) {
    return (
      <div className="mx-auto max-w-3xl space-y-4">
        <ErrorNotice error={error.status === 404 ? 'This workflow does not exist.' : error} />
        <Link to="/" className="btn btn-quiet">
          Back to workflows
        </Link>
      </div>
    )
  }
  if (!detail) return <Loading label="Loading workflow" />

  const elapsed = detail.duration_ms ?? (running && detail.created_at ? now - new Date(detail.created_at).getTime() : null)
  const liveDuration = running ? now - new Date(detail.created_at).getTime() : elapsed
  const hasCode = detail.agent_runs.some((r) => r.agent === 'developer' && r.status === 'succeeded')

  async function cancel() {
    try {
      await api.cancel(id)
      await refresh()
    } catch (err) {
      if (err instanceof ApiError) setCancelError(err)
    }
  }

  return (
    <div className="mx-auto max-w-7xl space-y-8">
      <header className="space-y-4">
        <Link to="/" className="text-sm text-ink-soft hover:text-ink">
          All workflows
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 max-w-3xl">
            <h1 className="text-3xl font-bold leading-tight tracking-tight">{detail.project_name ?? detail.title}</h1>
            <dl className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm text-ink-soft">
              <div className="flex gap-1.5">
                <dt className="sr-only">Model</dt>
                <dd>{detail.model_preset}</dd>
              </div>
              <div className="flex gap-1.5">
                <dt>Started</dt>
                <dd>{timeAgo(detail.created_at, now)}</dd>
              </div>
              <div className="flex gap-1.5">
                <dt>Elapsed</dt>
                <dd className="tabular-nums">{formatDuration(liveDuration)}</dd>
              </div>
              <div className="flex gap-1.5">
                <dt>Correction rounds</dt>
                <dd className="tabular-nums">
                  {detail.iteration_count} of {detail.max_iterations}
                </dd>
              </div>
            </dl>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <ConnectionNote connection={connection} running={running} />
            <StatusBadge status={detail.status} size="lg" />
            {running && (
              <button type="button" className="btn btn-quiet" onClick={cancel}>
                Cancel workflow
              </button>
            )}
            {hasCode && (
              <a className="btn btn-primary" href={api.downloadUrl(id)} download>
                Download ZIP
              </a>
            )}
          </div>
        </div>

        <div className="max-w-[75ch] text-ink-soft">
          <p className={showFull ? 'whitespace-pre-wrap' : 'line-clamp-2'}>{detail.requirements}</p>
          {detail.requirements.length > 160 && (
            <button type="button" className="mt-1 text-sm font-semibold text-ink" onClick={() => setShowFull((v) => !v)}>
              {showFull ? 'Show less' : 'Show full requirement'}
            </button>
          )}
        </div>

        {isTerminal(detail.status) && detail.status !== 'completed' && (detail.termination_reason || detail.error) && (
          <ErrorNotice error={detail.termination_reason ?? detail.error ?? ''} />
        )}
        {cancelError && <ErrorNotice error={cancelError} />}
      </header>

      <RunLedger detail={detail} />

      <div>
        <div role="tablist" aria-label="Workflow sections" className="flex gap-1 overflow-x-auto border-b border-rule">
          {TABS.map((t) => (
            <button
              key={t.id}
              role="tab"
              type="button"
              aria-selected={tab === t.id}
              onClick={() => setParams(t.id === 'activity' ? {} : { tab: t.id }, { replace: true })}
              className={`-mb-px border-b-2 px-4 py-2.5 text-sm font-semibold whitespace-nowrap ${
                tab === t.id ? 'border-ink text-ink' : 'border-transparent text-ink-soft hover:text-ink'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
        <div role="tabpanel" className="pt-6">
          {tab === 'activity' && (
            <div className="grid gap-8 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              <AgentPanels detail={detail} />
              <ActivityFeed events={detail.events} />
            </div>
          )}
          {tab === 'plan' && <PlanView workflowId={id} refreshKey={artifactKey} />}
          {tab === 'code' && (
            <Suspense fallback={<Loading label="Loading code viewer" />}>
              <CodeView workflowId={id} refreshKey={artifactKey} />
            </Suspense>
          )}
          {tab === 'tests' && <TestsView workflowId={id} refreshKey={artifactKey} />}
          {tab === 'review' && <ReviewView workflowId={id} refreshKey={artifactKey} />}
          {tab === 'result' && <ResultView detail={detail} />}
        </div>
      </div>
    </div>
  )
}

function ConnectionNote({ connection, running }: { connection: Connection; running: boolean }) {
  if (!running) return null
  const text =
    connection === 'live' ? 'Live updates' : connection === 'polling' ? 'Updating every 2 s' : 'Connecting'
  return <span className="text-sm text-ink-faint">{text}</span>
}
