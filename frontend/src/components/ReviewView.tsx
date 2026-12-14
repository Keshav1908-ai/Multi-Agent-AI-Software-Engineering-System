import { useEffect, useState } from 'react'
import { useResource } from '../hooks/useResource'
import { api } from '../services/api'
import type { ReviewFinding, Severity } from '../types/api'
import { Empty, ErrorNotice, Loading, SectionTitle } from './primitives'

const SEVERITY_ORDER: Severity[] = ['critical', 'high', 'medium', 'low', 'info']
const SEVERITY_COLOR: Record<Severity, string> = {
  critical: 'var(--color-fail)',
  high: 'var(--color-fail)',
  medium: 'var(--color-warn)',
  low: 'var(--color-ink-soft)',
  info: 'var(--color-ink-faint)',
}
const SCORE_LABEL: Record<string, string> = {
  correctness: 'Correctness',
  readability: 'Readability',
  maintainability: 'Maintainability',
  security: 'Security',
  standards: 'Standards',
  requirement_compliance: 'Requirements',
}

export function ReviewView({ workflowId, refreshKey }: { workflowId: string; refreshKey: unknown }) {
  const { data, error, loading } = useResource(() => api.review(workflowId), [workflowId, refreshKey])
  const history = data?.history ?? []
  const [selected, setSelected] = useState<number>()

  useEffect(() => {
    setSelected(history.length ? history.length - 1 : undefined)
  }, [history.length])

  if (error) return <ErrorNotice error={error} />
  if (!data && loading) return <Loading label="Loading review" />
  if (selected === undefined || !history[selected])
    return <Empty title="No review yet">The Reviewer reads the code as soon as the Developer delivers it.</Empty>

  const review = history[selected]
  const approved = review.decision === 'approved'
  const findings = [...review.findings].sort(
    (a, b) => SEVERITY_ORDER.indexOf(a.severity) - SEVERITY_ORDER.indexOf(b.severity),
  )

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-prose">
          <p className="text-xl font-semibold" style={{ color: approved ? 'var(--color-pass)' : 'var(--color-fail)' }}>
            {approved ? 'Approved' : 'Changes requested'}
          </p>
          <p className="mt-1 text-ink-soft">{review.summary}</p>
          {review.policy_notes.map((note) => (
            <p key={note} className="mt-2 text-sm" style={{ color: 'var(--color-reviewer)' }}>
              The Reviewer marked this {review.reviewer_decision}; the approval policy changed it. {note}
            </p>
          ))}
        </div>
        {history.length > 1 && (
          <div role="tablist" aria-label="Review round" className="flex flex-wrap gap-1.5">
            {history.map((r, i) => (
              <button
                key={i}
                type="button"
                role="tab"
                aria-selected={i === selected}
                onClick={() => setSelected(i)}
                className={`rounded-md border px-3 py-1.5 text-sm ${
                  i === selected ? 'border-ink bg-ink text-sheet' : 'border-rule-strong bg-sheet hover:border-ink-soft'
                }`}
              >
                {r.iteration === 0 ? 'First attempt' : `Correction ${r.iteration}`}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <section>
          <SectionTitle aside="out of 10">Scores</SectionTitle>
          <dl className="space-y-3">
            {Object.entries(review.scores).map(([key, value]) => (
              <div key={key}>
                <div className="flex justify-between text-sm">
                  <dt>{SCORE_LABEL[key] ?? key}</dt>
                  <dd className="font-semibold tabular-nums">{value}</dd>
                </div>
                <div className="mt-1 h-1.5 rounded-full bg-rule" aria-hidden>
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${Math.max(0, Math.min(10, value)) * 10}%`,
                      background: value < 4 ? 'var(--color-fail)' : value < 7 ? 'var(--color-warn)' : 'var(--color-reviewer)',
                    }}
                  />
                </div>
              </div>
            ))}
          </dl>

          {review.strengths.length > 0 && (
            <div className="mt-8">
              <SectionTitle>Strengths</SectionTitle>
              <ul className="list-disc space-y-1 pl-5 text-sm text-ink-soft">
                {review.strengths.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ul>
            </div>
          )}
        </section>

        <section>
          <SectionTitle aside={`${findings.length} total`}>Findings</SectionTitle>
          {findings.length === 0 ? (
            <Empty title="No findings" />
          ) : (
            <ul className="space-y-3">
              {findings.map((f, i) => (
                <FindingItem key={i} finding={f} />
              ))}
            </ul>
          )}
        </section>
      </div>

      <section>
        <SectionTitle>Requirement coverage</SectionTitle>
        <table className="sheet w-full text-sm">
          <tbody className="divide-y divide-rule">
            {review.requirement_coverage.map((r) => (
              <tr key={r.requirement_id}>
                <td className="w-24 px-4 py-2 font-semibold">{r.requirement_id}</td>
                <td
                  className="w-24 px-2 py-2 font-semibold"
                  style={{
                    color: r.status === 'met' ? 'var(--color-pass)' : r.status === 'partial' ? 'var(--color-warn)' : 'var(--color-fail)',
                  }}
                >
                  {r.status === 'met' ? 'Met' : r.status === 'partial' ? 'Partial' : 'Missing'}
                </td>
                <td className="px-4 py-2 text-ink-soft">{r.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  )
}

function FindingItem({ finding }: { finding: ReviewFinding }) {
  const color = SEVERITY_COLOR[finding.severity]
  return (
    <li className="sheet border-l-[3px] px-4 py-3" style={{ borderLeftColor: color }}>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm">
        <span className="font-semibold capitalize" style={{ color }}>
          {finding.severity}
        </span>
        <span className="capitalize text-ink-soft">{finding.category}</span>
        <code className="code-text text-ink-faint">
          {finding.file}
          {finding.line ? `:${finding.line}` : ''}
        </code>
      </div>
      <p className="mt-1">{finding.message}</p>
      <p className="mt-1 text-sm text-ink-soft">Suggestion: {finding.suggestion}</p>
    </li>
  )
}
