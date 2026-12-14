import { useEffect, useState } from 'react'
import { useResource } from '../hooks/useResource'
import { formatDuration } from '../lib/format'
import { api } from '../services/api'
import type { TestCaseResult, TestReport } from '../types/api'
import { Empty, ErrorNotice, Loading, SectionTitle, Stat } from './primitives'

const REPORT_STATUS: Record<TestReport['status'], { label: string; color: string }> = {
  passed: { label: 'All tests passed', color: 'var(--color-pass)' },
  failed: { label: 'Some tests failed', color: 'var(--color-fail)' },
  execution_error: { label: 'Tests could not run', color: 'var(--color-fail)' },
  infrastructure_error: { label: 'Sandbox failure', color: 'var(--color-fail)' },
}

export function TestsView({ workflowId, refreshKey }: { workflowId: string; refreshKey: unknown }) {
  const { data, error, loading } = useResource(() => api.tests(workflowId), [workflowId, refreshKey])
  const [selected, setSelected] = useState<number>()
  const history = data?.history ?? []

  useEffect(() => {
    setSelected(history.length ? history.length - 1 : undefined)
  }, [history.length])

  if (error) return <ErrorNotice error={error} />
  if (!data && loading) return <Loading label="Loading test results" />
  if (!history.length || selected === undefined || !history[selected])
    return <Empty title="No test runs yet">The Tester runs the suite after the Developer delivers code.</Empty>

  const report = history[selected]
  const status = REPORT_STATUS[report.status]
  const failing = report.cases.filter((c) => c.status === 'failed' || c.status === 'error')

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xl font-semibold" style={{ color: status.color }}>
            {status.label}
          </p>
          <p className="text-sm text-ink-soft">{report.summary}</p>
        </div>
        <IterationPicker count={history.length} selected={selected} onSelect={setSelected} reports={history} />
      </div>

      <dl className="sheet grid grid-cols-2 gap-6 px-5 py-4 sm:grid-cols-3 lg:grid-cols-6">
        <Stat label="Total" value={report.total} />
        <Stat label="Passed" value={<span style={{ color: 'var(--color-pass)' }}>{report.passed}</span>} />
        <Stat
          label="Failed"
          value={<span style={{ color: failing.length ? 'var(--color-fail)' : undefined }}>{report.failed + report.errors}</span>}
        />
        <Stat label="Skipped" value={report.skipped} />
        <Stat label="Coverage" value={report.coverage_percent === null ? '–' : `${report.coverage_percent}%`} hint="source lines" />
        <Stat label="Run time" value={formatDuration(report.duration_ms)} hint={`exit code ${report.exit_code ?? '–'}`} />
      </dl>

      <section>
        <SectionTitle aside={report.generated_by_tester ? 'Suite written this round' : 'Same suite re-run'}>
          Test cases
        </SectionTitle>
        {report.cases.length === 0 ? (
          <Empty title="No test results were collected">See the execution log below for the cause.</Empty>
        ) : (
          <ul className="sheet divide-y divide-rule">
            {report.cases.map((c) => (
              <CaseRow key={`${c.classname}.${c.name}`} result={c} />
            ))}
          </ul>
        )}
      </section>

      <section className="grid gap-6 lg:grid-cols-2">
        <Log title="Standard output" text={report.stdout} />
        <Log title="Standard error" text={report.stderr} />
      </section>

      {data!.dispute_resolutions.length > 0 && (
        <section>
          <SectionTitle>Disputed tests</SectionTitle>
          <ul className="space-y-2 text-sm">
            {data!.dispute_resolutions.map((d) => (
              <li key={d.test_name}>
                <code className="code-text">{d.test_name}</code>{' '}
                <span className="font-semibold">{d.accepted ? 'changed by the Tester' : 'kept by the Tester'}</span>
                <span className="text-ink-soft">: {d.explanation}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

function IterationPicker({
  count,
  selected,
  onSelect,
  reports,
}: {
  count: number
  selected: number
  onSelect: (i: number) => void
  reports: TestReport[]
}) {
  return (
    <div role="tablist" aria-label="Test run" className="flex flex-wrap gap-1.5">
      {Array.from({ length: count }, (_, i) => {
        const r = reports[i]
        const ok = r.status === 'passed'
        return (
          <button
            key={i}
            role="tab"
            aria-selected={i === selected}
            type="button"
            onClick={() => onSelect(i)}
            className={`rounded-md border px-3 py-1.5 text-sm ${
              i === selected ? 'border-ink bg-ink text-sheet' : 'border-rule-strong bg-sheet hover:border-ink-soft'
            }`}
          >
            {r.iteration === 0 ? 'First attempt' : `Correction ${r.iteration}`}
            <span
              className="ml-2 tabular-nums"
              style={{ color: i === selected ? undefined : ok ? 'var(--color-pass)' : 'var(--color-fail)' }}
            >
              {r.passed}/{r.total}
            </span>
          </button>
        )
      })}
    </div>
  )
}

function CaseRow({ result }: { result: TestCaseResult }) {
  const failed = result.status === 'failed' || result.status === 'error'
  const [open, setOpen] = useState(failed)
  const color =
    result.status === 'passed' ? 'var(--color-pass)' : result.status === 'skipped' ? 'var(--color-ink-faint)' : 'var(--color-fail)'
  return (
    <li>
      <button
        type="button"
        className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm disabled:cursor-default"
        onClick={() => setOpen((o) => !o)}
        disabled={!result.details && !result.message}
        aria-expanded={open}
      >
        <span className="w-16 shrink-0 font-semibold" style={{ color }}>
          {result.status === 'error' ? 'Error' : result.status.charAt(0).toUpperCase() + result.status.slice(1)}
        </span>
        <code className="code-text min-w-0 flex-1 truncate text-ink">{result.name}</code>
        <span className="hidden truncate text-ink-faint sm:block">{result.classname}</span>
        <span className="w-16 shrink-0 text-right tabular-nums text-ink-faint">{formatDuration(Math.round(result.duration_ms))}</span>
      </button>
      {open && (result.details || result.message) && (
        <pre className="code-text mx-4 mb-3 max-h-72 overflow-auto rounded-md bg-fail-wash p-3 whitespace-pre-wrap text-ink">
          {result.details ?? result.message}
        </pre>
      )}
    </li>
  )
}

function Log({ title, text }: { title: string; text: string }) {
  return (
    <div className="min-w-0">
      <p className="mb-1.5 text-sm text-ink-soft">{title}</p>
      <pre className="code-text sheet max-h-80 overflow-auto p-3 whitespace-pre-wrap">
        {text.trim() || <span className="text-ink-faint">(empty)</span>}
      </pre>
    </div>
  )
}
