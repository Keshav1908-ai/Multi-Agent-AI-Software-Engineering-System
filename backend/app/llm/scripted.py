"""Deterministic offline provider for tests and credential-free demos.

It does not call any model and ignores the requirement text: it always builds a
small statistics module. The first developer pass contains real bugs (unsorted
median, wrong even-length median, no empty-input validation) so the real
sandbox fails the tests and the reviewer rejects the code; the correction pass
fixes them. Everything around it (LangGraph routing, sandboxed pytest
execution, feedback, iteration limits, API, UI) runs for real.

Enable with ``LLM_ENABLE_SCRIPTED=true``; never the default.
"""

from __future__ import annotations

import asyncio

from app.llm.base import LLMProvider, LLMRequest, LLMResult, T, TokenUsage
from app.schemas.agents import (
    DevelopmentPlan,
    DeveloperOutput,
    ReviewerOutput,
    TesterOutput,
)

BUGGY_MODULE = '''"""Descriptive statistics helpers."""

from collections import Counter


def mean(values):
    return sum(values) / len(values)


def median(values):
    values = list(values)
    return values[len(values) // 2]


def mode(values):
    counts = Counter(values)
    return counts.most_common(1)[0][0]
'''

FIXED_MODULE = '''"""Descriptive statistics helpers."""

from collections import Counter
from collections.abc import Iterable


def _as_list(values: Iterable[float]) -> list[float]:
    data = list(values)
    if not data:
        raise ValueError("at least one value is required")
    return data


def mean(values: Iterable[float]) -> float:
    """Arithmetic mean of ``values``."""
    data = _as_list(values)
    return sum(data) / len(data)


def median(values: Iterable[float]) -> float:
    """Middle value of ``values``; average of the two middle values for even counts."""
    data = sorted(_as_list(values))
    mid = len(data) // 2
    if len(data) % 2:
        return data[mid]
    return (data[mid - 1] + data[mid]) / 2


def mode(values: Iterable[float]) -> float:
    """Most frequent value; ties resolve to the value seen first."""
    data = _as_list(values)
    counts = Counter(data)
    return counts.most_common(1)[0][0]
'''

TESTS = '''import pytest

from stats_toolkit import mean, median, mode


def test_mean_of_integers():
    assert mean([1, 2, 3, 4]) == 2.5


def test_median_odd_unsorted():
    assert median([9, 1, 5]) == 5


def test_median_even_length():
    assert median([4, 1, 3, 2]) == 2.5


def test_mode_returns_most_common():
    assert mode([1, 2, 2, 3]) == 2


@pytest.mark.parametrize("func", [mean, median, mode])
def test_empty_input_raises_value_error(func):
    with pytest.raises(ValueError):
        func([])
'''


