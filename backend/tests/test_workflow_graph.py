"""LangGraph transition tests: routing, iteration loop, limits and failures."""

from __future__ import annotations

from app.core.errors import LLMOutputError, SandboxError
from tests.fakes import (
    HIGH_FINDING,
    FakeProvider,
    FakeSandbox,
    default_responses,
    developer_output,
    llm_error,
    plan_output,
    result,
    review_output,
    tester_output,
)


class RecordingReporter:
    def __init__(self):
        self.started: list[tuple[str, int]] = []
        self.events: list[tuple[str, str]] = []

    async def agent_started(self, agent, iteration, activity):
        self.started.append((agent, iteration))
        return f"{agent}{iteration}"

    async def agent_progress(self, run_id, activity):
        pass

    async def agent_finished(self, run_id, **kwargs):
        pass

    async def emit(self, type, message, **kwargs):
        self.events.append((type, message))


async def test_success_on_first_iteration(run_graph):
    provider = FakeProvider(default_responses())
    sandbox = FakeSandbox([result(["test_greet"])])
    reporter = RecordingReporter()

    state = await run_graph(provider, sandbox, reporter=reporter)

    assert state["workflow_status"] == "completed"
    assert state["iteration_count"] == 0
    assert [i["outcome"] for i in state["iterations"]] == ["success"]
    assert state["final_output"]["tests"]["passed"] == 1
    assert state["final_output"]["review"]["decision"] == "approved"
    assert {a for a, _ in reporter.started} == {"planner", "developer", "tester", "reviewer"}
    # Generated code and tests were executed together.
    assert set(sandbox.runs[0]) == {"greeter.py", "tests/test_app.py"}


async def test_failed_tests_route_feedback_to_developer(run_graph):
    fixed = "def greet(n):\n    return f'Hello, {n}!'  # fixed\n"
    provider = FakeProvider(
        default_responses(developer=[developer_output("def greet(n):\n    return 'Hi'\n"), developer_output(fixed, action="update")])
    )
    sandbox = FakeSandbox([result([], ["test_greet"]), result(["test_greet"])])

    state = await run_graph(provider, sandbox)

    assert state["workflow_status"] == "completed"
    assert [i["outcome"] for i in state["iterations"]] == ["test_failure", "success"]
    correction_prompt = provider.calls("developer")[1].prompt
    assert "## Feedback to address" in correction_prompt
    assert "test_greet" in correction_prompt and "AssertionError" in correction_prompt
    # Fixed code was what ran the second time; tests were reused, not regenerated.
    assert sandbox.runs[1]["greeter.py"] == fixed
    assert len(provider.calls("tester")) == 1
    # State preserved across iterations.
    assert len(state["test_history"]) == 2
    assert len(state["revisions"]) == 2
    assert state["revisions"][1]["changed"] == ["greeter.py"]


async def test_passing_tests_do_not_approve_rejected_review(run_graph):
    provider = FakeProvider(
        default_responses(
            reviewer=[review_output("rejected", [HIGH_FINDING]), review_output("approved")],
            developer=[developer_output(), developer_output("def greet(n):\n    if not n: raise ValueError\n    return f'Hello, {n}!'\n", action="update")],
        )
    )
    sandbox = FakeSandbox([result(["test_greet"])])

    state = await run_graph(provider, sandbox)

    assert [i["outcome"] for i in state["iterations"]] == ["review_failure", "success"]
    feedback_prompt = provider.calls("developer")[1].prompt
    assert "Does not validate empty names." in feedback_prompt
    # The reviewer sees its previous findings on the next round.
    assert "Your previous review (rejected)" in provider.calls("reviewer")[1].prompt


async def test_policy_overrides_approval_with_blocking_finding(run_graph):
    provider = FakeProvider(default_responses(reviewer=[review_output("approved", [HIGH_FINDING])]))
    sandbox = FakeSandbox([result(["test_greet"])])

    state = await run_graph(provider, sandbox, max_iterations=0)

    review = state["review_feedback"]
    assert review["reviewer_decision"] == "approved"
    assert review["decision"] == "rejected"
    assert review["policy_notes"]
    assert state["workflow_status"] == "failed"


async def test_iteration_limit_is_enforced(run_graph):
    provider = FakeProvider(default_responses())
    sandbox = FakeSandbox([result([], ["test_greet"])])

    state = await run_graph(provider, sandbox, max_iterations=2)

    assert state["workflow_status"] == "failed"
    assert len(state["iterations"]) == 3  # first attempt + 2 corrections
    assert [i["next_step"] for i in state["iterations"]] == ["developer", "developer", "stop"]
    assert "Maximum correction iterations (2)" in state["termination_reason"]
    assert len(provider.calls("developer")) == 3


