"""REST and WebSocket endpoints under ``/api/v1``."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, status
from fastapi.responses import Response

from app import __version__
from app.api.deps import Container, get_container, get_manager
from app.core.errors import AppError, ConflictError
from app.llm.factory import anthropic_credentials_detected
from app.schemas.api import (
    CodeResponse,
    HealthResponse,
    ModelPresetView,
    ModelsResponse,
    PlanResponse,
    ReviewResponse,
    StatsResponse,
    TestsResponse,
    WorkflowCreateRequest,
    WorkflowCreateResponse,
    WorkflowDetail,
    WorkflowSummary,
)
from app.schemas.workflow import WorkflowStatus
from app.services import views
from app.services.archive import build_zip
from app.services.workflow_manager import WorkflowManager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")


@router.get("/health", response_model=HealthResponse, tags=["system"])
async def health(container: Container = Depends(get_container)) -> HealthResponse:
    settings = container.settings
    providers = sorted({p.provider for p in settings.presets})
    credentials = anthropic_credentials_detected()
    uses_anthropic = "anthropic" in providers
    return HealthResponse(
        status="ok" if (credentials or not uses_anthropic) else "degraded",
        version=__version__,
        environment=settings.environment,
        llm={
            "providers": providers,
            "default_preset": settings.llm_default_preset,
            "anthropic_credentials_detected": credentials,
            "scripted_enabled": settings.llm_enable_scripted,
        },
        sandbox=container.sandbox.describe(),
        workflows={"active": container.manager.active_count, "total": len(container.manager.all())},
    )


@router.get("/models", response_model=ModelsResponse, tags=["system"])
async def models(container: Container = Depends(get_container)) -> ModelsResponse:
    settings = container.settings
    return ModelsResponse(
        default=settings.llm_default_preset,
        presets=[ModelPresetView(**p.model_dump(exclude={"max_tokens"})) for p in settings.presets],
    )


@router.get("/stats", response_model=StatsResponse, tags=["workflows"])
async def stats(manager: WorkflowManager = Depends(get_manager)) -> StatsResponse:
    return views.stats(manager.all())


@router.post(
    "/workflows",
    response_model=WorkflowCreateResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["workflows"],
)
async def create_workflow(
    body: WorkflowCreateRequest, manager: WorkflowManager = Depends(get_manager)
) -> WorkflowCreateResponse:
    record = await manager.start(body.requirements, body.max_iterations, body.model_preset)
    return WorkflowCreateResponse(
        workflow_id=record.id,
        status=record.status,
        current_agent="planner",
        iteration_count=0,
        message="Software development workflow initialized.",
    )


@router.get("/workflows", response_model=list[WorkflowSummary], tags=["workflows"])
async def list_workflows(
    limit: int = Query(50, ge=1, le=200),
    status_filter: WorkflowStatus | None = Query(None, alias="status"),
    manager: WorkflowManager = Depends(get_manager),
) -> list[WorkflowSummary]:
    return [views.summary(r) for r in manager.list(limit=limit, status=status_filter)]


@router.get("/workflows/{workflow_id}", response_model=WorkflowDetail, tags=["workflows"])
async def get_workflow(workflow_id: str, manager: WorkflowManager = Depends(get_manager)) -> WorkflowDetail:
    return views.detail(manager.get(workflow_id))


@router.post("/workflows/{workflow_id}/cancel", response_model=WorkflowDetail, tags=["workflows"])
async def cancel_workflow(workflow_id: str, manager: WorkflowManager = Depends(get_manager)) -> WorkflowDetail:
    return views.detail(await manager.cancel(workflow_id))


@router.get("/workflows/{workflow_id}/plan", response_model=PlanResponse, tags=["artifacts"])
async def get_plan(workflow_id: str, manager: WorkflowManager = Depends(get_manager)) -> PlanResponse:
    return views.plan(manager.get(workflow_id))


@router.get("/workflows/{workflow_id}/code", response_model=CodeResponse, tags=["artifacts"])
async def get_code(workflow_id: str, manager: WorkflowManager = Depends(get_manager)) -> CodeResponse:
    return views.code(manager.get(workflow_id))


@router.get("/workflows/{workflow_id}/tests", response_model=TestsResponse, tags=["artifacts"])
async def get_tests(workflow_id: str, manager: WorkflowManager = Depends(get_manager)) -> TestsResponse:
    return views.tests(manager.get(workflow_id))


@router.get("/workflows/{workflow_id}/review", response_model=ReviewResponse, tags=["artifacts"])
async def get_review(workflow_id: str, manager: WorkflowManager = Depends(get_manager)) -> ReviewResponse:
    return views.review(manager.get(workflow_id))


@router.get(
    "/workflows/{workflow_id}/download",
    tags=["artifacts"],
    responses={200: {"content": {"application/zip": {}}}},
    response_class=Response,
)
async def download(workflow_id: str, manager: WorkflowManager = Depends(get_manager)) -> Response:
    record = manager.get(workflow_id)
    if not record.state.get("generated_code"):
        raise ConflictError("No generated code to download yet.", details={"status": record.status.value})
    data = build_zip(record)
    filename = f"{(record.state.get('development_plan') or {}).get('project_name') or record.id}.zip"
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.websocket("/workflows/{workflow_id}/stream")
async def stream(websocket: WebSocket, workflow_id: str) -> None:
    """Push workflow events. Sends a ``snapshot`` first, then ``event``/``state`` messages."""
    container: Container = websocket.app.state.container
    manager = container.manager
    try:
        record = manager.get(workflow_id)
    except AppError:
        await websocket.close(code=4404)
        return
    await websocket.accept()
    queue = container.bus.subscribe(workflow_id)
    try:
        await websocket.send_json(
            {"type": "snapshot", "status": manager.status_brief(record), "last_seq": record.event_seq}
        )
        while True:
            try:
                message = await asyncio.wait_for(queue.get(), timeout=20)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping"})
                continue
            await websocket.send_json(message)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        container.bus.unsubscribe(workflow_id, queue)