class ScriptedProvider(LLMProvider):
    name = "scripted"

    def __init__(self, delay_seconds: float = 0.4):
        self.delay = delay_seconds

    async def generate(self, request: LLMRequest, output_model: type[T]) -> LLMResult[T]:
        await asyncio.sleep(self.delay)
        builder = {
            DevelopmentPlan: self._plan,
            DeveloperOutput: self._developer,
            TesterOutput: self._tester,
            ReviewerOutput: self._reviewer,
        }[output_model]
        data = builder(request.prompt)
        return LLMResult(
            output=output_model.model_validate(data),
            model="scripted",
            usage=TokenUsage(len(request.prompt) // 4, 200),
        )

    @staticmethod
    def _plan(prompt: str) -> dict:
        return {
            "project_name": "stats_toolkit",
            "summary": "A small, dependency-free module of descriptive statistics functions.",
            "requirements": [
                {"id": "FR-1", "type": "functional", "description": "Compute the mean of a sequence.", "priority": "high"},
                {"id": "FR-2", "type": "functional", "description": "Compute the median, handling unsorted and even-length input.", "priority": "high"},
                {"id": "FR-3", "type": "functional", "description": "Compute the mode.", "priority": "medium"},
                {"id": "NFR-1", "type": "non_functional", "description": "Reject empty input with ValueError.", "priority": "high"},
            ],
            "tasks": [
                {"id": "T1", "title": "Implement statistics module", "description": "mean, median and mode functions.", "depends_on": [], "files": ["stats_toolkit.py"]},
                {"id": "T2", "title": "Input validation", "description": "Shared validation helper raising ValueError.", "depends_on": ["T1"], "files": ["stats_toolkit.py"]},
            ],
            "technologies": [{"name": "Python standard library", "purpose": "collections.Counter for mode"}],
            "files": [{"path": "stats_toolkit.py", "purpose": "Public statistics API"}],
            "entry_point": "stats_toolkit.median",
            "testing_strategy": "Unit tests per function, including unsorted, even-length and empty inputs.",
            "assumptions": ["Inputs are iterables of numbers."],
            "risks": ["Median edge cases are easy to get wrong."],
        }

    @staticmethod
    def _developer(prompt: str) -> dict:
        correcting = "## Feedback to address" in prompt
        if not correcting:
            return {
                "summary": "Implemented mean, median and mode in stats_toolkit.py.",
                "files": [{"path": "stats_toolkit.py", "action": "create", "content": BUGGY_MODULE, "rationale": "Initial implementation."}],
                "addressed_feedback": [],
                "test_disputes": [],
            }
        return {
            "summary": "Sorted input before computing the median, averaged the middle pair for even lengths and added empty-input validation.",
            "files": [{"path": "stats_toolkit.py", "action": "update", "content": FIXED_MODULE, "rationale": "Fix failing median tests and reviewer findings."}],
            "addressed_feedback": [
                "test_median_odd_unsorted: median now sorts its input.",
                "test_median_even_length: even-length input averages the two middle values.",
                "test_empty_input_raises_value_error: _as_list raises ValueError on empty input.",
                "Reviewer: added type hints and docstrings.",
            ],
            "test_disputes": [],
        }

    @staticmethod
    def _tester(prompt: str) -> dict:
        return {
            "summary": "Unit tests for each statistics function, including edge cases.",
            "test_files": [{"path": "tests/test_stats_toolkit.py", "content": TESTS}],
            "test_cases": [
                {"name": "test_mean_of_integers", "kind": "unit", "description": "Mean of integers.", "requirement_ids": ["FR-1"]},
                {"name": "test_median_odd_unsorted", "kind": "unit", "description": "Median of unsorted odd-length input.", "requirement_ids": ["FR-2"]},
                {"name": "test_median_even_length", "kind": "unit", "description": "Median of even-length input.", "requirement_ids": ["FR-2"]},
                {"name": "test_mode_returns_most_common", "kind": "unit", "description": "Mode.", "requirement_ids": ["FR-3"]},
                {"name": "test_empty_input_raises_value_error", "kind": "unit", "description": "Empty input rejected.", "requirement_ids": ["NFR-1"]},
            ],
            "dispute_resolutions": [],
        }

    @staticmethod
    def _reviewer(prompt: str) -> dict:
        fixed = "sorted(_as_list(values))" in prompt
        if fixed:
            return {
                "summary": "Correct, readable and validated. Approved.",
                "decision": "approved",
                "scores": {"correctness": 9, "readability": 9, "maintainability": 8, "security": 9, "standards": 9, "requirement_compliance": 9},
                "findings": [
                    {"severity": "info", "category": "maintainability", "file": "stats_toolkit.py", "line": None, "message": "Consider statistics.multimode for tie handling.", "suggestion": "Optional future improvement."}
                ],
                "strengths": ["Shared validation helper", "Clear docstrings and type hints"],
                "requirement_coverage": [
                    {"requirement_id": r, "status": "met", "note": ""} for r in ("FR-1", "FR-2", "FR-3", "NFR-1")
                ],
            }
        return {
            "summary": "median() is incorrect for unsorted and even-length input, and no function validates empty input.",
            "decision": "rejected",
            "scores": {"correctness": 3, "readability": 6, "maintainability": 5, "security": 7, "standards": 5, "requirement_compliance": 4},
            "findings": [
                {"severity": "high", "category": "correctness", "file": "stats_toolkit.py", "line": 12, "message": "median() indexes the unsorted list and ignores even-length input.", "suggestion": "Sort the data and average the two middle values when the length is even."},
                {"severity": "high", "category": "requirements", "file": "stats_toolkit.py", "line": 6, "message": "Empty input raises ZeroDivisionError/IndexError instead of ValueError.", "suggestion": "Validate input once in a shared helper."},
                {"severity": "low", "category": "standards", "file": "stats_toolkit.py", "line": None, "message": "Public functions lack type hints and docstrings.", "suggestion": "Add annotations and docstrings."},
            ],
            "strengths": ["Small, focused module"],
            "requirement_coverage": [
                {"requirement_id": "FR-1", "status": "met", "note": ""},
                {"requirement_id": "FR-2", "status": "partial", "note": "Wrong for unsorted/even input."},
                {"requirement_id": "FR-3", "status": "met", "note": ""},
                {"requirement_id": "NFR-1", "status": "missing", "note": "No validation."},
            ],
        }
