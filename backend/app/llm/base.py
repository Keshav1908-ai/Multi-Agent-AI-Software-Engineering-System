"""Provider-neutral LLM interface.

Agents depend only on :class:`LLMProvider`. A provider receives a system prompt,
a user prompt and a Pydantic model describing the required output, and returns
a validated instance of that model. Adding a new provider means implementing
``generate`` and registering it in :mod:`app.llm.factory`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Generic, TypeVar

from pydantic import BaseModel

from app.config.settings import ModelPreset

T = TypeVar("T", bound=BaseModel)


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
        )

    def as_dict(self) -> dict[str, int]:
        return {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens}


@dataclass
class LLMResult(Generic[T]):
    output: T
    model: str
    usage: TokenUsage = field(default_factory=TokenUsage)
    request_id: str | None = None


@dataclass
class LLMRequest:
    agent: str
    system: str
    prompt: str
    preset: ModelPreset


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def generate(self, request: LLMRequest, output_model: type[T]) -> LLMResult[T]:
        """Return a validated ``output_model`` instance or raise ``LLMError``."""

    async def aclose(self) -> None:  # pragma: no cover - optional hook
        return None
