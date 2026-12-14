"""Unit tests for individual agents, policies and helpers."""

from __future__ import annotations

import pytest

from app.agents.developer import DeveloperAgent
from app.agents.planner import PlannerAgent
from app.agents.reviewer import ReviewerAgent, apply_policy
from app.agents.tester import TesterAgent, build_report
from app.core.errors import AgentError, LLMOutputError, ValidationError
from app.execution.files import normalize_path
from app.llm.schema import strict_json_schema
from app.schemas.agents import DeveloperOutput, DevelopmentPlan, ReviewerOutput, TesterOutput
from tests.conftest import FAKE_PRESET, make_registry
from tests.fakes import (
    HIGH_FINDING,
    FakeProvider,
    FakeSandbox,
    default_responses,
    llm_error,
    plan_output,
    result,
    review_output,
    tester_output,
)

COMMON = dict(packages=["pytest"], python_version="3.12")


@pytest.fixture
def provider():
    return FakeProvider(default_responses())


async def test_planner_returns_structured_plan(settings, provider):
    agent = PlannerAgent(make_registry(settings, provider), **COMMON)
    call = await agent.run("Build a greeter library.", FAKE_PRESET)
    assert isinstance(call.output, DevelopmentPlan)
    assert call.output.requirements[0].id == "FR-1"
    request = provider.calls("planner")[0]
    assert "Build a greeter library." in request.prompt
    assert "pytest" in request.system


async def test_agent_retries_invalid_output_then_fails(settings):
    provider = FakeProvider({"planner": [LLMOutputError("truncated")]})
    agent = PlannerAgent(make_registry(settings, provider), output_retries=1, **COMMON)
    with pytest.raises(AgentError) as exc:
        await agent.run("Build a greeter library.", FAKE_PRESET)
    assert len(provider.calls("planner")) == 2
    assert exc.value.agent == "planner"


async def test_non_retryable_error_is_not_retried(settings):
    provider = FakeProvider({"planner": [llm_error("authentication")]})
    agent = PlannerAgent(make_registry(settings, provider), output_retries=3, **COMMON)
    with pytest.raises(AgentError):
        await agent.run("Build a greeter library.", FAKE_PRESET)
    assert len(provider.calls("planner")) == 1


async def test_developer_initial_and_correction_prompts(settings, provider):
    agent = DeveloperAgent(make_registry(settings, provider), **COMMON)
    first = agent.build_prompt(
        requirements="R", plan=plan_output(), files={}, test_files={}, feedback=None, iteration=0, history=[]
    )
    assert "Implement the complete project" in first
    second = agent.build_prompt(
        requirements="R",
        plan=plan_output(),
        files={"greeter.py": "x = 1\n"},
        test_files={"tests/test_app.py": "def test_x(): pass\n"},
        feedback="### Failing tests\n- test_x",
        iteration=1,
        history=[{"iteration": 0, "outcome": "test_failure", "tests_passed": 0, "tests_total": 1, "review_decision": "approved"}],
    )
    assert "## Feedback to address (correction round 1)" in second
    assert '<file path="greeter.py">\nx = 1' in second  # unnumbered source for the developer
    assert "iteration 0: test_failure" in second


async def test_developer_apply_changes_update_delete(settings, provider):
    agent = DeveloperAgent(make_registry(settings, provider), **COMMON)
    output = DeveloperOutput.model_validate(
        {
            "summary": "s",
            "files": [
                {"path": "a.py", "action": "update", "content": "new", "rationale": ""},
                {"path": "b.py", "action": "delete", "content": "", "rationale": ""},
                {"path": "c.py", "action": "update", "content": "same", "rationale": ""},
            ],
            "addressed_feedback": [],
            "test_disputes": [],
        }
    )
    from app.agents.base import AgentCall
    from app.llm.base import TokenUsage

    res = agent.apply_changes(AgentCall(output, "m", TokenUsage()), {"a.py": "old", "b.py": "x", "c.py": "same"})
    assert res.files == {"a.py": "new", "c.py": "same"}
    assert res.changed == ["a.py"]
    assert res.deleted == ["b.py"]


