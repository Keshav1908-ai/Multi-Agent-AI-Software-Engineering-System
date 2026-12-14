"""Tester agent: writes pytest suites and executes them in the sandbox."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.agents.base import AgentCall, BaseAgent, render_files, render_plan
from app.config.settings import ModelPreset
from app.core.errors import AgentError, SandboxError, ValidationError
from app.execution.files import is_test_path, normalize_path
from app.execution.junit import parse_coverage, parse_junit
from app.execution.sandbox import ExecutionResult, Sandbox
from app.schemas.agents import TesterOutput
from app.schemas.workflow import TestReport

SYSTEM_PROMPT = """You are the Tester in a team of AI software engineering agents. You write \
pytest test suites that verify the Developer's code against the requirements, and the \
system runs them in an offline sandbox and reports real results back to the Developer.

Environment: Python {python}, pytest, and only these packages: {packages}. No network, no \
subprocesses, no files outside the project (use the tmp_path fixture for files). Tests \
import project modules from the project root (e.g. `from inventory.service import add_item`).

Write tests from the requirements and plan, not from the implementation's current \
behaviour: a test must fail when a requirement is not met. Cover normal cases, edge cases \
and error handling, with unit tests per module and at least one integration test that \
exercises components together when there is more than one module. Use descriptive test \
names, keep each test independent and deterministic, and avoid sleeping or timing-based \
assertions. All files go under tests/ and test modules are named test_*.py.

When the Developer disputes a test, accept the dispute only if the test truly contradicts \
the requirements; otherwise keep the test and explain why."""


@dataclass
class TesterResult:
    __test__ = False  # not a pytest test class

    test_files: dict[str, str]
    test_cases: list[dict]
    report: TestReport
    call: AgentCall[TesterOutput] | None = None
    resolutions: list[dict] = field(default_factory=list)
    regenerated: bool = True
    rejected: list[str] = field(default_factory=list)


def build_report(iteration: int, result: ExecutionResult, *, regenerated: bool) -> TestReport:
    cases = parse_junit(result.junit_xml)
    passed = sum(c.status == "passed" for c in cases)
    failed = sum(c.status == "failed" for c in cases)
    errors = sum(c.status == "error" for c in cases)
    skipped = sum(c.status == "skipped" for c in cases)

    if result.timed_out:
        status, summary = "execution_error", "Test run exceeded the sandbox time limit."
    elif result.exit_code == 0 and cases:
        status, summary = "passed", f"All {len(cases)} tests passed."
    elif result.exit_code == 1 and cases:
        status, summary = "failed", f"{failed + errors} of {len(cases)} tests failed."
    elif result.exit_code == 5:
        status, summary = "execution_error", "No tests were collected."
    elif result.exit_code == 2:
        status, summary = "execution_error", "Test collection failed (import or syntax error)."
    else:
        status = "execution_error"
        summary = f"Test process exited abnormally (exit code {result.exit_code})."

    return TestReport(
        iteration=iteration,
        status=status,
        total=len(cases),
        passed=passed,
        failed=failed,
        errors=errors,
        skipped=skipped,
        exit_code=result.exit_code,
        timed_out=result.timed_out,
        duration_ms=result.duration_ms,
        stdout=result.stdout,
        stderr=result.stderr,
        command=result.command,
        coverage_percent=parse_coverage(result.coverage_json),
        cases=cases,
        summary=summary,
        generated_by_tester=regenerated,
    )


class TesterAgent(BaseAgent[TesterOutput]):
    __test__ = False  # not a pytest test class

    name = "tester"
    output_model = TesterOutput

    def __init__(
        self,
        providers,
        sandbox: Sandbox,
        *,
        packages: list[str],
        python_version: str,
        output_retries: int = 1,
    ):
        super().__init__(providers, output_retries=output_retries)
        self.sandbox = sandbox
        self.system_prompt = SYSTEM_PROMPT.format(
            python=python_version, packages=", ".join(packages) or "none"
        )

    def build_prompt(
        self,
        *,
        requirements: str,
        plan: dict,
        code_files: dict[str, str],
        existing_tests: dict[str, str],
        disputes: list[dict],
    ) -> str:
        parts = [
            f"<requirement>\n{requirements}\n</requirement>",
            f"<plan>\n{render_plan(plan)}\n</plan>",
            f"<source>\n{render_files(code_files)}\n</source>",
        ]
        if existing_tests and disputes:
            parts.append(f"<current_tests>\n{render_files(existing_tests)}\n</current_tests>")
            lines = "\n".join(f"- {d['test_name']}: {d['reason']}" for d in disputes)
            parts.append(
                "The Developer disputes these tests:\n"
                f"{lines}\n\nResolve every dispute in dispute_resolutions and return the complete "
                "test suite (all test files, corrected where a dispute is accepted)."
            )
        else:
            parts.append("Write the complete pytest suite for this project.")
        return "\n\n".join(parts)

    async def run(
        self,
        *,
        requirements: str,
        plan: dict,
        code_files: dict[str, str],
        existing_tests: dict[str, str],
        existing_cases: list[dict],
        disputes: list[dict],
        iteration: int,
        preset: ModelPreset,
    ) -> TesterResult:
        regenerate = not existing_tests or bool(disputes)
        call: AgentCall[TesterOutput] | None = None
        rejected: list[str] = []
        resolutions: list[dict] = []
        test_cases = existing_cases

        if regenerate:
            prompt = self.build_prompt(
                requirements=requirements,
                plan=plan,
                code_files=code_files,
                existing_tests=existing_tests,
                disputes=disputes,
            )
            call = await self._generate(prompt, preset)
            test_files: dict[str, str] = {}
            for generated in call.output.test_files:
                try:
                    path = normalize_path(generated.path)
                except ValidationError as exc:
                    rejected.append(f"{generated.path}: {exc.message}")
                    continue
                if not is_test_path(path) or not path.endswith(".py"):
                    rejected.append(f"{path}: test files must be Python files under tests/")
                    continue
                test_files[path] = generated.content
            if not any(p.rsplit("/", 1)[-1].startswith("test_") for p in test_files):
                raise AgentError(self.name, "No valid test_*.py files were generated.", kind="empty_output")
            test_cases = [c.model_dump() for c in call.output.test_cases]
            resolutions = [r.model_dump() for r in call.output.dispute_resolutions]
        else:
            test_files = dict(existing_tests)

        project = {p: c for p, c in code_files.items() if not is_test_path(p)}
        project.update(test_files)
        try:
            result = await self.sandbox.run_tests(project, label=f"it{iteration}")
            report = build_report(iteration, result, regenerated=regenerate)
        except ValidationError as exc:
            report = TestReport(
                iteration=iteration,
                status="execution_error",
                summary=f"Project rejected by the sandbox: {exc.message}",
                stderr=exc.message,
                generated_by_tester=regenerate,
            )
        except SandboxError as exc:
            report = TestReport(
                iteration=iteration,
                status="infrastructure_error",
                summary=f"Sandbox failure: {exc}",
                stderr=str(exc),
                generated_by_tester=regenerate,
            )

        return TesterResult(
            test_files=test_files,
            test_cases=test_cases,
            report=report,
            call=call,
            resolutions=resolutions,
            regenerated=regenerate,
            rejected=rejected,
        )
