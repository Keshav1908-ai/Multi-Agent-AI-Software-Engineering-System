"""Workflow lifecycle: creation, asynchronous execution, tracking and persistence.

Each workflow runs as an ``asyncio`` task so API requests never block on agent
work. A semaphore bounds concurrent workflows; extra ones wait as ``pending``.
The LangGraph state streamed after every step is the source of truth for
results; agent start/finish events come from the reporter for live progress.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.config.settings import ModelPreset, Settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.logging import workflow_id_var
from app.graph.state import initial_state
from app.graph.workflow import recursion_limit
from app.schemas.workflow import AgentRun, WorkflowEvent, WorkflowStatus, utcnow
from app.services.events import EventBus
from app.services.store import WorkflowStore, validate_workflow_id

logger = logging.getLogger(__name__)

MAX_EVENTS = 1000


class WorkflowRecord(BaseModel):
    id: str
    requirements: str
    max_iterations: int
    preset: ModelPreset
    status: WorkflowStatus = WorkflowStatus.PENDING
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
    state: dict[str, Any] = Field(default_factory=dict)
    agent_runs: list[AgentRun] = Field(default_factory=list)
    events: list[WorkflowEvent] = Field(default_factory=list)
    event_seq: int = 0

    @property
    def active_agents(self) -> list[str]:
        return [r.agent for r in self.agent_runs if r.status == "running"]

    @property
    def iteration_count(self) -> int:
        return int(self.state.get("iteration_count", 0))


class WorkflowReporter:
    """Implements :class:`app.graph.reporting.Reporter` for one workflow."""

    def __init__(self, manager: "WorkflowManager", record: WorkflowRecord):
        self._manager = manager
        self._record = record

    async def agent_started(self, agent: str, iteration: int, activity: str) -> str:
        run = AgentRun(
            id=uuid.uuid4().hex[:10],
            agent=agent,
            iteration=iteration,
            status="running",
            activity=activity,
            started_at=utcnow(),
        )
        self._record.agent_runs.append(run)
        self._manager._event(self._record, "agent.started", activity, agent=agent, iteration=iteration,
                             data={"run_id": run.id})
        return run.id

    async def agent_progress(self, run_id: str, activity: str) -> None:
        run = self._find(run_id)
        if run:
            run.activity = activity
            self._manager._event(self._record, "agent.progress", activity, agent=run.agent,
                                 iteration=run.iteration, data={"run_id": run_id})

    async def agent_finished(self, run_id: str, *, summary=None, model=None, usage=None, error=None) -> None:
        run = self._find(run_id)
        if not run:
            return
        run.finished_at = utcnow()
        run.duration_ms = int((run.finished_at - run.started_at).total_seconds() * 1000)
        run.status = "failed" if error else "succeeded"
        run.summary = summary
        run.error = error
        run.model = model
        if usage:
            run.input_tokens = usage.get("input_tokens", 0)
            run.output_tokens = usage.get("output_tokens", 0)
        kind = "agent.failed" if error else "agent.completed"
        self._manager._event(
            self._record, kind, error or summary or "done", agent=run.agent, iteration=run.iteration,
            data={"run_id": run_id, "duration_ms": run.duration_ms},
        )
        self._manager._persist(self._record)

    async def emit(self, type: str, message: str, *, agent=None, iteration=None, data=None) -> None:
        self._manager._event(self._record, type, message, agent=agent, iteration=iteration, data=data or {})

    def _find(self, run_id: str) -> AgentRun | None:
        return next((r for r in reversed(self._record.agent_runs) if r.id == run_id), None)


class WorkflowManager:
    def __init__(self, settings: Settings, graph, store: WorkflowStore, bus: EventBus):
        self.settings = settings
        self.graph = graph
        self.store = store
        self.bus = bus
        self._records: dict[str, WorkflowRecord] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_workflows)

    # ---------------------------------------------------------------- lifecycle
    def load(self) -> None:
        for data in self.store.load_all():
            try:
                record = WorkflowRecord.model_validate(data)
            except Exception:  # noqa: BLE001 - skip corrupt records, keep starting up
                logger.exception("skipping invalid workflow record")
                continue
            if not record.status.terminal:
                record.status = WorkflowStatus.ERROR
                record.error = "Interrupted by a server restart."
                record.completed_at = utcnow()
                for run in record.agent_runs:
                    if run.status == "running":
                        run.status = "failed"
                        run.error = "Interrupted by a server restart."
                self._persist(record)
            self._records[record.id] = record
        logger.info("loaded workflows", extra={"count": len(self._records)})

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    # ------------------------------------------------------------------ queries
    def get(self, workflow_id: str) -> WorkflowRecord:
        validate_workflow_id(workflow_id)
        record = self._records.get(workflow_id)
        if record is None:
            raise NotFoundError(f"Workflow {workflow_id!r} not found.")
        return record

    def list(self, limit: int = 50, status: WorkflowStatus | None = None) -> list[WorkflowRecord]:
        records = sorted(self._records.values(), key=lambda r: r.created_at, reverse=True)
        if status:
            records = [r for r in records if r.status == status]
        return records[:limit]

    def all(self) -> list[WorkflowRecord]:
        return list(self._records.values())

    @property
    def active_count(self) -> int:
        return sum(1 for r in self._records.values() if not r.status.terminal)

    # ----------------------------------------------------------------- commands
    async def start(self, requirements: str, max_iterations: int, preset_id: str | None) -> WorkflowRecord:
        text = (requirements or "").strip()
        if len(text) < 10:
            raise ValidationError("Requirements must be at least 10 characters long.")
        if len(text) > self.settings.max_requirement_chars:
            raise ValidationError(
                f"Requirements must be at most {self.settings.max_requirement_chars} characters."
            )
        if not 0 <= max_iterations <= self.settings.max_iterations_limit:
            raise ValidationError(
                f"max_iterations must be between 0 and {self.settings.max_iterations_limit}."
            )
        try:
            preset = self.settings.get_preset(preset_id)
        except KeyError as exc:
            raise ValidationError(f"Unknown model preset {preset_id!r}.") from exc

        record = WorkflowRecord(
            id=f"wf_{uuid.uuid4().hex[:12]}",
            requirements=text,
            max_iterations=max_iterations,
            preset=preset,
        )
        record.state = dict(
            initial_state(
                workflow_id=record.id,
                requirements=text,
                max_iterations=max_iterations,
                preset=preset.model_dump(),
            )
        )
        record.state["workflow_status"] = WorkflowStatus.PENDING.value
        self._records[record.id] = record
        self._event(record, "workflow.created", "Software development workflow initialized.")
        self._persist(record)
        self._tasks[record.id] = asyncio.create_task(self._run(record), name=record.id)
        return record

    async def cancel(self, workflow_id: str) -> WorkflowRecord:
        record = self.get(workflow_id)
        if record.status.terminal:
            raise ConflictError(f"Workflow is already {record.status.value}.")
        task = self._tasks.get(workflow_id)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return record

    # ---------------------------------------------------------------- execution
    async def _run(self, record: WorkflowRecord) -> None:
        token = workflow_id_var.set(record.id)
        try:
            if self._semaphore.locked():
                self._event(record, "workflow.queued", "Waiting for a free execution slot.")
            async with self._semaphore:
                record.status = WorkflowStatus.RUNNING
                record.started_at = utcnow()
                record.state["workflow_status"] = "running"
                self._event(record, "workflow.started", "Workflow started.")
                self._persist(record)
                config = {
                    "configurable": {"reporter": WorkflowReporter(self, record)},
                    "recursion_limit": recursion_limit(record.max_iterations),
                }
                state_in = {k: v for k, v in record.state.items()}
                state_in["workflow_status"] = "running"
                async for snapshot in self.graph.astream(state_in, config=config, stream_mode="values"):
                    record.state = dict(snapshot)
                    self._touch(record)
                    self._persist(record)
                    self._publish_state(record)
                final_status = record.state.get("workflow_status", "error")
                record.status = WorkflowStatus(final_status) if final_status in WorkflowStatus._value2member_map_ else WorkflowStatus.ERROR
                if record.status == WorkflowStatus.RUNNING:
                    record.status = WorkflowStatus.ERROR
                if record.status == WorkflowStatus.ERROR:
                    record.error = record.state.get("termination_reason") or "Workflow failed."
        except asyncio.CancelledError:
            record.status = WorkflowStatus.CANCELLED
            record.error = "Cancelled by user."
            record.state["workflow_status"] = "cancelled"
            record.state["termination_reason"] = "Cancelled by user."
            self._fail_running_runs(record, "Cancelled.")
        except Exception as exc:  # noqa: BLE001 - surface any orchestration failure
            logger.exception("workflow crashed")
            record.status = WorkflowStatus.ERROR
            record.error = f"{type(exc).__name__}: {exc}"
            record.state["workflow_status"] = "error"
            record.state["termination_reason"] = record.error
            self._fail_running_runs(record, record.error)
        finally:
            record.completed_at = utcnow()
            self._event(
                record,
                "workflow.status",
                f"Workflow {record.status.value}.",
                data={"status": record.status.value, "reason": record.state.get("termination_reason")},
            )
            self._persist(record)
            self._tasks.pop(record.id, None)
            workflow_id_var.reset(token)

    def _fail_running_runs(self, record: WorkflowRecord, reason: str) -> None:
        for run in record.agent_runs:
            if run.status == "running":
                run.status = "failed"
                run.error = reason
                run.finished_at = utcnow()
                run.duration_ms = int((run.finished_at - run.started_at).total_seconds() * 1000)

    # ------------------------------------------------------------------ helpers
    def _touch(self, record: WorkflowRecord) -> None:
        record.updated_at = utcnow()

    def _persist(self, record: WorkflowRecord) -> None:
        self._touch(record)
        try:
            self.store.save(record.id, record.model_dump(mode="json"))
        except OSError:
            logger.exception("failed to persist workflow")

    def _event(self, record: WorkflowRecord, type: str, message: str, *, agent=None, iteration=None, data=None) -> None:
        record.event_seq += 1
        event = WorkflowEvent(
            seq=record.event_seq, type=type, agent=agent, iteration=iteration, message=message, data=data or {}
        )
        record.events.append(event)
        if len(record.events) > MAX_EVENTS:
            del record.events[: len(record.events) - MAX_EVENTS]
        self._touch(record)
        self.bus.publish(
            record.id,
            {"type": "event", "event": event.model_dump(mode="json"), "status": self.status_brief(record)},
        )

    def _publish_state(self, record: WorkflowRecord) -> None:
        self.bus.publish(record.id, {"type": "state", "status": self.status_brief(record)})

    @staticmethod
    def status_brief(record: WorkflowRecord) -> dict[str, Any]:
        active = record.active_agents
        return {
            "workflow_id": record.id,
            "status": record.status.value,
            "current_agent": active[0] if active else None,
            "active_agents": active,
            "iteration_count": record.iteration_count,
            "updated_at": record.updated_at.isoformat(),
        }
