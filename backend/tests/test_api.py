"""FastAPI endpoint tests, including an end-to-end run with the real sandbox."""

from __future__ import annotations

import asyncio
import io
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.main import build_container, create_app
from tests.conftest import make_registry
from tests.fakes import FakeProvider, FakeSandbox, default_responses, result


def wait_for(client: TestClient, workflow_id: str, timeout: float = 60) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/v1/workflows/{workflow_id}").json()
        if body["status"] not in ("pending", "running"):
            return body
        time.sleep(0.1)
    raise AssertionError(f"workflow did not finish: {body['status']}")


@pytest.fixture
def make_client(settings):
    clients = []

    def _make(provider=None, sandbox=None):
        provider = provider or FakeProvider(default_responses())
        container = build_container(
            settings,
            providers=make_registry(settings, provider),
            sandbox=sandbox or FakeSandbox([result(["test_greet"])]),
        )
        client = TestClient(create_app(settings, container=container))
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.__exit__(None, None, None)


def test_health_and_models(make_client):
    client = make_client()
    health = client.get("/api/v1/health").json()
    assert health["status"] == "ok"
    assert health["sandbox"]["type"] == "FakeSandbox"
    models = client.get("/api/v1/models").json()
    assert models["default"] == "fake"
    assert [p["id"] for p in models["presets"]] == ["fake", "scripted-demo"]


def test_openapi_documents_endpoints(make_client):
    paths = make_client().get("/openapi.json").json()["paths"]
    for path in [
        "/api/v1/workflows",
        "/api/v1/workflows/{workflow_id}",
        "/api/v1/workflows/{workflow_id}/plan",
        "/api/v1/workflows/{workflow_id}/code",
        "/api/v1/workflows/{workflow_id}/tests",
        "/api/v1/workflows/{workflow_id}/review",
        "/api/v1/health",
    ]:
        assert path in paths


@pytest.mark.parametrize(
    "body,field",
    [
        ({"requirements": ""}, "requirements"),
        ({"requirements": "short"}, "requirements"),
        ({"requirements": "A valid requirement text", "max_iterations": 11}, "max_iterations"),
        ({"requirements": "A valid requirement text", "max_iterations": -1}, "max_iterations"),
        ({}, "requirements"),
    ],
)
def test_create_validation(make_client, body, field):
    response = make_client().post("/api/v1/workflows", json=body)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert field in str(error["details"])


def test_whitespace_requirements_rejected(make_client):
    response = make_client().post("/api/v1/workflows", json={"requirements": "          \n\n          "})
    assert response.status_code == 422


def test_unknown_preset_rejected(make_client):
    response = make_client().post(
        "/api/v1/workflows", json={"requirements": "Build a greeter library.", "model_preset": "nope"}
    )
    assert response.status_code == 422
    assert "Unknown model preset" in response.json()["error"]["message"]


@pytest.mark.parametrize("workflow_id", ["wf_000000000000", "wf_..%2F..%2Fsecrets", "abc"])
def test_unknown_workflow_is_404(make_client, workflow_id):
    client = make_client()
    for suffix in ("", "/plan", "/code", "/tests", "/review", "/download"):
        response = client.get(f"/api/v1/workflows/{workflow_id}{suffix}")
        assert response.status_code == 404, suffix
        assert response.json()["error"]["code"] in ("not_found", "http_error")


def test_full_lifecycle_and_artifacts(make_client):
    provider = FakeProvider(default_responses())
    sandbox = FakeSandbox([result([], ["test_greet"]), result(["test_greet"])])
    client = make_client(provider, sandbox)

    created = client.post(
        "/api/v1/workflows", json={"requirements": "Build a greeter library.", "max_iterations": 2}
    )
    assert created.status_code == 202
    body = created.json()
    assert body["workflow_id"].startswith("wf_")
    assert body["message"] == "Software development workflow initialized."
    wf = body["workflow_id"]

    detail = wait_for(client, wf)
    assert detail["status"] == "completed"
    assert [i["outcome"] for i in detail["iterations"]] == ["test_failure", "success"]
    agents = {a["agent"]: a for a in detail["agents"]}
    assert agents["developer"]["runs"] == 2 and agents["tester"]["runs"] == 2
    assert all(a["status"] == "succeeded" for a in agents.values())
    assert detail["usage"]["input_tokens"] > 0
    event_types = {e["type"] for e in detail["events"]}
    assert {"workflow.created", "agent.started", "agent.completed", "decision", "workflow.status"} <= event_types

    plan = client.get(f"/api/v1/workflows/{wf}/plan").json()
    assert plan["plan"]["project_name"] == "greeter"

    code = client.get(f"/api/v1/workflows/{wf}/code").json()
    assert [f["path"] for f in code["files"]] == ["greeter.py"]
    assert code["files"][0]["language"] == "python"
    assert [f["path"] for f in code["test_files"]] == ["tests/test_app.py"]
    assert len(code["revisions"]) == 2

    tests = client.get(f"/api/v1/workflows/{wf}/tests").json()
    assert [t["status"] for t in tests["history"]] == ["failed", "passed"]
    assert tests["latest"]["cases"][0]["name"] == "test_greet"

    review = client.get(f"/api/v1/workflows/{wf}/review").json()
    assert review["latest"]["decision"] == "approved"
    assert len(review["history"]) == 2

    download = client.get(f"/api/v1/workflows/{wf}/download")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(download.content)).namelist()
    assert "greeter/greeter.py" in names and "greeter/tests/test_app.py" in names
    assert "greeter/reports/review.json" in names and "greeter/README.md" in names

    listing = client.get("/api/v1/workflows").json()
    assert listing[0]["workflow_id"] == wf and listing[0]["tests"]["passed"] == 1
    stats = client.get("/api/v1/stats").json()
    assert stats["by_status"]["completed"] == 1 and stats["success_rate"] == 100.0
    assert {a["agent"] for a in stats["agents"]} == {"planner", "developer", "tester", "reviewer"}

    conflict = client.post(f"/api/v1/workflows/{wf}/cancel")
    assert conflict.status_code == 409


