from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config.settings import ModelPreset, Settings  # noqa: E402
from app.graph.state import initial_state  # noqa: E402
from app.graph.workflow import build_workflow, create_agents  # noqa: E402
from app.llm.factory import ProviderRegistry  # noqa: E402
from tests.fakes import FakeProvider  # noqa: E402

FAKE_PRESET = ModelPreset(id="fake", label="Fake model", provider="fake", model="fake-model", effort="low")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        data_dir=tmp_path / "data",
        frontend_dist=tmp_path / "no-frontend",
        log_json=False,
        log_level="WARNING",
        llm_enable_scripted=True,
        llm_model_presets=[FAKE_PRESET],
        llm_default_preset="fake",
        sandbox_timeout_seconds=30,
    )


def make_registry(settings: Settings, provider: FakeProvider) -> ProviderRegistry:
    registry = ProviderRegistry(settings)
    registry.set_instance("fake", provider)
    return registry


@pytest.fixture
def run_graph(settings):
    """Run the real LangGraph workflow with fake LLM and sandbox; returns final state."""

    async def _run(provider, sandbox, *, max_iterations: int = 3, reporter=None):
        graph = build_workflow(create_agents(settings, make_registry(settings, provider), sandbox))
        state = initial_state(
            workflow_id="wf_000000000000",
            requirements="Build a greeter library.",
            max_iterations=max_iterations,
            preset=FAKE_PRESET.model_dump(),
        )
        config = {"recursion_limit": 100}
        if reporter is not None:
            config["configurable"] = {"reporter": reporter}
        return await graph.ainvoke(state, config=config)

    return _run