async def test_zero_iterations_means_single_attempt(run_graph):
    provider = FakeProvider(default_responses())
    sandbox = FakeSandbox([result([], ["test_greet"])])

    state = await run_graph(provider, sandbox, max_iterations=0)

    assert state["workflow_status"] == "failed"
    assert len(provider.calls("developer")) == 1


async def test_execution_error_is_distinguished_and_retried(run_graph):
    provider = FakeProvider(default_responses())
    collection_error = result([], exit_code=2)
    collection_error.junit_xml = None
    collection_error.stderr = "ImportError: cannot import name 'greet'"
    sandbox = FakeSandbox([collection_error, result(["test_greet"])])

    state = await run_graph(provider, sandbox)

    assert [i["outcome"] for i in state["iterations"]] == ["execution_error", "success"]
    assert state["test_history"][0]["status"] == "execution_error"
    assert "ImportError" in provider.calls("developer")[1].prompt


async def test_sandbox_infrastructure_failure_stops_workflow(run_graph):
    provider = FakeProvider(default_responses())
    sandbox = FakeSandbox([SandboxError("interpreter missing")])

    state = await run_graph(provider, sandbox)

    assert state["workflow_status"] == "error"
    assert state["iterations"][0]["outcome"] == "execution_error"
    assert len(provider.calls("developer")) == 1


async def test_planner_failure_ends_workflow_without_development(run_graph):
    provider = FakeProvider(default_responses(planner=[llm_error("authentication")]))
    sandbox = FakeSandbox([result(["test_greet"])])

    state = await run_graph(provider, sandbox)

    assert state["workflow_status"] == "error"
    assert "planner" in state["termination_reason"]
    assert provider.calls("developer") == []
    assert sandbox.runs == []


async def test_developer_failure_mid_loop_is_reported(run_graph):
    provider = FakeProvider(default_responses(developer=[developer_output(), llm_error("rate_limit")]))
    sandbox = FakeSandbox([result([], ["test_greet"])])

    state = await run_graph(provider, sandbox)

    assert state["workflow_status"] == "error"
    assert state["errors"][0]["agent"] == "developer"
    assert state["errors"][0]["iteration"] == 1


async def test_invalid_output_is_retried_once(run_graph):
    provider = FakeProvider(default_responses(planner=[LLMOutputError("bad json"), plan_output()]))
    sandbox = FakeSandbox([result(["test_greet"])])

    state = await run_graph(provider, sandbox)

    assert state["workflow_status"] == "completed"
    assert len(provider.calls("planner")) == 2


async def test_test_dispute_triggers_tester_reconsideration(run_graph):
    dispute = [{"test_name": "test_greet", "reason": "Spec says 'Hi'."}]
    provider = FakeProvider(
        default_responses(
            developer=[developer_output(), developer_output("def greet(n):\n    return 'x'\n", action="update", disputes=dispute)],
            tester=[tester_output(), tester_output([{"test_name": "test_greet", "accepted": False, "explanation": "Spec says Hello."}])],
        )
    )
    sandbox = FakeSandbox([result([], ["test_greet"]), result(["test_greet"])])

    state = await run_graph(provider, sandbox)

    assert len(provider.calls("tester")) == 2
    assert "The Developer disputes these tests" in provider.calls("tester")[1].prompt
    assert state["test_cases"]["resolutions"][0]["accepted"] is False


async def test_developer_cannot_write_tests_or_escape(run_graph):
    bad = {
        "summary": "s",
        "files": [
            {"path": "greeter.py", "action": "create", "content": "def greet(n):\n    return n\n", "rationale": ""},
            {"path": "tests/test_app.py", "action": "create", "content": "def test_x(): pass", "rationale": ""},
            {"path": "../evil.py", "action": "create", "content": "x", "rationale": ""},
        ],
        "addressed_feedback": [],
        "test_disputes": [],
    }
    provider = FakeProvider(default_responses(developer=[bad]))
    sandbox = FakeSandbox([result(["test_greet"])])

    state = await run_graph(provider, sandbox)

    assert set(state["generated_code"]) == {"greeter.py"}
    assert len(state["developer_notes"]["rejected_changes"]) == 2
