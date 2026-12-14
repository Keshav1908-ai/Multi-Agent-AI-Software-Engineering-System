"""LangGraph node implementations.

Each node adapts one agent to the shared state: it reads what the agent needs,
reports progress, runs the agent and returns a partial state update. Agent
failures are recorded in ``errors`` (marked fatal) instead of raising, so the
graph can route to ``finalize`` and persist a coherent final state.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from langchain_core.runnables import RunnableConfig

from app.agents.base import truncate
from app.agents.developer import DeveloperAgent
from app.agents.planner import PlannerAgent
from app.agents.reviewer import ReviewerAgent
from app.agents.tester import TesterAgent
from app.config.settings import ModelPreset
from app.core.errors import AgentError
from app.graph.reporting import get_reporter
from app.graph.state import WorkflowState
from app.schemas.workflow import CodeRevision, IterationRecord, TestReport, utcnow

logger = logging.getLogger(__name__)

FEEDBACK_SEVERITIES = ("critical", "high", "medium")


@dataclass
class Agents:
    planner: PlannerAgent
    developer: DeveloperAgent
    tester: TesterAgent
    reviewer: ReviewerAgent


def _count(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _preset(state: WorkflowState) -> ModelPreset:
    return ModelPreset(**state["model_preset"])


def _fatal(agent: str, iteration: int, exc: AgentError) -> dict[str, Any]:
    return {
        "agent": agent,
        "iteration": iteration,
        "kind": exc.kind,
        "message": exc.message,
        "fatal": True,
        "timestamp": utcnow().isoformat(),
    }


def has_fatal_error(state: WorkflowState, iteration: int | None = None) -> bool:
    return any(
        e.get("fatal") and (iteration is None or e.get("iteration") == iteration)
        for e in state.get("errors", [])
    )


class WorkflowNodes:
    def __init__(self, agents: Agents):
        self.agents = agents

    # ------------------------------------------------------------------ planner
    async def planner(self, state: WorkflowState, config: RunnableConfig) -> dict:
        rep = get_reporter(config)
        run = await rep.agent_started("planner", 0, "Analysing requirements and planning tasks")
        try:
            call = await self.agents.planner.run(state["user_requirements"], _preset(state))
        except AgentError as exc:
            await rep.agent_finished(run, error=exc.message)
            return {"errors": [_fatal("planner", 0, exc)]}
        plan = call.output
        await rep.agent_finished(
            run,
            summary=(
                f"{_count(len(plan.requirements), 'requirement')}, {_count(len(plan.tasks), 'task')}, "
                f"{_count(len(plan.files), 'file')} planned"
            ),
            model=call.model,
            usage=call.usage.as_dict(),
        )
        return {"development_plan": plan.model_dump()}

    # ---------------------------------------------------------------- developer
    async def developer(self, state: WorkflowState, config: RunnableConfig) -> dict:
        rep = get_reporter(config)
        iteration = state.get("iteration_count", 0)
        correcting = iteration > 0
        activity = (
            f"Revising code from feedback (correction round {iteration})"
            if correcting
            else "Generating project source code"
        )
        run = await rep.agent_started("developer", iteration, activity)
        try:
            result = await self.agents.developer.run(
                requirements=state["user_requirements"],
                plan=state.get("development_plan") or {},
                files=state.get("generated_code", {}),
                test_files=(state.get("test_cases") or {}).get("files", {}),
                feedback=state.get("feedback") if correcting else None,
                iteration=iteration,
                history=state.get("iterations", []),
                preset=_preset(state),
            )
        except AgentError as exc:
            await rep.agent_finished(run, error=exc.message)
            return {"errors": [_fatal("developer", iteration, exc)]}

        output = result.call.output
        revision = CodeRevision(
            iteration=iteration,
            author="developer",
            summary=output.summary,
            files=result.files,
            changed=result.changed,
            deleted=result.deleted,
        )
        summary = f"{_count(len(result.changed), 'file')} written"
        if result.deleted:
            summary += f", {_count(len(result.deleted), 'file')} deleted"
        if result.rejected:
            summary += f", {_count(len(result.rejected), 'change')} rejected"
        await rep.agent_finished(
            run, summary=summary, model=result.call.model, usage=result.call.usage.as_dict()
        )
        if result.rejected:
            await rep.emit(
                "developer.rejected_changes",
                "Some file changes were rejected by path policy.",
                agent="developer",
                iteration=iteration,
                data={"rejected": result.rejected},
            )
        return {
            "generated_code": result.files,
            "revisions": [revision.model_dump(mode="json")],
            "test_disputes": [d.model_dump() for d in output.test_disputes],
            "developer_notes": {
                "iteration": iteration,
                "summary": output.summary,
                "addressed_feedback": output.addressed_feedback,
                "rejected_changes": result.rejected,
            },
        }

    # ------------------------------------------------------------------- tester
    async def tester(self, state: WorkflowState, config: RunnableConfig) -> dict:
        rep = get_reporter(config)
        iteration = state.get("iteration_count", 0)
        existing = state.get("test_cases") or {}
        disputes = state.get("test_disputes", [])
        regenerate = not existing.get("files") or bool(disputes)
        activity = "Writing test suite" if regenerate else "Re-running test suite against revised code"
        run = await rep.agent_started("tester", iteration, activity)
        try:
            if regenerate:
                await rep.agent_progress(run, activity)
            result = await self.agents.tester.run(
                requirements=state["user_requirements"],
                plan=state.get("development_plan") or {},
                code_files=state.get("generated_code", {}),
                existing_tests=existing.get("files", {}),
                existing_cases=existing.get("cases", []),
                disputes=disputes,
                iteration=iteration,
                preset=_preset(state),
            )
        except AgentError as exc:
            await rep.agent_finished(run, error=exc.message)
            return {"errors": [_fatal("tester", iteration, exc)]}

        report = result.report
        await rep.agent_finished(
            run,
            summary=report.summary,
            model=result.call.model if result.call else None,
            usage=result.call.usage.as_dict() if result.call else None,
        )
        await rep.emit(
            "tests.completed",
            report.summary,
            agent="tester",
            iteration=iteration,
            data={
                "status": report.status,
                "total": report.total,
                "passed": report.passed,
                "failed": report.failed + report.errors,
                "duration_ms": report.duration_ms,
            },
        )
        return {
            "test_cases": {
                "files": result.test_files,
                "cases": result.test_cases,
                "resolutions": result.resolutions,
                "rejected": result.rejected,
            },
            "test_results": report.model_dump(mode="json"),
            "test_history": [report.model_dump(mode="json")],
        }

    # ----------------------------------------------------------------- reviewer
    async def reviewer(self, state: WorkflowState, config: RunnableConfig) -> dict:
        rep = get_reporter(config)
        iteration = state.get("iteration_count", 0)
        run = await rep.agent_started("reviewer", iteration, "Reviewing code quality, security and requirement coverage")
        try:
            report, call = await self.agents.reviewer.run(
                requirements=state["user_requirements"],
                plan=state.get("development_plan") or {},
                code_files=state.get("generated_code", {}),
                previous=state.get("review_feedback"),
                iteration=iteration,
                preset=_preset(state),
            )
        except AgentError as exc:
            await rep.agent_finished(run, error=exc.message)
            return {"errors": [_fatal("reviewer", iteration, exc)]}
        await rep.agent_finished(
            run,
            summary=f"{report.decision.capitalize()} with {_count(len(report.findings), 'finding')}",
            model=call.model,
            usage=call.usage.as_dict(),
        )
        data = report.model_dump(mode="json")
        return {"review_feedback": data, "review_history": [data]}

    # ----------------------------------------------------------------- decision
    async def decide(self, state: WorkflowState, config: RunnableConfig) -> dict:
        rep = get_reporter(config)
        iteration = state.get("iteration_count", 0)
        max_iterations = state.get("max_iterations", 0)

        if has_fatal_error(state, iteration):
            errors = [e for e in state.get("errors", []) if e.get("iteration") == iteration and e.get("fatal")]
            reason = "; ".join(f"{e['agent']}: {e['message']}" for e in errors)
            record = IterationRecord(iteration=iteration, outcome="agent_error", next_step="stop", feedback=reason)
            await rep.emit("decision", f"Stopping: agent failure ({reason})", agent="orchestrator", iteration=iteration)
            return {
                "iterations": [record.model_dump(mode="json")],
                "next_step": "stop",
                "workflow_status": "error",
                "termination_reason": f"Agent failure: {reason}",
            }

        tests = TestReport.model_validate(state["test_results"])
        review = state["review_feedback"] or {}
        blocking = [f for f in review.get("findings", []) if f.get("severity") in ("critical", "high")]
        changed = next(
            (r["changed"] for r in reversed(state.get("revisions", [])) if r["iteration"] == iteration), []
        )
        base = dict(
            iteration=iteration,
            tests_status=tests.status,
            tests_passed=tests.passed,
            tests_failed=tests.failed + tests.errors,
            tests_total=tests.total,
            review_decision=review.get("decision"),
            blocking_findings=len(blocking),
            files_changed=changed,
        )

        if tests.status == "infrastructure_error":
            record = IterationRecord(**base, outcome="execution_error", next_step="stop", feedback=tests.summary)
            await rep.emit("decision", f"Stopping: {tests.summary}", agent="orchestrator", iteration=iteration)
            return {
                "iterations": [record.model_dump(mode="json")],
                "next_step": "stop",
                "workflow_status": "error",
                "termination_reason": tests.summary,
            }

        tests_ok = tests.succeeded
        review_ok = review.get("decision") == "approved"
        if tests_ok and review_ok:
            outcome = "success"
        elif tests.status == "execution_error":
            outcome = "execution_error"
        elif not tests_ok and not review_ok:
            outcome = "test_and_review_failure"
        elif not tests_ok:
            outcome = "test_failure"
        else:
            outcome = "review_failure"

        if outcome == "success":
            record = IterationRecord(**base, outcome=outcome, next_step="complete")
            await rep.emit(
                "decision",
                f"Approved: {tests.passed}/{tests.total} tests passed and the reviewer approved.",
                agent="orchestrator",
                iteration=iteration,
            )
            return {
                "iterations": [record.model_dump(mode="json")],
                "next_step": "complete",
                "workflow_status": "completed",
                "termination_reason": "Tests passed and code review approved.",
            }

        feedback = build_feedback(state, tests, review)
        if iteration >= max_iterations:
            reason = (
                f"Maximum correction iterations ({max_iterations}) reached without approval "
                f"(last outcome: {outcome.replace('_', ' ')})."
            )
            record = IterationRecord(**base, outcome=outcome, next_step="stop", feedback=feedback)
            await rep.emit("decision", reason, agent="orchestrator", iteration=iteration)
            return {
                "iterations": [record.model_dump(mode="json")],
                "next_step": "stop",
                "workflow_status": "failed",
                "termination_reason": reason,
            }

        record = IterationRecord(**base, outcome=outcome, next_step="developer", feedback=feedback)
        await rep.emit(
            "decision",
            f"{outcome.replace('_', ' ').capitalize()}: returning feedback to the Developer "
            f"(correction round {iteration + 1} of {max_iterations}).",
            agent="orchestrator",
            iteration=iteration,
            data={"outcome": outcome},
        )
        return {
            "iterations": [record.model_dump(mode="json")],
            "next_step": "developer",
            "iteration_count": iteration + 1,
            "feedback": feedback,
        }

    # ----------------------------------------------------------------- finalize
    async def finalize(self, state: WorkflowState, config: RunnableConfig) -> dict:
        rep = get_reporter(config)
        status = state.get("workflow_status", "running")
        reason = state.get("termination_reason")
        if has_fatal_error(state) and status not in ("failed", "completed"):
            status = "error"
            if not reason:
                err = next(e for e in state["errors"] if e.get("fatal"))
                reason = f"Agent failure: {err['agent']}: {err['message']}"
        if status == "running":
            status = "error"
            reason = reason or "Workflow ended unexpectedly."

        plan = state.get("development_plan") or {}
        tests = state.get("test_results") or {}
        review = state.get("review_feedback") or {}
        final_output = {
            "status": status,
            "termination_reason": reason,
            "project_name": plan.get("project_name"),
            "summary": plan.get("summary"),
            "iterations": len(state.get("iterations", [])),
            "correction_rounds": state.get("iteration_count", 0),
            "files": sorted(state.get("generated_code", {})),
            "test_files": sorted((state.get("test_cases") or {}).get("files", {})),
            "tests": {
                k: tests.get(k)
                for k in ("status", "total", "passed", "failed", "errors", "coverage_percent", "summary")
            }
            if tests
            else None,
            "review": {
                "decision": review.get("decision"),
                "summary": review.get("summary"),
                "scores": review.get("scores"),
                "findings": len(review.get("findings", [])),
            }
            if review
            else None,
            "completed_at": utcnow().isoformat(),
        }
        await rep.emit(
            "workflow.finished",
            reason or status,
            agent="orchestrator",
            data={"status": status},
        )
        return {"workflow_status": status, "termination_reason": reason, "final_output": final_output}

    # ------------------------------------------------------------------ routing
    @staticmethod
    def route_after_planner(state: WorkflowState) -> str:
        return "finalize" if has_fatal_error(state) else "developer"

    @staticmethod
    def route_after_developer(state: WorkflowState) -> list[str] | str:
        if has_fatal_error(state, state.get("iteration_count", 0)):
            return "finalize"
        return ["tester", "reviewer"]

    @staticmethod
    def route_after_decision(state: WorkflowState) -> str:
        return "developer" if state.get("next_step") == "developer" else "finalize"


def build_feedback(state: WorkflowState, tests: TestReport, review: dict) -> str:
    """Consolidate test failures and review findings into Developer feedback."""
    sections: list[str] = []
    if tests.status == "execution_error":
        sections.append(
            "### Test execution error\n"
            f"{tests.summary}\n\nstdout (tail):\n{truncate(tests.stdout, 4000)}\n\n"
            f"stderr (tail):\n{truncate(tests.stderr, 3000)}"
        )
    elif not tests.succeeded:
        failing = [c for c in tests.cases if c.status in ("failed", "error")]
        lines = [f"### Failing tests ({len(failing)} of {tests.total})"]
        for case in failing[:15]:
            detail = truncate(case.details or case.message or "", 1500)
            lines.append(f"- {case.classname}::{case.name} [{case.status}]\n{detail}")
        if len(failing) > 15:
            lines.append(f"... and {len(failing) - 15} more failing tests.")
        sections.append("\n".join(lines))
    else:
        sections.append(f"### Tests\nAll {tests.total} tests passed. Keep them passing.")

    resolutions = (state.get("test_cases") or {}).get("resolutions", [])
    if resolutions:
        sections.append(
            "### Tester's response to your test disputes\n"
            + "\n".join(
                f"- {r['test_name']}: {'accepted' if r['accepted'] else 'rejected'} - {r['explanation']}"
                for r in resolutions
            )
        )

    if review:
        findings = [f for f in review.get("findings", []) if f.get("severity") in FEEDBACK_SEVERITIES]
        header = f"### Code review: {review.get('decision', '?').upper()}\n{review.get('summary', '')}"
        lines = [header]
        for f in findings:
            loc = f"{f['file']}:{f['line']}" if f.get("line") else f["file"]
            lines.append(f"- [{f['severity']}/{f['category']}] {loc}: {f['message']} -> {f['suggestion']}")
        for note in review.get("policy_notes", []):
            lines.append(f"- policy: {note}")
        missing = [r for r in review.get("requirement_coverage", []) if r.get("status") != "met"]
        for r in missing:
            lines.append(f"- requirement {r['requirement_id']} is {r['status']}: {r.get('note', '')}")
        sections.append("\n".join(lines))
    return "\n\n".join(sections)
