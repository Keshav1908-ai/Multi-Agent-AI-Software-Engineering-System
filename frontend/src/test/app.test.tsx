import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { RequirementComposer } from '../components/RequirementComposer'
import { RunLedger } from '../components/RunLedger'
import { formatDuration, plural } from '../lib/format'
import { WorkflowPage } from '../pages/WorkflowPage'
import { api, ApiError } from '../services/api'
import { detail, FakeWebSocket, jsonResponse } from './fixtures'

const MODELS = {
  default: 'opus-high',
  presets: [
    { id: 'opus-high', label: 'Claude Opus 5.5 · high effort', provider: 'anthropic', model: 'claude-opus-5-5', effort: 'high', description: 'Thorough.' },
    { id: 'scripted-demo', label: 'Scripted demo', provider: 'scripted', model: 'scripted', effort: 'low', description: 'Offline.' },
  ],
}

describe('format helpers', () => {
  it('formats durations and plurals', () => {
    expect(formatDuration(450)).toBe('450 ms')
    expect(formatDuration(4200)).toBe('4.2 s')
    expect(formatDuration(125_000)).toBe('2 min 5 s')
    expect(plural(1, 'finding')).toBe('1 finding')
    expect(plural(3, 'finding')).toBe('3 findings')
  })
})

describe('api client', () => {
  it('turns error envelopes into ApiError with field details', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(
          { error: { code: 'validation_error', message: 'Request validation failed.', details: { errors: [{ loc: ['body', 'requirements'], msg: 'too short' }] } } },
          422,
        ),
      ),
    )
    const error = await api.createWorkflow({ requirements: 'x', max_iterations: 3 }).catch((e) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(422)
    expect(error.describe()).toBe('requirements: too short')
  })

  it('reports an unreachable backend clearly', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    const error = await api.health().catch((e) => e)
    expect(error.code).toBe('network_error')
  })
})

describe('RequirementComposer', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.endsWith('/api/v1/models')) return jsonResponse(MODELS)
        if (url.endsWith('/api/v1/workflows') && init?.method === 'POST')
          return jsonResponse({ workflow_id: 'wf_0123456789ab', status: 'pending', current_agent: 'planner', iteration_count: 0, message: 'ok' }, 202)
        throw new Error(`unexpected ${url}`)
      }),
    )
  })

  it('submits the requirement with the chosen model and navigates to the workflow', async () => {
    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/new']}>
        <Routes>
          <Route path="/new" element={<RequirementComposer />} />
          <Route path="/workflows/:id" element={<p>workflow page</p>} />
        </Routes>
      </MemoryRouter>,
    )
    const start = screen.getByRole('button', { name: 'Start workflow' })
    expect(start).toBeDisabled()

    await user.type(screen.getByLabelText('Software requirement'), 'Build a statistics module.')
    await screen.findByRole('option', { name: 'Scripted demo' })
    await user.selectOptions(screen.getByLabelText('Model'), 'scripted-demo')
    await user.clear(screen.getByLabelText('Correction rounds allowed'))
    await user.type(screen.getByLabelText('Correction rounds allowed'), '2')
    await user.click(start)

    await screen.findByText('workflow page')
    const post = vi.mocked(fetch).mock.calls.find(([, init]) => init?.method === 'POST')!
    expect(JSON.parse(post[1]!.body as string)).toEqual({
      requirements: 'Build a statistics module.',
      max_iterations: 2,
      model_preset: 'scripted-demo',
    })
  })
})

describe('RunLedger', () => {
  it('shows each iteration, the decision and the feedback loop', () => {
    render(<RunLedger detail={detail()} />)
    expect(screen.getByText('First attempt')).toBeInTheDocument()
    expect(screen.getByText('Correction 1')).toBeInTheDocument()
    expect(screen.getByText('Sent back to the Developer')).toBeInTheDocument()
    expect(screen.getByText('Feedback: 5 failing tests, 2 blocking findings')).toBeInTheDocument()
    expect(screen.getByText('Revising code from feedback (correction round 1)')).toBeInTheDocument()
    expect(screen.getByText('5 of 7 tests failed.')).toBeInTheDocument()
    // Tester and Reviewer of the correction round have not started yet.
    expect(screen.getAllByText('Waiting').length).toBeGreaterThanOrEqual(2)
  })
})

describe('WorkflowPage integration', () => {
  beforeEach(() => {
    FakeWebSocket.instances = []
    vi.stubGlobal('WebSocket', FakeWebSocket)
  })

  it('renders live state, refetches on stream events and loads tabs from the API', async () => {
    let current = detail()
    const fetchMock = vi.fn(async (url: string) => {
      if (url.endsWith('/api/v1/workflows/wf_0123456789ab')) return jsonResponse(current)
      if (url.endsWith('/tests'))
        return jsonResponse({
          workflow_id: 'wf_0123456789ab',
          status: current.status,
          latest: null,
          history: [
            {
              iteration: 0, status: 'failed', total: 2, passed: 1, failed: 1, errors: 0, skipped: 0, exit_code: 1,
              timed_out: false, duration_ms: 900, stdout: '1 failed, 1 passed', stderr: '', command: 'pytest', coverage_percent: 75,
              summary: '1 of 2 tests failed.', generated_by_tester: true,
              cases: [
                { name: 'test_mean', classname: 'tests.test_stats', status: 'passed', duration_ms: 2, message: null, details: null },
                { name: 'test_median', classname: 'tests.test_stats', status: 'failed', duration_ms: 3, message: 'assert 1 == 2', details: 'AssertionError: assert 1 == 2' },
              ],
            },
          ],
          test_cases: [],
          test_files: [],
          dispute_resolutions: [],
        })
      throw new Error(`unexpected ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    render(
      <MemoryRouter initialEntries={['/workflows/wf_0123456789ab']}>
        <Routes>
          <Route path="/workflows/:id" element={<WorkflowPage />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByRole('heading', { name: 'stats_toolkit' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cancel workflow' })).toBeInTheDocument()
    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1))
    expect(FakeWebSocket.instances[0].url).toContain('/api/v1/workflows/wf_0123456789ab/stream')
    await screen.findByText('Live updates')

    // A stream event triggers a refetch; the page reflects the new status.
    current = detail({ status: 'completed', active_agents: [], current_agent: null, termination_reason: 'Tests passed and code review approved.' })
    FakeWebSocket.instances[0].emit({
      type: 'event',
      event: { seq: 3, type: 'workflow.status', timestamp: current.created_at, agent: null, iteration: null, message: 'done', data: {} },
      status: { workflow_id: current.workflow_id, status: 'completed', current_agent: null, active_agents: [], iteration_count: 1, updated_at: current.updated_at },
    })
    await screen.findByText('Approved', {}, { timeout: 3000 })
    expect(screen.queryByRole('button', { name: 'Cancel workflow' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: 'Tests' }))
    expect(await screen.findByText('Some tests failed')).toBeInTheDocument()
    const failing = screen.getByText('test_median').closest('li')!
    expect(within(failing).getByText('AssertionError: assert 1 == 2')).toBeInTheDocument()
  })

  it('shows a clear message for an unknown workflow', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(jsonResponse({ error: { code: 'not_found', message: 'nope', details: {} } }, 404)),
    )
    render(
      <MemoryRouter initialEntries={['/workflows/wf_ffffffffffff']}>
        <Routes>
          <Route path="/workflows/:id" element={<WorkflowPage />} />
        </Routes>
      </MemoryRouter>,
    )
    expect(await screen.findByText('This workflow does not exist.')).toBeInTheDocument()
  })
})
