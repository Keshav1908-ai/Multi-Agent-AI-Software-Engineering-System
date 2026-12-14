"""Domain records stored in workflow state and returned by the API."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class WorkflowStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"  # tests passed and reviewer approved
    FAILED = "failed"  # iteration limit reached without approval
    ERROR = "error"  # agent / LLM / sandbox infrastructure failure
    CANCELLED = "cancelled"

    @property
    def terminal(self) -> bool:
        return self not in (WorkflowStatus.PENDING, WorkflowStatus.RUNNING)


AgentName = Literal["planner", "developer", "tester", "reviewer", "orchestrator"]
AGENT_NAMES: tuple[str, ...] = ("planner", "developer", "tester", "reviewer")


class AgentRun(BaseModel):
    id: str
    agent: AgentName
    iteration: int
    status: Literal["running", "succeeded", "failed"]
    activity: str
    started_at: datetime
    finished_at: datetime | None = None
    duration_ms: int | None = None
    summary: str | None = None
    error: str | None = None
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0


class TestCaseResult(BaseModel):
    __test__ = False  # not a pytest test class

    name: str
    classname: str = ""
    status: Literal["passed", "failed", "error", "skipped"]
    duration_ms: float = 0.0
    message: str | None = None
    details: str | None = None


TestRunStatus = Literal["passed", "failed", "execution_error", "infrastructure_error"]


class TestReport(BaseModel):
    __test__ = False  # not a pytest test class

    iteration: int
    status: TestRunStatus
    total: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0
    exit_code: int | None = None
    timed_out: bool = False
    duration_ms: int = 0
    stdout: str = ""
    stderr: str = ""
    command: str = ""
    coverage_percent: float | None = None
    cases: list[TestCaseResult] = Field(default_factory=list)
    summary: str = ""
    generated_by_tester: bool = True

    @property
    def succeeded(self) -> bool:
        return self.status == "passed" and self.total > 0 and self.failed == 0 and self.errors == 0


class ReviewReport(BaseModel):
    iteration: int
    decision: Literal["approved", "rejected"]
    reviewer_decision: Literal["approved", "rejected"]
    summary: str
    scores: dict[str, int]
    findings: list[dict[str, Any]]
    strengths: list[str]
    requirement_coverage: list[dict[str, Any]]
    policy_notes: list[str] = Field(default_factory=list)


Outcome = Literal[
    "success",
    "test_failure",
    "review_failure",
    "test_and_review_failure",
    "execution_error",
    "agent_error",
]


class IterationRecord(BaseModel):
    iteration: int
    outcome: Outcome
    tests_status: str | None = None
    tests_passed: int = 0
    tests_failed: int = 0
    tests_total: int = 0
    review_decision: str | None = None
    blocking_findings: int = 0
    files_changed: list[str] = Field(default_factory=list)
    next_step: Literal["developer", "complete", "stop"]
    feedback: str = ""
    timestamp: datetime = Field(default_factory=utcnow)


class CodeRevision(BaseModel):
    iteration: int
    author: Literal["developer", "tester"]
    summary: str
    files: dict[str, str]
    changed: list[str]
    deleted: list[str] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=utcnow)


class WorkflowEvent(BaseModel):
    seq: int
    type: str
    timestamp: datetime = Field(default_factory=utcnow)
    agent: str | None = None
    iteration: int | None = None
    message: str
    data: dict[str, Any] = Field(default_factory=dict)
