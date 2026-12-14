"""FastAPI application factory.

Run locally with ``uvicorn app.main:app --reload`` from the backend directory.
If the frontend has been built (``frontend/dist``), it is served from ``/`` so
the whole system runs as a single process in production.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.deps import Container
from app.api.errors import register_error_handlers
from app.api.routes import router
from app.config.settings import Settings, get_settings
from app.core.logging import configure_logging
from app.execution.sandbox import ProcessSandbox, Sandbox
from app.graph.workflow import build_workflow, create_agents
from app.llm.factory import ProviderRegistry
from app.services.events import EventBus
from app.services.store import WorkflowStore
from app.services.workflow_manager import WorkflowManager

logger = logging.getLogger(__name__)


def build_container(
    settings: Settings,
    *,
    providers: ProviderRegistry | None = None,
    sandbox: Sandbox | None = None,
) -> Container:
    providers = providers or ProviderRegistry(settings)
    sandbox = sandbox or ProcessSandbox(
        runs_dir=settings.runs_dir,
        timeout_seconds=settings.sandbox_timeout_seconds,
        memory_mb=settings.sandbox_memory_mb,
        max_output_bytes=settings.sandbox_max_output_bytes,
        max_files=settings.sandbox_max_files,
        max_file_bytes=settings.sandbox_max_file_bytes,
        python=settings.sandbox_python,
        keep_runs=settings.sandbox_keep_runs,
    )
    graph = build_workflow(create_agents(settings, providers, sandbox))
    bus = EventBus()
    manager = WorkflowManager(settings, graph, WorkflowStore(settings.workflows_dir), bus)
    return Container(settings=settings, providers=providers, sandbox=sandbox, bus=bus, manager=manager)


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.container = container or build_container(settings)
        app.state.container.manager.load()
        logger.info("backend started", extra={"version": __version__, "environment": settings.environment})
        yield
        await app.state.container.manager.shutdown()
        await app.state.container.providers.aclose()

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "Planner, Developer, Tester and Reviewer agents orchestrated with LangGraph. "
            "Submit a requirement, then follow the workflow through its status, plan, code, "
            "test and review endpoints or the WebSocket stream."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    register_error_handlers(app)
    app.include_router(router)
    _mount_frontend(app, settings.frontend_dist)
    return app


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    index = dist / "index.html"
    if not index.is_file():
        return
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    root = dist.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        candidate = (root / path).resolve()
        if path and root in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index)


app = create_app()
