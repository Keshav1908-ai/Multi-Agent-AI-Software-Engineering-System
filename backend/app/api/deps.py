"""Application container and FastAPI dependencies."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from app.config.settings import Settings
from app.execution.sandbox import Sandbox
from app.llm.factory import ProviderRegistry
from app.services.events import EventBus
from app.services.workflow_manager import WorkflowManager


@dataclass
class Container:
    settings: Settings
    providers: ProviderRegistry
    sandbox: Sandbox
    bus: EventBus
    manager: WorkflowManager


def get_container(request: Request) -> Container:
    return request.app.state.container


def get_manager(request: Request) -> WorkflowManager:
    return request.app.state.container.manager
