"""Real sandbox execution and isolation tests (start actual child processes)."""

from __future__ import annotations

import os
import sys
import textwrap

import pytest

from app.agents.tester import build_report
from app.execution.junit import parse_junit
from app.execution.sandbox import ProcessSandbox

pytestmark = pytest.mark.sandbox

MODULE = "def add(a, b):\n    return a + b\n"


@pytest.fixture
def sandbox(tmp_path):
    return ProcessSandbox(
        runs_dir=tmp_path / "runs",
        timeout_seconds=20,
        memory_mb=512,
        max_output_bytes=20_000,
        max_files=20,
        max_file_bytes=100_000,
    )


def project(test_body: str) -> dict[str, str]:
    return {"calc.py": MODULE, "tests/test_calc.py": "import pytest\nfrom calc import add\n\n" + textwrap.dedent(test_body)}


def statuses(res) -> dict[str, str]:
    return {c.name: c.status for c in parse_junit(res.junit_xml)}


async def test_passing_and_failing_tests_are_reported(sandbox):
    res = await sandbox.run_tests(
        project(
            """
            def test_ok():
                assert add(1, 2) == 3

            def test_bad():
                assert add(1, 2) == 4
            """
        ),
        label="t",
    )
    report = build_report(0, res, regenerated=True)
    assert res.exit_code == 1
    assert statuses(res) == {"test_ok": "passed", "test_bad": "failed"}
    assert report.status == "failed" and report.passed == 1 and report.failed == 1
    assert report.coverage_percent == 100.0
    assert "1 failed, 1 passed" in res.stdout


async def test_policy_blocks_dangerous_operations(sandbox, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-leak")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    res = await sandbox.run_tests(
        project(
            f"""
            import os, socket, subprocess, sqlite3

            def test_network_blocked():
                with pytest.raises(PermissionError):
                    socket.create_connection(("example.com", 80), timeout=2)

            def test_dns_blocked():
                with pytest.raises(PermissionError):
                    socket.getaddrinfo("example.com", 443)

            def test_subprocess_blocked():
                with pytest.raises(PermissionError):
                    subprocess.run([{sys.executable!r}, "-c", "print(1)"])

            def test_os_system_blocked():
                with pytest.raises(PermissionError):
                    os.system("echo hi")

            def test_read_outside_blocked():
                with pytest.raises(PermissionError):
                    open({str(outside)!r}).read()

            def test_write_outside_blocked():
                with pytest.raises(PermissionError):
                    open({str(tmp_path / 'escape.txt')!r}, "w")

            def test_delete_outside_blocked():
                with pytest.raises(PermissionError):
                    os.remove({str(outside)!r})

            def test_sqlite_file_outside_blocked():
                with pytest.raises(PermissionError):
                    sqlite3.connect({str(tmp_path / 'x.db')!r})

            def test_sqlite_memory_allowed():
                con = sqlite3.connect(":memory:")
                assert con.execute("select 1").fetchone() == (1,)

            def test_environment_is_scrubbed():
                assert "ANTHROPIC_API_KEY" not in os.environ

            def test_workspace_writes_allowed(tmp_path):
                (tmp_path / "f.txt").write_text("ok")
                assert (tmp_path / "f.txt").read_text() == "ok"

            def test_loopback_testclient_allowed():
                from fastapi import FastAPI
                from fastapi.testclient import TestClient
                app = FastAPI()

                @app.get("/")
                def root():
                    return {{"ok": True}}

                assert TestClient(app).get("/").json() == {{"ok": True}}
            """
        ),
        label="policy",
    )
    results = statuses(res)
    assert results and all(s == "passed" for s in results.values()), (results, res.stdout[-3000:])
    assert outside.read_text() == "secret"
    assert not (tmp_path / "escape.txt").exists()


async def test_timeout_kills_runaway_code(tmp_path):
    sandbox = ProcessSandbox(
        runs_dir=tmp_path / "runs", timeout_seconds=4, memory_mb=512,
        max_output_bytes=10_000, max_files=10, max_file_bytes=10_000,
    )
    res = await sandbox.run_tests(project("def test_spin():\n    while True:\n        pass\n"), label="spin")
    assert res.timed_out
    assert res.duration_ms < 15_000
    assert build_report(0, res, regenerated=True).status == "execution_error"


async def test_memory_limit(sandbox):
    res = await sandbox.run_tests(
        project(
            """
            def test_allocate_too_much():
                with pytest.raises(MemoryError):
                    blob = bytearray(2 * 1024 ** 3)
            """
        ),
        label="mem",
    )
    assert statuses(res) == {"test_allocate_too_much": "passed"}, res.stdout[-2000:]


async def test_collection_error_reported(sandbox):
    files = {"calc.py": "def add(a, b)\n    return a + b\n", "tests/test_calc.py": "from calc import add\n\ndef test_a():\n    assert add(1, 1) == 2\n"}
    res = await sandbox.run_tests(files, label="syntax")
    report = build_report(0, res, regenerated=True)
    assert report.status in ("execution_error", "failed")
    assert "SyntaxError" in res.stdout + res.stderr


async def test_output_is_capped(sandbox):
    res = await sandbox.run_tests(
        project("def test_noisy():\n    print('x' * 200_000)\n    assert False\n"), label="noisy"
    )
    assert len(res.stdout) < 25_000
    assert "truncated" in res.stdout


async def test_workspace_is_removed(sandbox, tmp_path):
    await sandbox.run_tests(project("def test_ok():\n    assert True\n"), label="clean")
    assert not any((tmp_path / "runs").iterdir())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows job object specific")
async def test_windows_job_limits_applied(sandbox):
    res = await sandbox.run_tests(project("def test_ok():\n    assert True\n"), label="job")
    assert "job_single_process" in res.limits


def test_runner_has_no_third_party_imports_at_top():
    from app.execution import guard_runner

    source = open(guard_runner.__file__, encoding="utf-8").read().split("def main")[0]
    assert "import pytest" not in source
    assert os.path.basename(guard_runner.__file__) == "guard_runner.py"
