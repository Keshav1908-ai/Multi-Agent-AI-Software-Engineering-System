import type { AgentRun, WorkflowDetail } from '../types/api'

const T0 = '2026-12-14T10:00:00Z'

export function run(agent: AgentRun['agent'], iteration: number, overrides: Partial<AgentRun> = {}): AgentRun {
  return {
    id: `${agent}-${iteration}`,
    agent,
    iteration,
    status: 'succeeded',
    activity: `${agent} activity`,
    started_at: T0,
    finished_at: T0,
    duration_ms: 1200,
    summary: `${agent} summary ${iteration}`,
    error: null,
    model: 'claude-opus-5-5',
    input_tokens: 100,
    output_tokens: 50,
    ...overrides,
  }
}

export function detail(overrides: Partial<WorkflowDetail> = {}): WorkflowDetail {
  const agent_runs = [
    run('planner', 0, { summary: '4 requirements, 2 tasks, 1 file planned' }),
    run('developer', 0),
    run('tester', 0, { summary: '5 of 7 tests failed.' }),
    run('reviewer', 0, { summary: 'Rejected with 3 findings' }),
    run('developer', 1, { status: 'running', activity: 'Revising code from feedback (correction round 1)', finished_at: null, duration_ms: null, summary: null }),
  ]
  return {
    workflow_id: 'wf_0123456789ab',
    title: 'Build a statistics module',
    project_name: 'stats_toolkit',
    status: 'running',
    iteration_count: 1,
    max_iterations: 3,
    model: 'claude-opus-5-5',
    model_preset: 'Claude Opus 5.5 · high effort',
    created_at: T0,
    updated_at: T0,
    completed_at: null,
    duration_ms: null,
    current_agent: 'developer',
    tests: { status: 'failed', total: 7, passed: 2, failed: 5, coverage_percent: 80 },
    review_decision: 'rejected',
    requirements: 'Build a statistics module with mean, median and mode.',
    active_agents: ['developer'],
    agents: [
      { agent: 'planner', status: 'succeeded', activity: 'plan', runs: 1, total_duration_ms: 1200, last_run: agent_runs[0] },
      { agent: 'developer', status: 'running', activity: 'Revising code', runs: 2, total_duration_ms: 1200, last_run: agent_runs[4] },
      { agent: 'tester', status: 'succeeded', activity: 'tests', runs: 1, total_duration_ms: 1200, last_run: agent_runs[2] },
      { agent: 'reviewer', status: 'succeeded', activity: 'review', runs: 1, total_duration_ms: 1200, last_run: agent_runs[3] },
    ],
    agent_runs,
    iterations: [
      {
        iteration: 0,
        outcome: 'test_and_review_failure',
        tests_status: 'failed',
        tests_passed: 2,
        tests_failed: 5,
        tests_total: 7,
        review_decision: 'rejected',
        blocking_findings: 2,
        files_changed: ['stats_toolkit.py'],
        next_step: 'developer',
        feedback: '### Failing tests',
        timestamp: T0,
      },
    ],
    events: [
      { seq: 1, type: 'workflow.created', timestamp: T0, agent: null, iteration: null, message: 'Software development workflow initialized.', data: {} },
      { seq: 2, type: 'decision', timestamp: T0, agent: 'orchestrator', iteration: 0, message: 'Returning feedback to the Developer.', data: {} },
    ],
    termination_reason: null,
    error: null,
    final_output: null,
    usage: { input_tokens: 500, output_tokens: 250 },
    developer_notes: null,
    ...overrides,
  }
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

/** Minimal WebSocket stand-in that tests can drive. */
export class FakeWebSocket {
  static instances: FakeWebSocket[] = []
  url: string
  onopen: (() => void) | null = null
  onmessage: ((msg: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  closed = false

  constructor(url: string) {
    this.url = url
    FakeWebSocket.instances.push(this)
    queueMicrotask(() => this.onopen?.())
  }

  emit(data: unknown) {
    this.onmessage?.({ data: JSON.stringify(data) })
  }

  close() {
    this.closed = true
  }
}
