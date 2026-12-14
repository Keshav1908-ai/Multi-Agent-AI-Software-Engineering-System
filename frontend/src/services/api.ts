import type {
  CodeResponse,
  HealthResponse,
  ModelsResponse,
  PlanResponse,
  ReviewResponse,
  StatsResponse,
  TestsResponse,
  WorkflowCreateRequest,
  WorkflowCreateResponse,
  WorkflowDetail,
  WorkflowSummary,
} from '../types/api'

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: Record<string, unknown>

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }

  /** Human-readable explanation, including field errors from validation responses. */
  describe(): string {
    const errors = this.details.errors as { loc: (string | number)[]; msg: string }[] | undefined
    if (errors?.length) {
      return errors.map((e) => `${e.loc.filter((l) => l !== 'body').join('.')}: ${e.msg}`).join('; ')
    }
    return this.message
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${BASE}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    })
  } catch {
    throw new ApiError(0, 'network_error', 'The backend could not be reached. Check that it is running.')
  }
  if (!response.ok) {
    let body: { error?: { code?: string; message?: string; details?: Record<string, unknown> } } = {}
    try {
      body = await response.json()
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(
      response.status,
      body.error?.code ?? 'http_error',
      body.error?.message ?? `Request failed with status ${response.status}.`,
      body.error?.details ?? {},
    )
  }
  return (await response.json()) as T
}

export const api = {
  health: () => request<HealthResponse>('/api/v1/health'),
  models: () => request<ModelsResponse>('/api/v1/models'),
  stats: () => request<StatsResponse>('/api/v1/stats'),
  listWorkflows: (limit = 50) => request<WorkflowSummary[]>(`/api/v1/workflows?limit=${limit}`),
  createWorkflow: (body: WorkflowCreateRequest) =>
    request<WorkflowCreateResponse>('/api/v1/workflows', { method: 'POST', body: JSON.stringify(body) }),
  workflow: (id: string) => request<WorkflowDetail>(`/api/v1/workflows/${encodeURIComponent(id)}`),
  cancel: (id: string) =>
    request<WorkflowDetail>(`/api/v1/workflows/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
  plan: (id: string) => request<PlanResponse>(`/api/v1/workflows/${encodeURIComponent(id)}/plan`),
  code: (id: string) => request<CodeResponse>(`/api/v1/workflows/${encodeURIComponent(id)}/code`),
  tests: (id: string) => request<TestsResponse>(`/api/v1/workflows/${encodeURIComponent(id)}/tests`),
  review: (id: string) => request<ReviewResponse>(`/api/v1/workflows/${encodeURIComponent(id)}/review`),
  downloadUrl: (id: string) => `${BASE}/api/v1/workflows/${encodeURIComponent(id)}/download`,
  streamUrl: (id: string) => {
    const base = BASE || window.location.origin
    const url = new URL(`${base}/api/v1/workflows/${encodeURIComponent(id)}/stream`)
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
    return url.toString()
  },
}
