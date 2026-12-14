import { useEffect, useId, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { useResource } from '../hooks/useResource'
import { api, ApiError } from '../services/api'
import { ErrorNotice } from './primitives'

const MIN_LENGTH = 10
const MAX_LENGTH = 8000

export const EXAMPLES = [
  'Build an inventory service for a small bookshop: add books with ISBN validation, adjust stock, list low-stock titles and record sales with totals.',
  'Create a URL shortener library with deterministic short codes, collision handling, click counting and expiry dates.',
  'Write a task management API with FastAPI: user registration with hashed passwords, token login and CRUD for tasks stored in SQLite.',
]

export function RequirementComposer({ initial = '', compact = false }: { initial?: string; compact?: boolean }) {
  const navigate = useNavigate()
  const models = useResource(() => api.models(), [])
  const [text, setText] = useState(initial)
  const [iterations, setIterations] = useState(3)
  const [preset, setPreset] = useState<string>()
  const [error, setError] = useState<ApiError | string>()
  const [submitting, setSubmitting] = useState(false)
  const ids = { text: useId(), help: useId(), model: useId(), iterations: useId() }

  useEffect(() => {
    if (models.data && !preset) setPreset(models.data.default)
  }, [models.data, preset])

  const trimmed = text.trim()
  const tooShort = trimmed.length < MIN_LENGTH
  const selectedPreset = models.data?.presets.find((p) => p.id === preset)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (tooShort) {
      setError(`Describe the software in at least ${MIN_LENGTH} characters.`)
      return
    }
    setSubmitting(true)
    setError(undefined)
    try {
      const created = await api.createWorkflow({ requirements: trimmed, max_iterations: iterations, model_preset: preset })
      navigate(`/workflows/${created.workflow_id}`)
    } catch (err) {
      setError(err instanceof ApiError ? err : String(err))
      setSubmitting(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <div>
        <label htmlFor={ids.text} className="sr-only">
          Software requirement
        </label>
        <textarea
          id={ids.text}
          aria-describedby={ids.help}
          className="field code-text min-h-36 resize-y !font-sans !text-base !leading-relaxed"
          rows={compact ? 4 : 7}
          maxLength={MAX_LENGTH}
          placeholder="Describe the software you want built: what it does, who uses it, and any rules it must follow."
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <p id={ids.help} className="mt-1 flex justify-between text-xs text-ink-faint">
          <span>Plain language is fine. The Planner turns it into requirements and tasks.</span>
          <span className="tabular-nums">
            {text.length}/{MAX_LENGTH}
          </span>
        </p>
      </div>

      {!compact && (
        <div>
          <p className="mb-2 text-sm text-ink-soft">Or start from an example</p>
          <div className="flex flex-col gap-2">
            {EXAMPLES.map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => setText(example)}
                className="rounded-md border border-rule bg-sheet px-3 py-2 text-left text-sm text-ink-soft hover:border-rule-strong hover:text-ink"
              >
                {example}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_12rem_auto] sm:items-end">
        <div>
          <label htmlFor={ids.model} className="text-sm text-ink-soft">
            Model
          </label>
          <select
            id={ids.model}
            className="field mt-1"
            value={preset ?? ''}
            onChange={(e) => setPreset(e.target.value)}
            disabled={!models.data}
          >
            {models.data?.presets.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor={ids.iterations} className="text-sm text-ink-soft">
            Correction rounds allowed
          </label>
          <input
            id={ids.iterations}
            type="number"
            min={0}
            max={10}
            className="field mt-1 tabular-nums"
            value={iterations}
            onChange={(e) => setIterations(Math.max(0, Math.min(10, Number(e.target.value) || 0)))}
          />
        </div>
        <button type="submit" className="btn btn-primary justify-center" disabled={submitting || tooShort}>
          {submitting ? 'Starting…' : 'Start workflow'}
        </button>
      </div>
      {selectedPreset?.description && <p className="text-xs text-ink-faint">{selectedPreset.description}</p>}
      {models.error && <ErrorNotice error={models.error} />}
      {error && <ErrorNotice error={error} />}
    </form>
  )
}
