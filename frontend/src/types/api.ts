// Contracts mirrored from backend/app/schemas (api.py, workflow.py, agents.py).

export type WorkflowStatus = 'pending' | 'running' | 'completed' | 'failed' | 'error' | 'cancelled'
export type AgentName = 'planner' | 'developer' | 'tester' | 'reviewer'
export type AgentRunStatus = 'running' | 'succeeded' | 'failed'

export interface AgentRun {
  id: string
  agent: AgentName | 'orchestrator'
  iteration: number
  status: AgentRunStatus
  activity: string
  started_at: string
  finished_at: string | null
  duration_ms: number | null
  summary: string | null
  error: string | null
  model: string | null
  input_tokens: number
  output_tokens: number
}

export interface AgentStatusView {
  agent: AgentName
  status: 'idle' | AgentRunStatus
  activity: string | null
  runs: number
  total_duration_ms: number
  last_run: AgentRun | null
}

export interface TestSummary {
  status: string
  total: number
  passed: number
  failed: number
  coverage_percent: number | null
}

export type Outcome =
  | 'success'
  | 'test_failure'
  | 'review_failure'
  | 'test_and_review_failure'
  | 'execution_error'
  | 'agent_error'

export interface IterationRecord {
  iteration: number
  outcome: Outcome
  tests_status: string | null
  tests_passed: number
  tests_failed: number
  tests_total: number
  review_decision: string | null
  blocking_findings: number
  files_changed: string[]
  next_step: 'developer' | 'complete' | 'stop'
  feedback: string
  timestamp: string
}

export interface WorkflowEvent {
  seq: number
  type: string
  timestamp: string
  agent: string | null
  iteration: number | null
  message: string
  data: Record<string, unknown>
}

export interface WorkflowSummary {
  workflow_id: string
  title: string
  project_name: string | null
  status: WorkflowStatus
  iteration_count: number
  max_iterations: number
  model: string
  model_preset: string
  created_at: string
  updated_at: string
  completed_at: string | null
  duration_ms: number | null
  current_agent: AgentName | null
  tests: TestSummary | null
  review_decision: string | null
}

export interface FinalOutput {
  status: WorkflowStatus
  termination_reason: string | null
  project_name: string | null
  summary: string | null
  iterations: number
  correction_rounds: number
  files: string[]
  test_files: string[]
  tests: Record<string, unknown> | null
  review: { decision: string; summary: string; scores: Record<string, number>; findings: number } | null
  completed_at: string
}

export interface WorkflowDetail extends WorkflowSummary {
  requirements: string
  active_agents: AgentName[]
  agents: AgentStatusView[]
  agent_runs: AgentRun[]
  iterations: IterationRecord[]
  events: WorkflowEvent[]
  termination_reason: string | null
  error: string | null
  final_output: FinalOutput | null
  usage: { input_tokens: number; output_tokens: number }
  developer_notes: {
    iteration: number
    summary: string
    addressed_feedback: string[]
    rejected_changes: string[]
  } | null
}

export interface WorkflowCreateRequest {
  requirements: string
  max_iterations: number
  model_preset?: string
}

export interface WorkflowCreateResponse {
  workflow_id: string
  status: WorkflowStatus
  current_agent: string | null
  iteration_count: number
  message: string
}

export interface Requirement {
  id: string
  type: 'functional' | 'non_functional'
  description: string
  priority: 'high' | 'medium' | 'low'
}

export interface DevelopmentPlan {
  project_name: string
  summary: string
  requirements: Requirement[]
  tasks: { id: string; title: string; description: string; depends_on: string[]; files: string[] }[]
  technologies: { name: string; purpose: string }[]
  files: { path: string; purpose: string }[]
  entry_point: string
  testing_strategy: string
  assumptions: string[]
  risks: string[]
}

export interface PlanResponse {
  workflow_id: string
  status: WorkflowStatus
  plan: DevelopmentPlan | null
}

export interface FileView {
  path: string
  content: string
  language: string
  size: number
}

export interface RevisionView {
  index: number
  iteration: number
  author: string
  summary: string
  changed: string[]
  deleted: string[]
  timestamp: string
  files: FileView[]
}

export interface CodeResponse {
  workflow_id: string
  status: WorkflowStatus
  iteration: number
  files: FileView[]
  test_files: FileView[]
  revisions: RevisionView[]
}

export interface TestCaseResult {
  name: string
  classname: string
  status: 'passed' | 'failed' | 'error' | 'skipped'
  duration_ms: number
  message: string | null
  details: string | null
}

export interface TestReport {
  iteration: number
  status: 'passed' | 'failed' | 'execution_error' | 'infrastructure_error'
  total: number
  passed: number
  failed: number
  errors: number
  skipped: number
  exit_code: number | null
  timed_out: boolean
  duration_ms: number
  stdout: string
  stderr: string
  command: string
  coverage_percent: number | null
  cases: TestCaseResult[]
  summary: string
  generated_by_tester: boolean
}

export interface TestsResponse {
  workflow_id: string
  status: WorkflowStatus
  latest: TestReport | null
  history: TestReport[]
  test_cases: { name: string; kind: string; description: string; requirement_ids: string[] }[]
  test_files: FileView[]
  dispute_resolutions: { test_name: string; accepted: boolean; explanation: string }[]
}

export type Severity = 'critical' | 'high' | 'medium' | 'low' | 'info'

export interface ReviewFinding {
  severity: Severity
  category: string
  file: string
  line: number | null
  message: string
  suggestion: string
}

export interface ReviewReport {
  iteration: number
  decision: 'approved' | 'rejected'
  reviewer_decision: 'approved' | 'rejected'
  summary: string
  scores: Record<string, number>
  findings: ReviewFinding[]
  strengths: string[]
  requirement_coverage: { requirement_id: string; status: 'met' | 'partial' | 'missing'; note: string }[]
  policy_notes: string[]
}

export interface ReviewResponse {
  workflow_id: string
  status: WorkflowStatus
  latest: ReviewReport | null
  history: ReviewReport[]
}

export interface ModelPreset {
  id: string
  label: string
  provider: string
  model: string
  effort: string
  description: string
}

export interface ModelsResponse {
  default: string
  presets: ModelPreset[]
}

export interface StatsResponse {
  total: number
  by_status: Record<WorkflowStatus, number>
  active: number
  success_rate: number | null
  avg_iterations: number | null
  tokens: { input_tokens: number; output_tokens: number }
  agents: { agent: AgentName; runs: number; failures: number; avg_duration_ms: number | null; running: number }[]
}

export interface HealthResponse {
  status: 'ok' | 'degraded'
  version: string
  environment: string
  llm: {
    providers: string[]
    default_preset: string
    anthropic_credentials_detected: boolean
    scripted_enabled: boolean
  }
  sandbox: { type: string; controls?: string[]; timeout_seconds?: number; memory_mb?: number }
  workflows: { active: number; total: number }
}

export interface StreamStatus {
  workflow_id: string
  status: WorkflowStatus
  current_agent: AgentName | null
  active_agents: AgentName[]
  iteration_count: number
  updated_at: string
}

export type StreamMessage =
  | { type: 'snapshot'; status: StreamStatus; last_seq: number }
  | { type: 'event'; event: WorkflowEvent; status: StreamStatus }
  | { type: 'state'; status: StreamStatus }
  | { type: 'ping' }

export const TERMINAL_STATUSES: WorkflowStatus[] = ['completed', 'failed', 'error', 'cancelled']

export function isTerminal(status: WorkflowStatus | undefined): boolean {
  return status !== undefined && TERMINAL_STATUSES.includes(status)
}
