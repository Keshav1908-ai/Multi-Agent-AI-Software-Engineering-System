"""Isolated execution of generated projects and their tests.

Generated code never runs inside the API process. Each run gets a fresh
workspace directory and a separate Python interpreter started in isolated
mode (``-I``) with a scrubbed environment (no API keys or user variables).
Inside the child, :mod:`app.execution.guard_runner` installs an audit hook
that blocks networking, process creation, native library loading and file
access outside the workspace. The parent applies OS resource limits
(:mod:`app.execution.limits`), enforces a wall-clock timeout that kills the
whole process tree, and caps captured output.

This is process-level isolation. It is designed to contain mistakes and
casual misuse by generated code, not a determined attacker with a kernel or
interpreter exploit; see the README's security section.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

from app.core.errors import SandboxError
from app.execution.files import INTERNAL_DIR, check_limits, write_project
from app.execution.limits import Limits, ProcessLimiter

logger = logging.getLogger(__name__)

RUNNER = Path(__file__).with_name("guard_runner.py")

PYTEST_INI = """[pytest]
pythonpath = .
testpaths = tests
asyncio_default_fixture_loop_scope = function
"""

COVERAGERC = f"""[run]
data_file = {INTERNAL_DIR}/.coverage
omit =
    tests/*
    {INTERNAL_DIR}/*
"""


@dataclass
class ExecutionResult:
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool
    duration_ms: int
    command: str
    junit_xml: str | None = None
    coverage_json: str | None = None
    limits: list[str] = field(default_factory=list)


class Sandbox(ABC):
    @abstractmethod
    async def run_tests(self, files: dict[str, str], *, label: str) -> ExecutionResult:
        """Materialise ``files`` and run their pytest suite in isolation."""

    def describe(self) -> dict:
        return {"type": self.__class__.__name__}


class _CappedReader(threading.Thread):
    def __init__(self, stream, limit: int):
        super().__init__(daemon=True)
        self._stream = stream
        self._limit = limit
        self._chunks: list[bytes] = []
        self._size = 0
        self.truncated = False

    def run(self) -> None:
        while True:
            chunk = self._stream.read(8192)
            if not chunk:
                break
            if self._size < self._limit:
                keep = chunk[: self._limit - self._size]
                self._chunks.append(keep)
                self._size += len(keep)
                if len(keep) < len(chunk):
                    self.truncated = True
            else:
                self.truncated = True

    def text(self) -> str:
        out = b"".join(self._chunks).decode("utf-8", errors="replace")
        if self.truncated:
            out += "\n...[output truncated by sandbox]"
        return out


class ProcessSandbox(Sandbox):
    def __init__(
        self,
        *,
        runs_dir: Path,
        timeout_seconds: float,
        memory_mb: int,
        max_output_bytes: int,
        max_files: int,
        max_file_bytes: int,
        python: str | None = None,
        keep_runs: bool = False,
    ):
        self.runs_dir = Path(runs_dir)
        self.timeout = timeout_seconds
        self.memory_mb = memory_mb
        self.max_output = max_output_bytes
        self.max_files = max_files
        self.max_file_bytes = max_file_bytes
        self.python, self.site_dirs = _resolve_interpreter(python)
        self.keep_runs = keep_runs
        self._read_roots: list[str] | None = None
        self._custom_python = python is not None

    def describe(self) -> dict:
        return {
            "type": "process",
            "python": self.python,
            "timeout_seconds": self.timeout,
            "memory_mb": self.memory_mb,
            "controls": [
                "separate interpreter (-I isolated mode)",
                "scrubbed environment (no secrets)",
                "per-run workspace",
                "audit-hook policy: no network except loopback, no subprocesses, "
                "no ctypes, no file access outside workspace",
                "OS limits: memory, CPU time, single process (Windows job) / rlimits (POSIX)",
                "wall-clock timeout with process-tree kill",
                "output size cap",
            ],
        }

    # -- helpers -------------------------------------------------------------
    def _python_roots(self) -> list[str]:
        if self._read_roots is not None:
            return self._read_roots
        if not self._custom_python:
            roots = {sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix}
            for key in ("stdlib", "platstdlib", "purelib", "platlib"):
                roots.add(sysconfig.get_path(key))
        else:
            probe = (
                "import sys,sysconfig,json;"
                "print(json.dumps([sys.prefix,sys.base_prefix,sys.exec_prefix,sys.base_exec_prefix]"
                "+[sysconfig.get_path(k) for k in ('stdlib','platstdlib','purelib','platlib')]))"
            )
            out = subprocess.run([self.python, "-I", "-c", probe], capture_output=True, text=True, timeout=30)
            if out.returncode != 0:
                raise SandboxError(f"Sandbox interpreter {self.python!r} is not usable: {out.stderr}")
            roots = set(json.loads(out.stdout))
        self._read_roots = sorted(r for r in roots if r)
        return self._read_roots

    def _environment(self, workdir: Path) -> dict[str, str]:
        tmp = str(workdir / INTERNAL_DIR / "tmp")
        env = {
            "PATH": str(Path(self.python).parent),
            "TEMP": tmp,
            "TMP": tmp,
            "TMPDIR": tmp,
            "HOME": str(workdir),
            "USERPROFILE": str(workdir),
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "NO_COLOR": "1",
            "PYTHONHASHSEED": "0",
            "LANG": "C.UTF-8",
        }
        if sys.platform == "win32":
            for key in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE"):
                if os.environ.get(key):
                    env[key] = os.environ[key]
        return env

    # -- public API ------------------------------------------------------------
    async def run_tests(self, files: dict[str, str], *, label: str) -> ExecutionResult:
        check_limits(files, max_files=self.max_files, max_file_bytes=self.max_file_bytes)
        return await asyncio.to_thread(self._run_sync, files, label)

    def _run_sync(self, files: dict[str, str], label: str) -> ExecutionResult:
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        workdir = Path(tempfile.mkdtemp(prefix=f"{label}_{uuid.uuid4().hex[:6]}_", dir=self.runs_dir)).resolve()
        try:
            return self._execute(workdir, files)
        finally:
            if not self.keep_runs:
                shutil.rmtree(workdir, ignore_errors=True)

    def _execute(self, workdir: Path, files: dict[str, str]) -> ExecutionResult:
        write_project(workdir, files)
        internal = workdir / INTERNAL_DIR
        (internal / "tmp").mkdir(parents=True, exist_ok=True)
        (workdir / "pytest.ini").write_text(PYTEST_INI, encoding="utf-8")
        (workdir / ".coveragerc").write_text(COVERAGERC, encoding="utf-8")

        junit = internal / "junit.xml"
        cov = internal / "coverage.json"
        pytest_args = [
            "tests",
            "-q",
            "--color=no",
            "--tb=short",
            "-p", "no:cacheprovider",
            "-p", "pytest_asyncio.plugin",
            "-p", "anyio.pytest_plugin",
            "-p", "pytest_cov.plugin",
            "--rootdir", str(workdir),
            "-c", str(workdir / "pytest.ini"),
            f"--junitxml={junit}",
            "-o", "junit_family=xunit2",
            "-W", "ignore::pytest.PytestAssertRewriteWarning",
            "--cov=.",
            f"--cov-report=json:{cov}",
        ]
        config = {
            "workdir": str(workdir),
            "read_roots": self._python_roots() + self.site_dirs,
            "site_dirs": self.site_dirs,
            "pytest_args": pytest_args,
            "coverage": True,
        }
        config_path = internal / "config.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")

        cmd = [self.python, "-I", "-B", "-X", "utf8", str(RUNNER), str(config_path)]
        limiter = ProcessLimiter(
            Limits(memory_mb=self.memory_mb, cpu_seconds=max(1, int(self.timeout)))
        )
        start = time.monotonic()
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=workdir,
                env=self._environment(workdir),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                **limiter.popen_kwargs(),
            )
        except OSError as exc:
            raise SandboxError(f"Could not start sandbox interpreter: {exc}") from exc

        try:
            try:
                limiter.attach(proc)
            except OSError as exc:
                proc.kill()
                proc.wait()
                raise SandboxError(f"Could not apply sandbox resource limits: {exc}") from exc

            out_reader = _CappedReader(proc.stdout, self.max_output)
            err_reader = _CappedReader(proc.stderr, self.max_output)
            out_reader.start()
            err_reader.start()
            try:
                proc.stdin.write(b"go\n")
                proc.stdin.close()
            except OSError:
                pass

            timed_out = False
            try:
                proc.wait(timeout=self.timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                limiter.kill(proc)
                proc.wait()
            out_reader.join(timeout=5)
            err_reader.join(timeout=5)
        finally:
            limiter.close()

        duration_ms = int((time.monotonic() - start) * 1000)
        # Hide host paths from reports shown to users and fed back to agents.
        stdout = _redact(out_reader.text(), workdir)
        stderr = _redact(err_reader.text(), workdir)
        if timed_out:
            stderr += f"\n[sandbox] killed after exceeding the {self.timeout:.0f}s time limit"

        return ExecutionResult(
            exit_code=proc.returncode,
            stdout=stdout,
            stderr=stderr,
            timed_out=timed_out,
            duration_ms=duration_ms,
            command="pytest " + " ".join(pytest_args[:4]) + " (sandboxed)",
            junit_xml=_read_capped(junit, 2_000_000),
            coverage_json=_read_capped(cov, 2_000_000),
            limits=limiter.enforced,
        )


def _resolve_interpreter(python: str | None) -> tuple[str, list[str]]:
    """Pick the interpreter for sandbox runs.

    By default the backend's own environment is reused (so pytest and the
    advertised packages are available). On Windows a venv ``python.exe`` is a
    launcher that spawns the real interpreter, which the single-process job
    limit forbids, so the base interpreter is launched directly and the venv's
    site-packages are added explicitly by the guard runner.
    """
    if python:
        return python, []
    site_dirs: list[str] = []
    exe = sys.executable
    if sys.prefix != sys.base_prefix:
        site_dirs = sorted({sysconfig.get_path("purelib"), sysconfig.get_path("platlib")})
        if sys.platform == "win32":
            exe = getattr(sys, "_base_executable", sys.executable)
    return exe, site_dirs


def _redact(text: str, workdir: Path) -> str:
    for variant in {str(workdir), str(workdir).replace("\\", "/")}:
        text = text.replace(variant, "<workspace>")
    return text


def _read_capped(path: Path, limit: int) -> str | None:
    try:
        if not path.is_file() or path.stat().st_size > limit:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