def test_failed_workflow_reports_reason(make_client):
    client = make_client(sandbox=FakeSandbox([result([], ["test_greet"])]))
    wf = client.post("/api/v1/workflows", json={"requirements": "Build a greeter library.", "max_iterations": 1}).json()["workflow_id"]
    detail = wait_for(client, wf)
    assert detail["status"] == "failed"
    assert "Maximum correction iterations (1)" in detail["termination_reason"]
    assert detail["final_output"]["status"] == "failed"


def test_cancel_running_workflow(make_client):
    class SlowSandbox(FakeSandbox):
        async def run_tests(self, files, *, label):
            await asyncio.sleep(30)
            return await super().run_tests(files, label=label)

    client = make_client(sandbox=SlowSandbox([result(["test_greet"])]))
    wf = client.post("/api/v1/workflows", json={"requirements": "Build a greeter library."}).json()["workflow_id"]
    deadline = time.time() + 10
    while client.get(f"/api/v1/workflows/{wf}").json()["current_agent"] is None and time.time() < deadline:
        time.sleep(0.05)
    response = client.post(f"/api/v1/workflows/{wf}/cancel")
    assert response.status_code == 200
    detail = client.get(f"/api/v1/workflows/{wf}").json()
    assert detail["status"] == "cancelled"
    assert all(r["status"] != "running" for r in detail["agent_runs"])


def test_download_before_code_is_conflict(make_client):
    class Blocked(FakeProvider):
        async def generate(self, request, output_model):
            await asyncio.sleep(30)

    client = make_client(provider=Blocked(default_responses()))
    wf = client.post("/api/v1/workflows", json={"requirements": "Build a greeter library."}).json()["workflow_id"]
    assert client.get(f"/api/v1/workflows/{wf}/download").status_code == 409
    client.post(f"/api/v1/workflows/{wf}/cancel")


def test_websocket_streams_events(make_client):
    gate = asyncio.Event()

    class Gated(FakeProvider):
        async def generate(self, request, output_model):
            if request.agent == "planner":
                await gate.wait()
            return await super().generate(request, output_model)

    provider = Gated(default_responses())
    client = make_client(provider=provider)
    wf = client.post("/api/v1/workflows", json={"requirements": "Build a greeter library."}).json()["workflow_id"]
    with client.websocket_connect(f"/api/v1/workflows/{wf}/stream") as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot"
        client.portal.call(gate.set)
        seen = []
        while True:
            message = ws.receive_json()
            if message["type"] == "event":
                seen.append(message["event"]["type"])
                if message["event"]["type"] == "workflow.status":
                    break
    assert "agent.started" in seen and "decision" in seen
    assert seen[-1] == "workflow.status"


def test_persisted_workflows_survive_restart(settings, make_client):
    client = make_client()
    wf = client.post("/api/v1/workflows", json={"requirements": "Build a greeter library."}).json()["workflow_id"]
    wait_for(client, wf)
    client.__exit__(None, None, None)

    restarted = make_client()
    detail = restarted.get(f"/api/v1/workflows/{wf}").json()
    assert detail["status"] == "completed"
    assert restarted.get(f"/api/v1/workflows/{wf}/code").json()["files"]


@pytest.mark.sandbox
def test_end_to_end_scripted_with_real_sandbox(settings):
    """Scripted agents + real sandboxed pytest: buggy code is caught, fixed and approved."""
    with TestClient(create_app(settings)) as client:
        wf = client.post(
            "/api/v1/workflows",
            json={"requirements": "Build a descriptive statistics module.", "model_preset": "scripted-demo"},
        ).json()["workflow_id"]
        detail = wait_for(client, wf, timeout=120)
        tests = client.get(f"/api/v1/workflows/{wf}/tests").json()

    assert detail["status"] == "completed", detail.get("termination_reason")
    first, last = tests["history"][0], tests["history"][-1]
    assert first["status"] == "failed" and first["failed"] > 0
    assert any(c["name"] == "test_median_odd_unsorted" and c["status"] == "failed" for c in first["cases"])
    assert last["status"] == "passed" and last["passed"] == last["total"] == 7
    assert last["coverage_percent"] == 100.0
    assert [i["outcome"] for i in detail["iterations"]] == ["test_and_review_failure", "success"]
