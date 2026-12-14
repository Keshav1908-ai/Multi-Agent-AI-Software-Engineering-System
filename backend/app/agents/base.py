"""Shared agent machinery: LLM invocation with retries and prompt helpers."""

from __future__ import annotations

import json
import logging
from abc import ABC
from dataclasses import dataclass
from typing import Generic, TypeVar

from pydantic import BaseModel

from app.config.settings import ModelPreset
from app.core.errors import AgentError, LLMError
from app.llm.base import LLMRequest, LLMResult, TokenUsage
from app.llm.factory import ProviderRegistry

logger = logging.getLogger(__name__)

OutT = TypeVar("OutT", bound=BaseModel)


@dataclass
class AgentCall(Generic[OutT]):
    output: OutT
    model: str
    usage: TokenUsage


class BaseAgent(ABC, Generic[OutT]):
    name: str = "agent"
    output_model: type[OutT]
    system_prompt: str = ""

    def __init__(self, providers: ProviderRegistry, *, output_retries: int = 1):
        self._providers = providers
        self._output_retries = output_retries

    async def _generate(self, prompt: str, preset: ModelPreset) -> AgentCall[OutT]:
        provider = self._providers.get(preset)
        request = LLMRequest(agent=self.name, system=self.system_prompt, prompt=prompt, preset=preset)
        usage = TokenUsage()
        attempts = 1 + max(0, self._output_retries)
        last_error: LLMError | None = None
        for attempt in range(1, attempts + 1):
            try:
                result: LLMResult[OutT] = await provider.generate(request, self.output_model)
                return AgentCall(output=result.output, model=result.model, usage=usage + result.usage)
            except LLMError as exc:
                last_error = exc
                logger.warning(
                    "agent generation failed",
                    extra={"agent": self.name, "attempt": attempt, "kind": exc.kind, "error": str(exc)},
                )
                if not exc.retryable:
                    break
        assert last_error is not None
        raise AgentError(self.name, str(last_error), kind=last_error.kind) from last_error


# --------------------------------------------------------------------------
# Prompt helpers
# --------------------------------------------------------------------------


def render_files(
    files: dict[str, str], *, numbered: bool = False, empty: str = "(no files)"
) -> str:
    """Render files for a prompt; ``numbered`` prefixes line numbers (for reviews)."""
    if not files:
        return empty
    blocks = []
    for path in sorted(files):
        body = files[path]
        if numbered:
            body = "\n".join(
                f"{i:>4} | {line}" for i, line in enumerate(body.splitlines(), start=1)
            )
        blocks.append(f'<file path="{path}">\n{body}\n</file>')
    return "\n\n".join(blocks)


def render_plan(plan: dict | None) -> str:
    if not plan:
        return "(no plan)"
    return json.dumps(plan, indent=2)


def truncate(text: str, limit: int = 6000) -> str:
    if len(text) <= limit:
        return text
    head = limit // 3
    return f"{text[:head]}\n...[{len(text) - limit} characters omitted]...\n{text[-(limit - head):]}"
