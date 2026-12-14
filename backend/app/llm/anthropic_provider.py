"""Claude provider built on the official Anthropic Python SDK.

Credentials are resolved by the SDK itself (``ANTHROPIC_API_KEY``,
``ANTHROPIC_AUTH_TOKEN`` or an ``ant auth login`` profile), so no key passes
through application code. Each call streams (long code outputs would otherwise
risk HTTP timeouts) and constrains the response with a JSON schema.
"""

from __future__ import annotations

import json
import logging

import anthropic
from pydantic import ValidationError

from app.core.errors import (
    LLMConfigurationError,
    LLMError,
    LLMOutputError,
    LLMUnavailableError,
)
from app.llm.base import LLMProvider, LLMRequest, LLMResult, T, TokenUsage
from app.llm.schema import strict_json_schema

logger = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, *, timeout: float, max_retries: int, refusal_fallback: str = "default"):
        self._client = anthropic.AsyncAnthropic(timeout=timeout, max_retries=max_retries)
        self._refusal_fallback = refusal_fallback.strip()

    async def generate(self, request: LLMRequest, output_model: type[T]) -> LLMResult[T]:
        preset = request.preset
        params = dict(
            model=preset.model,
            max_tokens=preset.max_tokens,
            system=request.system,
            messages=[{"role": "user", "content": request.prompt}],
            output_config={
                "effort": preset.effort,
                "format": {"type": "json_schema", "schema": strict_json_schema(output_model)},
            },
        )
        try:
            if self._refusal_fallback:
                async with self._client.beta.messages.stream(
                    **params, betas=[FALLBACK_BETA], fallbacks=self._refusal_fallback
                ) as stream:
                    message = await stream.get_final_message()
            else:
                async with self._client.messages.stream(**params) as stream:
                    message = await stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise LLMConfigurationError(
                "Anthropic authentication failed. Set ANTHROPIC_API_KEY or run `ant auth login`.",
                kind="authentication",
            ) from exc
        except anthropic.PermissionDeniedError as exc:
            raise LLMConfigurationError(f"Permission denied: {exc.message}", kind="permission") from exc
        except anthropic.NotFoundError as exc:
            raise LLMConfigurationError(
                f"Model or endpoint not found ({preset.model}): {exc.message}", kind="not_found"
            ) from exc
        except anthropic.BadRequestError as exc:
            raise LLMConfigurationError(f"Bad request: {exc.message}", kind="bad_request") from exc
        except anthropic.RateLimitError as exc:
            raise LLMUnavailableError("Rate limited after retries.", kind="rate_limit") from exc
        except anthropic.APITimeoutError as exc:
            raise LLMUnavailableError("LLM request timed out.", kind="timeout") from exc
        except anthropic.APIStatusError as exc:
            raise LLMUnavailableError(
                f"LLM API error {exc.status_code}: {exc.message}", kind="api_error"
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise LLMUnavailableError("Could not reach the LLM API.", kind="connection") from exc

        usage = TokenUsage(
            input_tokens=getattr(message.usage, "input_tokens", 0) or 0,
            output_tokens=getattr(message.usage, "output_tokens", 0) or 0,
        )
        request_id = getattr(message, "_request_id", None)

        if message.stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            raise LLMError(f"The model declined the request (category: {category}).", kind="refusal")
        if message.stop_reason == "max_tokens":
            raise LLMOutputError(
                f"Output truncated at max_tokens={preset.max_tokens}.", kind="truncated"
            )

        text = "".join(block.text for block in message.content if block.type == "text")
        try:
            output = output_model.model_validate(json.loads(text))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise LLMOutputError(f"Structured output failed validation: {exc}", kind="invalid_output") from exc

        logger.info(
            "llm call complete",
            extra={
                "agent": request.agent,
                "model": message.model,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "request_id": request_id,
            },
        )
        return LLMResult(output=output, model=message.model, usage=usage, request_id=request_id)

    async def aclose(self) -> None:
        await self._client.close()
