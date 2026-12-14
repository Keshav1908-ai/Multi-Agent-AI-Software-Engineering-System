"""Provider registry: maps a preset's ``provider`` field to an implementation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from app.config.settings import ModelPreset, Settings
from app.core.errors import LLMConfigurationError
from app.llm.base import LLMProvider


class ProviderRegistry:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._factories: dict[str, Callable[[], LLMProvider]] = {}
        self._instances: dict[str, LLMProvider] = {}
        self.register("anthropic", self._anthropic)
        if settings.llm_enable_scripted:
            self.register("scripted", lambda: self._scripted(settings.llm_scripted_delay_seconds))

    def register(self, name: str, factory: Callable[[], LLMProvider]) -> None:
        self._factories[name] = factory
        self._instances.pop(name, None)

    def set_instance(self, name: str, provider: LLMProvider) -> None:
        """Install a ready-made provider (used by tests)."""
        self._factories[name] = lambda: provider
        self._instances[name] = provider

    def get(self, preset: ModelPreset) -> LLMProvider:
        if preset.provider not in self._factories:
            raise LLMConfigurationError(
                f"LLM provider {preset.provider!r} is not enabled.", kind="provider"
            )
        if preset.provider not in self._instances:
            self._instances[preset.provider] = self._factories[preset.provider]()
        return self._instances[preset.provider]

    def _anthropic(self) -> LLMProvider:
        from app.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider(
            timeout=self._settings.llm_timeout_seconds,
            max_retries=self._settings.llm_max_retries,
            refusal_fallback=self._settings.llm_refusal_fallback,
        )

    @staticmethod
    def _scripted(delay: float) -> LLMProvider:
        from app.llm.scripted import ScriptedProvider

        return ScriptedProvider(delay_seconds=delay)

    async def aclose(self) -> None:
        for provider in self._instances.values():
            await provider.aclose()


def anthropic_credentials_detected() -> bool:
    """Best-effort check; the SDK also accepts other credential sources."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    if os.environ.get("ANTHROPIC_PROFILE"):
        return True
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return (config_home / "anthropic").exists()
