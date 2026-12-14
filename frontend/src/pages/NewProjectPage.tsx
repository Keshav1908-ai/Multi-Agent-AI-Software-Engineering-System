import { RequirementComposer } from '../components/RequirementComposer'

export function NewProjectPage() {
  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="text-3xl font-bold tracking-tight">New project</h1>
      <p className="mt-2 max-w-[62ch] text-ink-soft">
        The generated project is Python, tested with pytest in an offline sandbox. Ask for something that can run
        without network access or external servers; the Planner substitutes in-process equivalents such as SQLite where
        needed.
      </p>
      <div className="mt-8">
        <RequirementComposer />
      </div>
    </div>
  )
}
