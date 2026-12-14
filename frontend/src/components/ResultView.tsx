import { formatTokens, plural, STATUS_LABEL } from '../lib/format'
import { api } from '../services/api'
import { isTerminal, type WorkflowDetail } from '../types/api'
import { Empty, SectionTitle, Stat } from './primitives'

export function ResultView({ detail }: { detail: WorkflowDetail }) {
  const final = detail.final_output
  if (!isTerminal(detail.status) || !final) {
    return (
      <Empty title="The workflow is still running">
        Final deliverables appear here once the tests pass and the Reviewer approves, or the iteration limit is reached.
      </Empty>
    )
  }
  const approved = detail.status === 'completed'
  const tests = final.tests as { total?: number; passed?: number; coverage_percent?: number | null; summary?: string } | null
  const hasCode = final.files.length > 0

  return (
    <div className="space-y-8">
      <section
        className="rounded-[10px] border-l-4 bg-sheet px-6 py-5"
        style={{ borderLeftColor: approved ? 'var(--color-pass)' : 'var(--color-fail)' }}
      >
        <p className="text-2xl font-semibold tracking-tight">{STATUS_LABEL[detail.status]}</p>
        <p className="mt-1 max-w-prose text-ink-soft">{final.termination_reason ?? detail.error}</p>
        <div className="mt-4 flex flex-wrap gap-3">
          {hasCode && (
            <a className="btn btn-primary" href={api.downloadUrl(detail.workflow_id)} download>
              Download project ZIP
            </a>
          )}
        </div>
      </section>

      <dl className="grid grid-cols-2 gap-6 sm:grid-cols-4">
        <Stat label="Tests passed" value={tests ? `${tests.passed ?? 0}/${tests.total ?? 0}` : '–'} hint={tests?.summary} />
        <Stat label="Coverage" value={tests?.coverage_percent != null ? `${tests.coverage_percent}%` : '–'} />
        <Stat label="Review" value={final.review?.decision === 'approved' ? 'Approved' : final.review ? 'Rejected' : '–'} hint={final.review ? plural(final.review.findings, 'finding') : undefined} />
        <Stat
          label="Correction rounds"
          value={`${final.correction_rounds} of ${detail.max_iterations}`}
          hint={`${formatTokens(detail.usage.input_tokens + detail.usage.output_tokens)} tokens`}
        />
      </dl>

      <div className="grid gap-8 lg:grid-cols-2">
        <section>
          <SectionTitle aside={plural(final.files.length + final.test_files.length, 'file')}>Project structure</SectionTitle>
          <pre className="code-text sheet overflow-auto p-4">{renderTree([...final.files, ...final.test_files], final.project_name ?? 'project')}</pre>
        </section>
        <section>
          <SectionTitle>Review summary</SectionTitle>
          <p className="text-ink-soft">{final.review?.summary ?? 'No review was completed.'}</p>
          {final.review?.scores && (
            <ul className="mt-4 grid grid-cols-2 gap-2 text-sm">
              {Object.entries(final.review.scores).map(([k, v]) => (
                <li key={k} className="flex justify-between border-b border-rule py-1">
                  <span className="capitalize">{k.replace('_', ' ')}</span>
                  <span className="font-semibold tabular-nums">{v}/10</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  )
}

function renderTree(paths: string[], root: string): string {
  const tree: Record<string, unknown> = {}
  for (const p of [...paths].sort()) {
    let node = tree
    for (const part of p.split('/')) {
      node[part] = node[part] ?? {}
      node = node[part] as Record<string, unknown>
    }
  }
  const lines = [`${root}/`]
  const walk = (node: Record<string, unknown>, prefix: string) => {
    const keys = Object.keys(node).sort((a, b) => {
      const ad = Object.keys(node[a] as object).length > 0
      const bd = Object.keys(node[b] as object).length > 0
      return ad === bd ? a.localeCompare(b) : ad ? -1 : 1
    })
    keys.forEach((key, i) => {
      const last = i === keys.length - 1
      const child = node[key] as Record<string, unknown>
      const isDir = Object.keys(child).length > 0
      lines.push(`${prefix}${last ? '└── ' : '├── '}${key}${isDir ? '/' : ''}`)
      if (isDir) walk(child, prefix + (last ? '    ' : '│   '))
    })
  }
  walk(tree, '')
  return lines.join('\n')
}
