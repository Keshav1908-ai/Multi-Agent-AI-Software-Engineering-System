"""AnthropicProvider behaviour with the SDK stream replaced by a stub (no network)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from app.config.settings import ModelPreset
from app.core.errors import LLMConfigurationError, LLMError, LLMOutputError, LLMUnavailableError
from app.llm.anthropic_provider import FALLBACK_BETA, AnthropicProvider
from app.llm.base import LLMRequest
from app.schemas.agents import DevelopmentPlan
from tests.fakes import plan_output

PRESET = ModelPreset(id="p", label="p", provider="anthropic", model="claude-opus-5-5", effort="high")
REQUEST = LLMRequest(agent="planner", system="sys", prompt="build it", preset=PRESET)


def message(text: str, stop_reason: str = "end_turn"):
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason,
        stop_details=SimpleNamespace(category="cyber") if stop_reason == "refusal" else None,
        usage=SimpleNamespace(input_tokens=120, output_tokens=80),
        model="claude-opus-5-5",
        _request_id="req_123",
    )


class StubStream:
    def __init__(self, outcome):
        self.outcome = outcome

    async def __aenter__(self):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self

    async def __aexit__(self, *exc):
        return False

    async def get_final_message(self):
        return self.outcome


@pytest.fixture
def make_provider(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    def _make(outcome, fallback="default"):
        provider = AnthropicProvider(timeout=5, max_retries=0, refusal_fallback=fallback)
        calls = []

        def stream(**kwargs):
            calls.append(kwargs)
            return StubStream(outcome)

        monkeypatch.setattr(provider._client.beta.messages, "stream", stream)
        monkeypatch.setattr(provider._client.messages, "stream", stream)
        return provider, calls

    return _make


async def test_successful_structured_output(make_provider):
    provider, calls = make_provider(message(json.dumps(plan_output())))
    result = await provider.generate(REQUEST, DevelopmentPlan)

    assert result.output.project_name == "greeter"
    assert result.usage.input_tokens == 120
    sent = calls[0]
    assert sent["model"] == "claude-opus-5-5"
    assert sent["output_config"]["effort"] == "high"
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["betas"] == [FALLBACK_BETA] and sent["fallbacks"] == "default"
    assert "thinking" not in sent and "temperature" not in sent


async def test_fallback_can_be_disabled(make_provider):
    provider, calls = make_provider(message(json.dumps(plan_output())), fallback="")
    await provider.generate(REQUEST, DevelopmentPlan)
    assert "betas" not in calls[0] and "fallbacks" not in calls[0]


async def test_refusal_raises(make_provider):
    provider, _ = make_provider(message("", stop_reason="refusal"))
    with pytest.raises(LLMError) as exc:
        await provider.generate(REQUEST, DevelopmentPlan)
    assert exc.value.kind == "refusal" and not exc.value.retryable


async def test_truncation_is_retryable(make_provider):
    provider, _ = make_provider(message('{"project_name": ', stop_reason="max_tokens"))
    with pytest.raises(LLMOutputError) as exc:
        await provider.generate(REQUEST, DevelopmentPlan)
    assert exc.value.retryable


async def test_invalid_json_is_output_error(make_provider):
    provider, _ = make_provider(message('{"unexpected": true}'))
    with pytest.raises(LLMOutputError):
        await provider.generate(REQUEST, DevelopmentPlan)


def _status_error(cls, status):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(status, request=request, json={"error": {"message": "x"}})
    return cls("x", response=response, body=None)


@pytest.mark.parametrize(
    "error,expected",
    [
        (lambda: _status_error(anthropic.AuthenticationError, 401), LLMConfigurationError),
        (lambda: _status_error(anthropic.NotFoundError, 404), LLMConfigurationError),
        (lambda: _status_error(anthropic.RateLimitError, 429), LLMUnavailableError),
        (lambda: _status_error(anthropic.InternalServerError, 500), LLMUnavailableError),
        (lambda: anthropic.APITimeoutError(request=httpx2.Request("POST", "https://x")), LLMUnavailableError),
    ],
)
async def test_sdk_errors_are_mapped(make_provider, error, expected):
    provider, _ = make_provider(error())
    with pytest.raises(expected):
        await provider.generate(REQUEST, DevelopmentPlan)
