import { useResource } from '../hooks/useResource'
import { api } from '../services/api'
import { Empty, ErrorNotice, Loading, SectionTitle } from './primitives'

export function PlanView({ workflowId, refreshKey }: { workflowId: string; refreshKey: unknown }) {
  const { data, error, loading } = useResource(() => api.plan(workflowId), [workflowId, refreshKey])
  if (error) return <ErrorNotice error={error} />
  if (!data && loading) return <Loading label="Loading plan" />
  const plan = data?.plan
  if (!plan) return <Empty title="No plan yet">The Planner is still analysing the requirement.</Empty>

  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <div className="space-y-8">
        <section>
          <h2 className="text-2xl font-semibold tracking-tight">{plan.project_name}</h2>
          <p className="mt-2 max-w-prose text-ink-soft">{plan.summary}</p>
          <p className="mt-3 text-sm text-ink-soft">
            Entry point <code className="code-text rounded bg-paper px-1.5 py-0.5 text-ink">{plan.entry_point}</code>
          </p>
        </section>

        <section>
          <SectionTitle aside={`${plan.requirements.length} total`}>Requirements</SectionTitle>
          <table className="sheet w-full overflow-hidden text-sm">
            <tbody className="divide-y divide-rule">
              {plan.requirements.map((r) => (
                <tr key={r.id} className="align-top">
                  <td className="w-20 px-4 py-2.5 font-semibold" style={{ color: 'var(--color-planner)' }}>
                    {r.id}
                  </td>
                  <td className="px-2 py-2.5">{r.description}</td>
                  <td className="w-40 px-4 py-2.5 text-right text-ink-faint">
                    {r.type === 'functional' ? 'Functional' : 'Non-functional'}, {r.priority}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section>
          <SectionTitle>Tasks in dependency order</SectionTitle>
          <ol className="space-y-3">
            {plan.tasks.map((t, i) => (
              <li key={t.id} className="flex gap-4">
                <span className="mt-0.5 w-8 shrink-0 text-right font-semibold tabular-nums text-ink-faint">{i + 1}</span>
                <div className="min-w-0 border-l border-rule pl-4">
                  <p className="font-semibold">{t.title}</p>
                  <p className="text-sm text-ink-soft">{t.description}</p>
                  <p className="mt-1 text-xs text-ink-faint">
                    {t.files.length > 0 && <>Touches {t.files.join(', ')}</>}
                    {t.depends_on.length > 0 && <> after {t.depends_on.join(', ')}</>}
                  </p>
                </div>
              </li>
            ))}
          </ol>
        </section>
      </div>

      <aside className="space-y-8">
        <section>
          <SectionTitle>Files</SectionTitle>
          <ul className="sheet divide-y divide-rule text-sm">
            {plan.files.map((f) => (
              <li key={f.path} className="px-4 py-2">
                <code className="code-text text-ink">{f.path}</code>
                <p className="text-ink-soft">{f.purpose}</p>
              </li>
            ))}
          </ul>
        </section>
        <section>
          <SectionTitle>Technologies</SectionTitle>
          <ul className="space-y-1.5 text-sm">
            {plan.technologies.map((t) => (
              <li key={t.name}>
                <span className="font-semibold">{t.name}</span> <span className="text-ink-soft">for {t.purpose}</span>
              </li>
            ))}
          </ul>
        </section>
        <section>
          <SectionTitle>Testing strategy</SectionTitle>
          <p className="text-sm text-ink-soft">{plan.testing_strategy}</p>
        </section>
        <TextList title="Assumptions" items={plan.assumptions} />
        <TextList title="Risks" items={plan.risks} />
      </aside>
    </div>
  )
}

function TextList({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null
  return (
    <section>
      <SectionTitle>{title}</SectionTitle>
      <ul className="list-disc space-y-1 pl-5 text-sm text-ink-soft">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </section>
  )
}