async def test_tester_reuses_suite_without_disputes(settings, provider):
    sandbox = FakeSandbox([result(["test_greet"])])
    agent = TesterAgent(make_registry(settings, provider), sandbox, **COMMON)
    res = await agent.run(
        requirements="R",
        plan=plan_output(),
        code_files={"greeter.py": "x"},
        existing_tests={"tests/test_app.py": "def test_greet(): pass"},
        existing_cases=[{"name": "test_greet"}],
        disputes=[],
        iteration=1,
        preset=FAKE_PRESET,
    )
    assert provider.calls("tester") == []
    assert res.regenerated is False
    assert res.report.status == "passed"
    assert res.report.coverage_percent == 87.5


async def test_tester_rejects_tests_outside_tests_dir(settings):
    bad = tester_output()
    bad["test_files"] = [{"path": "test_root.py", "content": "def test_x(): pass"}]
    provider = FakeProvider({"tester": [bad]})
    agent = TesterAgent(make_registry(settings, provider), FakeSandbox([result(["x"])]), **COMMON)
    with pytest.raises(AgentError):
        await agent.run(
            requirements="R", plan={}, code_files={"a.py": ""}, existing_tests={}, existing_cases=[],
            disputes=[], iteration=0, preset=FAKE_PRESET,
        )


def test_build_report_status_mapping():
    assert build_report(0, result(["a", "b"]), regenerated=True).status == "passed"
    failed = build_report(0, result(["a"], ["b"]), regenerated=True)
    assert (failed.status, failed.passed, failed.failed) == ("failed", 1, 1)
    assert failed.cases[1].message == "assert 1 == 2"
    no_tests = result([], exit_code=5)
    assert build_report(0, no_tests, regenerated=True).status == "execution_error"
    timeout = result(["a"])
    timeout.timed_out = True
    assert build_report(0, timeout, regenerated=True).status == "execution_error"


def test_review_policy():
    approved = ReviewerOutput.model_validate(review_output("approved"))
    assert apply_policy(approved, 0).decision == "approved"

    blocked = ReviewerOutput.model_validate(review_output("approved", [HIGH_FINDING]))
    report = apply_policy(blocked, 0)
    assert report.decision == "rejected" and report.reviewer_decision == "approved"

    low = review_output("approved")
    low["scores"]["security"] = 2
    assert apply_policy(ReviewerOutput.model_validate(low), 0).decision == "rejected"

    missing = review_output("approved")
    missing["requirement_coverage"][0]["status"] = "missing"
    assert apply_policy(ReviewerOutput.model_validate(missing), 0).decision == "rejected"


async def test_reviewer_prompt_has_line_numbers(settings, provider):
    agent = ReviewerAgent(make_registry(settings, provider))
    prompt = agent.build_prompt(requirements="R", plan={}, code_files={"a.py": "x = 1\ny = 2\n"}, previous=None, iteration=0)
    assert "   2 | y = 2" in prompt


@pytest.mark.parametrize("model", [DevelopmentPlan, DeveloperOutput, TesterOutput, ReviewerOutput])
def test_strict_schema_is_structured_output_compatible(model):
    schema = strict_json_schema(model)

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node.get("properties", {}))
            assert "default" not in node
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(schema)


@pytest.mark.parametrize(
    "path,expected",
    [("pkg/mod.py", "pkg/mod.py"), ("pkg\\mod.py", "pkg/mod.py"), ("./a.py", "a.py"), ("a//b.py", "a/b.py")],
)
def test_normalize_path_accepts(path, expected):
    assert normalize_path(path) == expected


@pytest.mark.parametrize(
    "path",
    ["", "/etc/passwd", "C:/x.py", "../x.py", "a/../../x.py", "con.py", ".mase/x", "pytest.ini", "a b.py", "a/sitecustomize.py"],
)
def test_normalize_path_rejects(path):
    with pytest.raises(ValidationError):
        normalize_path(path)
