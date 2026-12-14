"""Domain exceptions shared across layers."""

from __future__ import annotations


class AppError(Exception):
    """Base class for errors that map onto an HTTP response."""

    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ValidationError(AppError):
    status_code = 422
    code = "validation_error"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class CapacityError(AppError):
    status_code = 429
    code = "capacity_exceeded"


# --- LLM layer -------------------------------------------------------------


class LLMError(Exception):
    """Raised by a provider when a generation cannot produce a usable result."""

    retryable = False

    def __init__(self, message: str, *, kind: str = "llm_error"):
        super().__init__(message)
        self.kind = kind


class LLMOutputError(LLMError):
    """The model answered but the output was truncated or failed validation."""

    retryable = True


class LLMConfigurationError(LLMError):
    """Credentials, model name or provider configuration is wrong."""


class LLMUnavailableError(LLMError):
    """Timeouts, rate limits, connection failures after SDK retries."""


# --- Sandbox ---------------------------------------------------------------


class SandboxError(Exception):
    """The sandbox itself failed (not the code under test)."""


class AgentError(Exception):
    """An agent failed in a way the workflow cannot recover from."""

    def __init__(self, agent: str, message: str, *, kind: str = "agent_error"):
        super().__init__(f"{agent}: {message}")
        self.agent = agent
        self.kind = kind
        self.message = message
