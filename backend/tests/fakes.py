"""Test doubles: a programmable LLM provider and a scripted sandbox."""

from __future__ import annotations

from typing import Any, Callable

from app.core.errors import LLMError
from app.execution.sandbox import ExecutionResult, Sandbox
from app.llm.base import LLMProvider, LLMRequest, LLMResult, T, TokenUsage

Response = dict | Exception | Callable[[LLMRequest], dict]


class FakeProvider(LLMProvider):
    """Returns queued responses per agent; the last response repeats."""

    name = "fake"

    def __init__(self, responses: dict[str, list[Response]]):
        self.responses = {k: list(v) for k, v in responses.items()}
        self.requests: list[LLMRequest] = []

    def calls(self, agent: str) -> list[LLMRequest]:
        return [r for r in self.requests if r.agent == agent]

    async def generate(self, request: LLMRequest, output_model: type[T]) -> LLMResult[T]:
        self.requests.append(request)
        queue = self.responses[request.agent]
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        data = item(request) if callable(item) else item
        return LLMResult(output=output_model.model_validate(data), model="fake-model", usage=TokenUsage(10, 5))


JUNIT_TEMPLATE = """<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest">{cases}</testsuite></testsuites>"""


def junit(passed: list[str], failed: list[str] | None = None) -> str:
    cases = [f'<testcase classname="tests.test_app" name="{n}" time="0.01"/>' for n in passed]
    for n in failed or []:
        cases.append(
            f'<testcase classname="tests.test_app" name="{n}" time="0.01">'
            f'<failure message="assert 1 == 2">AssertionError: {n} failed</failure></testcase>'
        )
    return JUNIT_TEMPLATE.format(cases="".join(cases))


def result(passed: list[str], failed: list[str] | None = None, *, exit_code: int | None = None) -> ExecutionResult:
    failed = failed or []
    return ExecutionResult(
        exit_code=exit_code if exit_code is not None else (1 if failed else 0),
        stdout=f"{len(passed)} passed, {len(failed)} failed",
        stderr="",
        timed_out=False,
        duration_ms=42,
        command="pytest tests",
        junit_xml=junit(passed, failed),
        coverage_json='{"totals": {"percent_covered": 87.5}}',
    )


class FakeSandbox(Sandbox):
    """Returns queued execution results (or raises queued exceptions)."""

    def __init__(self, results: list[ExecutionResult | Exception | Callable[[dict], ExecutionResult]]):
        self.results = list(results)
        self.runs: list[dict[str, str]] = []

    async def run_tests(self, files: dict[str, str], *, label: str) -> ExecutionResult:
        self.runs.append(dict(files))
        item = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(item, Exception):
            raise item
        return item(files) if callable(item) else item


# --------------------------------------------------------------------------
# Canned agent outputs
# --------------------------------------------------------------------------


def plan_output(**overrides: Any) -> dict:
    data = {
        "project_name": "greeter",
        "summary": "Greeting library.",
        "requirements": [
            {"id": "FR-1", "type": "functional", "description": "Greet by name.", "priority": "high"}
        ],
        "tasks": [
            {"id": "T1", "title": "Greeter", "description": "greet()", "depends_on": [], "files": ["greeter.py"]}
        ],
        "technologies": [{"name": "Python", "purpose": "language"}],
        "files": [{"path": "greeter.py", "purpose": "API"}],
        "entry_point": "greeter.greet",
        "testing_strategy": "Unit tests.",
        "assumptions": [],
        "risks": [],
    }
    data.update(overrides)
    return data


def developer_output(content: str = "def greet(n):\n    return f'Hello, {n}!'\n", *, action: str = "create",
                     path: str = "greeter.py", disputes: list | None = None) -> dict:
    return {
        "summary": "Implemented greeter.",
        "files": [{"path": path, "action": action, "content": content, "rationale": "r"}],
        "addressed_feedback": [],
        "test_disputes": disputes or [],
    }


def tester_output(resolutions: list | None = None) -> dict:
    return {
        "summary": "Tests for greet.",
        "test_files": [
            {"path": "tests/test_app.py", "content": "from greeter import greet\n\ndef test_greet():\n    assert greet('A') == 'Hello, A!'\n"}
        ],
        "test_cases": [{"name": "test_greet", "kind": "unit", "description": "greets", "requirement_ids": ["FR-1"]}],
        "dispute_resolutions": resolutions or [],
    }


def review_output(decision: str = "approved", findings: list | None = None) -> dict:
    return {
        "summary": f"Review {decision}.",
        "decision": decision,
        "scores": {k: 8 for k in ("correctness", "readability", "maintainability", "security", "standards", "requirement_compliance")},
        "findings": findings or [],
        "strengths": ["simple"],
        "requirement_coverage": [{"requirement_id": "FR-1", "status": "met", "note": ""}],
    }


HIGH_FINDING = {
    "severity": "high",
    "category": "correctness",
    "file": "greeter.py",
    "line": 2,
    "message": "Does not validate empty names.",
    "suggestion": "Raise ValueError for empty names.",
}


def default_responses(**overrides: list[Response]) -> dict[str, list[Response]]:
    responses: dict[str, list[Response]] = {
        "planner": [plan_output()],
        "developer": [developer_output()],
        "tester": [tester_output()],
        "reviewer": [review_output()],
    }
    responses.update(overrides)
    return responses


def llm_error(kind: str = "timeout", retryable: bool = False) -> LLMError:
    err = LLMError(f"simulated {kind}", kind=kind)
    err.retryable = retryable
    return err


tester_output.__test__ = False  # helper, not a pytest test
