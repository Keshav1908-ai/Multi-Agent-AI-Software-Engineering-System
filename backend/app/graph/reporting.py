"""Progress reporting hook passed to graph nodes through the run config.

LangGraph only surfaces state after a node finishes; the reporter lets nodes
announce when an agent starts, what it is doing and how long it took, so the
UI can show live agent activity. It is passed as
``config["configurable"]["reporter"]`` and is never part of the state.
"""

from __future__ import annotations

from typing import Any, Protocol

from langchain_core.runnables import RunnableConfig


class Reporter(Protocol):
    async def agent_started(self, agent: str, iteration: int, activity: str) -> str: ...

    async def agent_progress(self, run_id: str, activity: str) -> None: ...

    async def agent_finished(
        self,
        run_id: str,
        *,
        summary: str | None = None,
        model: str | None = None,
        usage: dict[str, int] | None = None,
        error: str | None = None,
    ) -> None: ...

    async def emit(
        self,
        type: str,
        message: str,
        *,
        agent: str | None = None,
        iteration: int | None = None,
        data: dict[str, Any] | None = None,
    ) -> None: ...


class NullReporter:
    async def agent_started(self, agent: str, iteration: int, activity: str) -> str:
        return f"{agent}-{iteration}"

    async def agent_progress(self, run_id: str, activity: str) -> None:
        return None

    async def agent_finished(self, run_id: str, **kwargs: Any) -> None:
        return None

    async def emit(self, type: str, message: str, **kwargs: Any) -> None:
        return None


def get_reporter(config: RunnableConfig | None) -> Reporter:
    if config:
        reporter = (config.get("configurable") or {}).get("reporter")
        if reporter is not None:
            return reporter
    return NullReporter()
