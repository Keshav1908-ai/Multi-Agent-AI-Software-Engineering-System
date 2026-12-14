"""Reviewer agent: independent code review with an explicit approval decision."""

from __future__ import annotations

from app.agents.base import AgentCall, BaseAgent, render_files, render_plan
from app.config.settings import ModelPreset
from app.schemas.agents import ReviewerOutput
from app.schemas.workflow import ReviewReport

SYSTEM_PROMPT = """You are the Reviewer in a team of AI software engineering agents. You \
review the Developer's Python source independently of the test results: passing tests \
never imply approval.

Evaluate correctness (logic errors, edge cases, error handling), readability, \
maintainability (structure, duplication, naming), security (injection, unsafe \
deserialisation, hardcoded secrets, path traversal, weak hashing of passwords, missing \
input validation), adherence to Python standards (PEP 8, type hints, docstrings) and \
compliance with every requirement in the plan.

Report concrete findings with file, line (from the numbered listing), severity and an \
actionable suggestion. Severity guide: critical = broken core behaviour or exploitable \
vulnerability; high = a requirement is not met or a likely bug; medium = should fix; \
low/info = polish. Score each dimension 1-10.

Approve only when every requirement is met and there are no critical or high findings. \
Do not reject for stylistic preferences alone; reserve rejection for issues worth another \
development iteration."""

BLOCKING_SEVERITIES = {"critical", "high"}
MIN_SCORE = 4


class ReviewerAgent(BaseAgent[ReviewerOutput]):
    name = "reviewer"
    output_model = ReviewerOutput
    system_prompt = SYSTEM_PROMPT

    def build_prompt(
        self,
        *,
        requirements: str,
        plan: dict,
        code_files: dict[str, str],
        previous: dict | None,
        iteration: int,
    ) -> str:
        parts = [
            f"<requirement>\n{requirements}\n</requirement>",
            f"<plan>\n{render_plan(plan)}\n</plan>",
            f"<source>\n{render_files(code_files, numbered=True)}\n</source>",
        ]
        if previous:
            findings = "\n".join(
                f"- [{f['severity']}] {f['file']}:{f.get('line') or '-'} {f['message']}"
                for f in previous.get("findings", [])
            ) or "(none)"
            parts.append(
                f"Review round {iteration}. Your previous review ({previous['decision']}) raised:\n"
                f"{findings}\n\nVerify whether each was resolved and look for regressions."
            )
        else:
            parts.append(f"Review round {iteration}. Review the code.")
        return "\n\n".join(parts)

    async def run(
        self,
        *,
        requirements: str,
        plan: dict,
        code_files: dict[str, str],
        previous: dict | None,
        iteration: int,
        preset: ModelPreset,
    ) -> tuple[ReviewReport, AgentCall[ReviewerOutput]]:
        prompt = self.build_prompt(
            requirements=requirements,
            plan=plan,
            code_files=code_files,
            previous=previous,
            iteration=iteration,
        )
        call = await self._generate(prompt, preset)
        return apply_policy(call.output, iteration), call


def apply_policy(output: ReviewerOutput, iteration: int) -> ReviewReport:
    """Enforce the approval policy on top of the model's own decision."""
    notes: list[str] = []
    decision = output.decision
    blocking = [f for f in output.findings if f.severity in BLOCKING_SEVERITIES]
    if decision == "approved" and blocking:
        decision = "rejected"
        notes.append(f"Overridden to rejected: {len(blocking)} critical/high finding(s) remain.")
    low_scores = {k: v for k, v in output.scores.model_dump().items() if v < MIN_SCORE}
    if decision == "approved" and low_scores:
        decision = "rejected"
        notes.append(f"Overridden to rejected: scores below {MIN_SCORE}: {low_scores}.")
    missing = [r for r in output.requirement_coverage if r.status == "missing"]
    if decision == "approved" and missing:
        decision = "rejected"
        notes.append(
            "Overridden to rejected: requirements marked missing: "
            + ", ".join(r.requirement_id for r in missing)
        )
    return ReviewReport(
        iteration=iteration,
        decision=decision,
        reviewer_decision=output.decision,
        summary=output.summary,
        scores=output.scores.model_dump(),
        findings=[f.model_dump() for f in output.findings],
        strengths=output.strengths,
        requirement_coverage=[r.model_dump() for r in output.requirement_coverage],
        policy_notes=notes,
    )
