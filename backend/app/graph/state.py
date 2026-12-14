"""Shared LangGraph workflow state.

Every agent reads from and writes to this state; it is the only channel through
which agents communicate. Values are plain JSON-compatible data so the state
can be persisted and served by the API unchanged. History fields use an
append reducer so each iteration's results are preserved, and so the Tester
and Reviewer (which run in parallel) can write in the same step.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict


class WorkflowState(TypedDict, total=False):
    # --- FR-07 core variables ----------------------------------------------
    workflow_id: str
    user_requirements: str
    development_plan: dict[str, Any] | None
    generated_code: dict[str, str]
    test_cases: dict[str, Any]  # {"files": {path: content}, "cases": [...], "resolutions": [...]}
    test_results: dict[str, Any] | None  # latest TestReport
    review_feedback: dict[str, Any] | None  # latest ReviewReport
    iteration_count: int
    workflow_status: str
    final_output: dict[str, Any] | None

    # --- orchestration ------------------------------------------------------
    max_iterations: int
    model_preset: dict[str, Any]
    feedback: str | None  # consolidated feedback for the next developer pass
    test_disputes: list[dict[str, Any]]
    developer_notes: dict[str, Any] | None
    next_step: Literal["developer", "complete", "stop"] | None
    termination_reason: str | None

    # --- append-only history -------------------------------------------------
    iterations: Annotated[list[dict[str, Any]], operator.add]
    revisions: Annotated[list[dict[str, Any]], operator.add]
    test_history: Annotated[list[dict[str, Any]], operator.add]
    review_history: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[dict[str, Any]], operator.add]


def initial_state(
    *, workflow_id: str, requirements: str, max_iterations: int, preset: dict[str, Any]
) -> WorkflowState:
    return WorkflowState(
        workflow_id=workflow_id,
        user_requirements=requirements,
        development_plan=None,
        generated_code={},
        test_cases={"files": {}, "cases": [], "resolutions": []},
        test_results=None,
        review_feedback=None,
        iteration_count=0,
        workflow_status="running",
        final_output=None,
        max_iterations=max_iterations,
        model_preset=preset,
        feedback=None,
        test_disputes=[],
        developer_notes=None,
        next_step=None,
        termination_reason=None,
        iterations=[],
        revisions=[],
        test_history=[],
        review_history=[],
        errors=[],
    )
