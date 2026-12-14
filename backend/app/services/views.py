"""Map internal workflow records onto API response models."""

from __future__ import annotations

from app.execution.files import language_for
from app.schemas.api import (
    AgentStats,
    AgentStatusView,
    CodeResponse,
    FileView,
    PlanResponse,
    ReviewResponse,
    RevisionView,
    StatsResponse,
    TestsResponse,
    TestSummary,
    TokenTotals,
    WorkflowDetail,
    WorkflowSummary,
)
from app.schemas.workflow import (
    AGENT_NAMES,
    IterationRecord,
    ReviewReport,
    TestReport,
    WorkflowStatus,
)
from app.services.workflow_manager import WorkflowRecord


def _files(files: dict[str, str]) -> list[FileView]:
    return [
        FileView(path=p, content=c, language=language_for(p), size=len(c.encode("utf-8")))
        for p, c in sorted(files.items())
    ]


def _title(requirements: str) -> str:
    first = requirements.strip().splitlines()[0] if requirements.strip() else ""
    return first if len(first) <= 90 else first[:87] + "..."


def summary(record: WorkflowRecord) -> WorkflowSummary:
    state = record.state
    tests = state.get("test_results")
    review = state.get("review_feedback")
    plan = state.get("development_plan") or {}
    active = record.active_agents
    duration = None
    if record.started_at:
        end = record.completed_at or record.updated_at
        duration = int((end - record.started_at).total_seconds() * 1000)
    return WorkflowSummary(
        workflow_id=record.id,
        title=_title(record.requirements),
        project_name=plan.get("project_name"),
        status=record.status,
        iteration_count=record.iteration_count,
        max_iterations=record.max_iterations,
        model=record.preset.model,
        model_preset=record.preset.label,
        created_at=record.created_at,
        updated_at=record.updated_at,
        completed_at=record.completed_at,
        duration_ms=duration,
        current_agent=active[0] if active else None,
        tests=TestSummary(
            status=tests["status"],
            total=tests.get("total", 0),
            passed=tests.get("passed", 0),
            failed=tests.get("failed", 0) + tests.get("errors", 0),
            coverage_percent=tests.get("coverage_percent"),
        )
        if tests
        else None,
        review_decision=review.get("decision") if review else None,
    )


def _agent_views(record: WorkflowRecord) -> list[AgentStatusView]:
    views = []
    for agent in AGENT_NAMES:
        runs = [r for r in record.agent_runs if r.agent == agent]
        last = runs[-1] if runs else None
        views.append(
            AgentStatusView(
                agent=agent,
                status=last.status if last else "idle",
                activity=last.activity if last else None,
                runs=len(runs),
                total_duration_ms=sum(r.duration_ms or 0 for r in runs),
                last_run=last,
            )
        )
    return views


def detail(record: WorkflowRecord) -> WorkflowDetail:
    base = summary(record)
    state = record.state
    usage = TokenTotals(
        input_tokens=sum(r.input_tokens for r in record.agent_runs),
        output_tokens=sum(r.output_tokens for r in record.agent_runs),
    )
    return WorkflowDetail(
        **base.model_dump(),
        requirements=record.requirements,
        active_agents=record.active_agents,
        agents=_agent_views(record),
        agent_runs=record.agent_runs,
        iterations=[IterationRecord.model_validate(i) for i in state.get("iterations", [])],
        events=record.events[-300:],
        termination_reason=state.get("termination_reason"),
        error=record.error,
        final_output=state.get("final_output"),
        usage=usage,
        developer_notes=state.get("developer_notes"),
    )


def plan(record: WorkflowRecord) -> PlanResponse:
    return PlanResponse(workflow_id=record.id, status=record.status, plan=record.state.get("development_plan"))


def code(record: WorkflowRecord) -> CodeResponse:
    state = record.state
    revisions = [
        RevisionView(
            index=i,
            iteration=r["iteration"],
            author=r["author"],
            summary=r["summary"],
            changed=r["changed"],
            deleted=r.get("deleted", []),
            timestamp=r["timestamp"],
            files=_files(r["files"]),
        )
        for i, r in enumerate(state.get("revisions", []))
    ]
    return CodeResponse(
        workflow_id=record.id,
        status=record.status,
        iteration=record.iteration_count,
        files=_files(state.get("generated_code", {})),
        test_files=_files((state.get("test_cases") or {}).get("files", {})),
        revisions=revisions,
    )


def tests(record: WorkflowRecord) -> TestsResponse:
    state = record.state
    test_cases = state.get("test_cases") or {}
    latest = state.get("test_results")
    return TestsResponse(
        workflow_id=record.id,
        status=record.status,
        latest=TestReport.model_validate(latest) if latest else None,
        history=[TestReport.model_validate(t) for t in state.get("test_history", [])],
        test_cases=test_cases.get("cases", []),
        test_files=_files(test_cases.get("files", {})),
        dispute_resolutions=test_cases.get("resolutions", []),
    )


def review(record: WorkflowRecord) -> ReviewResponse:
    state = record.state
    latest = state.get("review_feedback")
    return ReviewResponse(
        workflow_id=record.id,
        status=record.status,
        latest=ReviewReport.model_validate(latest) if latest else None,
        history=[ReviewReport.model_validate(r) for r in state.get("review_history", [])],
    )


def stats(records: list[WorkflowRecord]) -> StatsResponse:
    by_status = {s.value: 0 for s in WorkflowStatus}
    for r in records:
        by_status[r.status.value] += 1
    finished = [r for r in records if r.status in (WorkflowStatus.COMPLETED, WorkflowStatus.FAILED)]
    success_rate = (
        round(100 * by_status["completed"] / len(finished), 1) if finished else None
    )
    iterations = [len(r.state.get("iterations", [])) for r in records if r.status.terminal and r.state.get("iterations")]
    agents = []
    for agent in AGENT_NAMES:
        runs = [run for r in records for run in r.agent_runs if run.agent == agent]
        durations = [run.duration_ms for run in runs if run.duration_ms is not None]
        agents.append(
            AgentStats(
                agent=agent,
                runs=len(runs),
                failures=sum(run.status == "failed" for run in runs),
                avg_duration_ms=int(sum(durations) / len(durations)) if durations else None,
                running=sum(run.status == "running" for run in runs),
            )
        )
    return StatsResponse(
        total=len(records),
        by_status=by_status,
        active=by_status["pending"] + by_status["running"],
        success_rate=success_rate,
        avg_iterations=round(sum(iterations) / len(iterations), 2) if iterations else None,
        tokens=TokenTotals(
            input_tokens=sum(run.input_tokens for r in records for run in r.agent_runs),
            output_tokens=sum(run.output_tokens for r in records for run in r.agent_runs),
        ),
        agents=agents,
    )
