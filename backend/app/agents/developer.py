"""Developer agent: generates source files and revises them from feedback."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.agents.base import AgentCall, BaseAgent, render_files, render_plan, truncate
from app.config.settings import ModelPreset
from app.core.errors import AgentError, ValidationError
from app.execution.files import is_test_path, normalize_path
from app.schemas.agents import DeveloperOutput

SYSTEM_PROMPT = """You are the Developer in a team of AI software engineering agents. You \
implement the Planner's plan as a working Python {python} project, and later revise it \
using feedback from the Tester (real pytest results) and the Reviewer (code review).

Environment: the code is executed offline in a sandbox with only the standard library and \
these packages: {packages}. No network, no subprocesses, no files outside the project. \
Module imports are resolved from the project root, so `from inventory.models import Item` \
works for inventory/models.py (include __init__.py files for packages).

Rules:
- Return complete file contents for every file you create or update; never partial snippets \
or placeholders such as "TODO" or "...".
- Never write files under tests/; the Tester owns them. You may dispute a test in \
test_disputes only if it contradicts the requirements, with evidence.
- Write clear, idiomatic, typed code with docstrings for public functions, input validation \
and explicit error handling. Do not hardcode secrets.
- On a correction round, change only what the feedback requires, keep the public interface \
the tests use stable, and explain how each feedback item was handled."""


@dataclass
class DeveloperResult:
    call: AgentCall[DeveloperOutput]
    files: dict[str, str]
    changed: list[str]
    deleted: list[str]
    rejected: list[str] = field(default_factory=list)


class DeveloperAgent(BaseAgent[DeveloperOutput]):
    name = "developer"
    output_model = DeveloperOutput

    def __init__(self, providers, *, packages: list[str], python_version: str, output_retries: int = 1):
        super().__init__(providers, output_retries=output_retries)
        self.system_prompt = SYSTEM_PROMPT.format(
            python=python_version, packages=", ".join(packages) or "none"
        )

    def build_prompt(
        self,
        *,
        requirements: str,
        plan: dict,
        files: dict[str, str],
        test_files: dict[str, str],
        feedback: str | None,
        iteration: int,
        history: list[dict],
    ) -> str:
        parts = [
            f"<requirement>\n{requirements}\n</requirement>",
            f"<plan>\n{render_plan(plan)}\n</plan>",
        ]
        if feedback is None:
            parts.append("Implement the complete project described by the plan. Use action \"create\" for every file.")
            return "\n\n".join(parts)

        parts.append(f"<current_source>\n{render_files(files)}\n</current_source>")
        parts.append(
            f"<tests_owned_by_tester>\n{truncate(render_files(test_files), 12000)}\n</tests_owned_by_tester>"
        )
        if history:
            lines = [
                f"- iteration {h['iteration']}: {h['outcome']} "
                f"(tests {h.get('tests_passed', 0)}/{h.get('tests_total', 0)}, review {h.get('review_decision')})"
                for h in history
            ]
            parts.append("Previous iterations:\n" + "\n".join(lines))
        parts.append(f"## Feedback to address (correction round {iteration})\n\n{feedback}")
        parts.append(
            "Return only the files you change (action \"update\", \"create\" or \"delete\"), "
            "each with its complete new content."
        )
        return "\n\n".join(parts)

    async def run(
        self,
        *,
        requirements: str,
        plan: dict,
        files: dict[str, str],
        test_files: dict[str, str],
        feedback: str | None,
        iteration: int,
        history: list[dict],
        preset: ModelPreset,
    ) -> DeveloperResult:
        prompt = self.build_prompt(
            requirements=requirements,
            plan=plan,
            files=files,
            test_files=test_files,
            feedback=feedback,
            iteration=iteration,
            history=history,
        )
        call = await self._generate(prompt, preset)
        return self.apply_changes(call, files)

    def apply_changes(self, call: AgentCall[DeveloperOutput], files: dict[str, str]) -> DeveloperResult:
        updated = dict(files)
        changed: list[str] = []
        deleted: list[str] = []
        rejected: list[str] = []
        for change in call.output.files:
            try:
                path = normalize_path(change.path)
            except ValidationError as exc:
                rejected.append(f"{change.path}: {exc.message}")
                continue
            if is_test_path(path):
                rejected.append(f"{path}: the Developer may not modify tests/")
                continue
            if change.action == "delete":
                if updated.pop(path, None) is not None:
                    deleted.append(path)
                continue
            if updated.get(path) != change.content:
                updated[path] = change.content
                changed.append(path)
        if not updated:
            raise AgentError(self.name, "The developer produced no source files.", kind="empty_output")
        return DeveloperResult(call=call, files=updated, changed=changed, deleted=deleted, rejected=rejected)
