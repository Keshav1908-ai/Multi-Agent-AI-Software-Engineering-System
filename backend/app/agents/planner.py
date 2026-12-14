"""Planner agent: turns a natural-language requirement into a development plan."""

from __future__ import annotations

from app.agents.base import AgentCall, BaseAgent
from app.config.settings import ModelPreset
from app.schemas.agents import DevelopmentPlan

SYSTEM_PROMPT = """You are the Planner in a team of AI software engineering agents \
(Planner, Developer, Tester, Reviewer). You turn a user's software requirement into a \
concrete plan that the Developer implements and the Tester verifies.

The project is a Python {python} code base that must run and be tested with pytest in an \
offline sandbox: no network, no subprocesses, no database servers, no GUI. Only the \
standard library and these preinstalled packages are available: {packages}. When the \
requirement mentions infrastructure that is unavailable (a database server, external APIs, \
authentication providers), plan an equivalent that runs in-process (sqlite3 in-memory, \
dependency-injected fakes, hashing with hashlib) and record that in assumptions.

Keep the scope proportionate to the request: a small, complete, well-structured project \
beats a large unfinished one. Prefer at most about 8 source files. Do not plan test files; \
the Tester owns tests/. Every functional requirement needs an id that the Tester and \
Reviewer can reference."""


class PlannerAgent(BaseAgent[DevelopmentPlan]):
    name = "planner"
    output_model = DevelopmentPlan

    def __init__(self, providers, *, packages: list[str], python_version: str, output_retries: int = 1):
        super().__init__(providers, output_retries=output_retries)
        self.system_prompt = SYSTEM_PROMPT.format(
            python=python_version, packages=", ".join(packages) or "none"
        )

    async def run(self, requirements: str, preset: ModelPreset) -> AgentCall[DevelopmentPlan]:
        prompt = f"""Create the development plan for this requirement.

<requirement>
{requirements}
</requirement>

List the functional and non-functional requirements, a dependency-ordered task breakdown, \
the technologies used, every source file with its purpose, the entry point, the testing \
strategy, your assumptions and the main risks."""
        return await self._generate(prompt, preset)
