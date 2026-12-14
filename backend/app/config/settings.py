"""Application configuration.

All settings come from environment variables (optionally a ``.env`` file in the
backend directory or the repository root). Secrets such as ``ANTHROPIC_API_KEY``
are never read here directly: the Anthropic SDK resolves its own credentials
from the environment, so they never pass through application objects.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent


class ModelPreset(BaseModel):
    """A selectable model configuration exposed to the frontend."""

    id: str
    label: str
    provider: str
    model: str
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    max_tokens: int = 64000
    description: str = ""


DEFAULT_PRESETS: list[dict] = [
    {
        "id": "opus-high",
        "label": "Claude Opus 5.5 · high effort",
        "provider": "anthropic",
        "model": "claude-opus-5-5",
        "effort": "high",
        "description": "Most thorough planning, code generation and review.",
    },
    {
        "id": "opus-medium",
        "label": "Claude Opus 5.5 · medium effort",
        "provider": "anthropic",
        "model": "claude-opus-5-5",
        "effort": "medium",
        "description": "Faster and cheaper; good for small programs.",
    },
    {
        "id": "sonnet-high",
        "label": "Claude Sonnet 5.5 · high effort",
        "provider": "anthropic",
        "model": "claude-sonnet-5-5",
        "effort": "high",
        "description": "Balanced speed and capability.",
    },
]

SCRIPTED_PRESET: dict = {
    "id": "scripted-demo",
    "label": "Scripted demo (offline, no LLM)",
    "provider": "scripted",
    "model": "scripted",
    "effort": "low",
    "description": (
        "Deterministic canned agent responses for testing without credentials. "
        "Ignores the requirement text; sandbox execution and routing are real."
    ),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- general -----------------------------------------------------------
    app_name: str = "Multi-Agent AI Software Engineering System"
    environment: Literal["development", "production", "test"] = "development"
    log_level: str = "INFO"
    log_json: bool = True
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    data_dir: Path = BACKEND_DIR / "data"
    frontend_dist: Path = REPO_DIR / "frontend" / "dist"

    # --- workflow ----------------------------------------------------------
    default_max_iterations: int = 3
    max_iterations_limit: int = 10
    max_concurrent_workflows: int = 4
    max_requirement_chars: int = 8000
    agent_output_retries: int = 1

    # --- LLM ---------------------------------------------------------------
    llm_default_preset: str = "opus-high"
    llm_model_presets: list[ModelPreset] = Field(
        default_factory=lambda: [ModelPreset(**p) for p in DEFAULT_PRESETS]
    )
    llm_enable_scripted: bool = False
    llm_scripted_delay_seconds: float = 0.4
    llm_timeout_seconds: float = 600.0
    llm_max_retries: int = 2
    # "default" enables Anthropic server-side refusal fallbacks; empty disables.
    llm_refusal_fallback: str = "default"

    # --- sandbox -----------------------------------------------------------
    sandbox_timeout_seconds: float = 60.0
    sandbox_memory_mb: int = 512
    sandbox_max_output_bytes: int = 64_000
    sandbox_max_files: int = 60
    sandbox_max_file_bytes: int = 200_000
    sandbox_keep_runs: bool = False
    sandbox_python: str | None = None  # defaults to the backend interpreter
    sandbox_available_packages: list[str] = Field(
        default_factory=lambda: ["pytest", "fastapi", "pydantic", "httpx", "starlette"]
    )

    @field_validator("llm_model_presets", mode="before")
    @classmethod
    def _parse_presets(cls, value):
        if isinstance(value, str):
            return json.loads(value)
        return value

    @property
    def presets(self) -> list[ModelPreset]:
        presets = list(self.llm_model_presets)
        if self.llm_enable_scripted and not any(p.provider == "scripted" for p in presets):
            presets.append(ModelPreset(**SCRIPTED_PRESET))
        return presets

    def get_preset(self, preset_id: str | None) -> ModelPreset:
        wanted = preset_id or self.llm_default_preset
        for preset in self.presets:
            if preset.id == wanted:
                return preset
        raise KeyError(wanted)

    @property
    def workflows_dir(self) -> Path:
        return self.data_dir / "workflows"

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"


@lru_cache
def get_settings() -> Settings:
    return Settings()
