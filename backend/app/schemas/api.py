"""Request and response contracts of the REST API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.workflow import (
    AgentRun,
    IterationRecord,
    ReviewReport,
    TestReport,
    WorkflowEvent,
    WorkflowStatus,
)


class WorkflowCreateRequest(BaseModel):
    requirements: str = Field(
        min_length=10,
        description="Natural-language software requirements.",
        examples=["Build a library for parsing and validating ISO-8601 durations."],
    )
    max_iterations: int = Field(
        default=3, ge=0, le=10, description="Maximum correction rounds after the first attempt."
    )
    model_preset: str | None = Field(default=None, description="Id from GET /api/v1/models.")


class WorkflowCreateResponse(BaseModel):
    workflow_id: str
    status: WorkflowStatus
    current_agent: str | None
    iteration_count: int
    message: str


class AgentStatusView(BaseModel):
    agent: str
    status: Literal["idle", "running", "succeeded", "failed"]
    activity: str | None = None
    runs: int = 0
    total_duration_ms: int = 0
    last_run: AgentRun | None = None


class TestSummary(BaseModel):
    __test__ = False

    status: str
    total: int
    passed: int
    failed: int
    coverage_percent: float | None = None


class WorkflowSummary(BaseModel):
    workflow_id: str
    title: str
    project_name: str | None
    status: WorkflowStatus
    iteration_count: int
    max_iterations: int
    model: str
    model_preset: str
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    duration_ms: int | None
    current_agent: str | None
    tests: TestSummary | None
    review_decision: str | None


class TokenTotals(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0


class WorkflowDetail(WorkflowSummary):
    requirements: str
    active_agents: list[str]
    agents: list[AgentStatusView]
    agent_runs: list[AgentRun]
    iterations: list[IterationRecord]
    events: list[WorkflowEvent]
    termination_reason: str | None
    error: str | None
    final_output: dict[str, Any] | None
    usage: TokenTotals
    developer_notes: dict[str, Any] | None


class PlanResponse(BaseModel):
    workflow_id: str
    status: WorkflowStatus
    plan: dict[str, Any] | None


class FileView(BaseModel):
    path: str
    content: str
    language: str
    size: int


class RevisionView(BaseModel):
    index: int
    iteration: int
    author: str
    summary: str
    changed: list[str]
    deleted: list[str]
    timestamp: datetime
    files: list[FileView]


class CodeResponse(BaseModel):
    workflow_id: str
    status: WorkflowStatus
    iteration: int
    files: list[FileView]
    test_files: list[FileView]
    revisions: list[RevisionView]


class TestsResponse(BaseModel):
    __test__ = False

    workflow_id: str
    status: WorkflowStatus
    latest: TestReport | None
    history: list[TestReport]
    test_cases: list[dict[str, Any]]
    test_files: list[FileView]
    dispute_resolutions: list[dict[str, Any]]


class ReviewResponse(BaseModel):
    workflow_id: str
    status: WorkflowStatus
    latest: ReviewReport | None
    history: list[ReviewReport]


class ModelPresetView(BaseModel):
    id: str
    label: str
    provider: str
    model: str
    effort: str
    description: str


class ModelsResponse(BaseModel):
    default: str
    presets: list[ModelPresetView]


class AgentStats(BaseModel):
    agent: str
    runs: int
    failures: int
    avg_duration_ms: int | None
    running: int


class StatsResponse(BaseModel):
    total: int
    by_status: dict[str, int]
    active: int
    success_rate: float | None
    avg_iterations: float | None
    tokens: TokenTotals
    agents: list[AgentStats]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    environment: str
    llm: dict[str, Any]
    sandbox: dict[str, Any]
    workflows: dict[str, int]
