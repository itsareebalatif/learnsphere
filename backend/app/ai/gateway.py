"""The one place every AI call goes through.

Tries Cerebras first (if a key is set) and falls back to OpenRouter when Cerebras is
rate-limited, unreachable or has a server error. Each successful call is logged to ai_usage.
"""

import logging
import uuid
from dataclasses import dataclass
from decimal import Decimal

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, RateLimitError

from app.core.config import settings
from app.core.db import SessionLocal
from app.models.ai_usage import AiUsage

logger = logging.getLogger(__name__)


class AIUnavailableError(Exception):
    """No provider is configured, or every configured provider failed."""


@dataclass
class _Provider:
    name: str
    client: OpenAI
    model: str


def _providers() -> list[_Provider]:
    providers: list[_Provider] = []
    if settings.cerebras_api_key:
        providers.append(_Provider(
            "cerebras",
            OpenAI(base_url=settings.cerebras_base_url, api_key=settings.cerebras_api_key, timeout=settings.ai_timeout_seconds),
            settings.cerebras_model,
        ))
    if settings.openrouter_api_key:
        providers.append(_Provider(
            "openrouter",
            OpenAI(base_url=settings.openrouter_base_url, api_key=settings.openrouter_api_key, timeout=settings.ai_timeout_seconds),
            settings.openrouter_model,
        ))
    return providers


def _is_fallback_error(exc: Exception) -> bool:
    """Errors worth trying another provider for. Bad keys / bad requests are not."""
    if isinstance(exc, (RateLimitError, APIConnectionError, APITimeoutError)):
        return True
    return isinstance(exc, APIStatusError) and exc.status_code >= 500


def _log_usage(provider: _Provider, feature: str, usage, org_id, user_id) -> None:
    """Write one ai_usage row. Never lets a logging problem break the AI answer."""
    try:
        with SessionLocal() as session:
            session.add(AiUsage(
                org_id=org_id,
                user_id=user_id,
                feature=feature,
                provider=provider.name,
                model=provider.model,
                prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
                completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
                cost_usd=Decimal(0),  # free tiers for now; fill in per-model pricing later
            ))
            session.commit()
    except Exception:
        logger.exception("Could not record ai_usage")


def chat(
    messages: list[dict],
    *,
    feature: str,
    org_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    json_mode: bool = False,
    temperature: float = 0.2,
    max_tokens: int | None = None,
) -> str:
    """Send chat messages and return the reply text.

    feature: short label for the usage log, e.g. "tutor" or "course_builder".
    json_mode: ask the model to reply with a JSON object (the prompt must also say so).
    """
    providers = _providers()
    if not providers:
        raise AIUnavailableError("No AI provider configured: set CEREBRAS_API_KEY or OPENROUTER_API_KEY")

    kwargs: dict = {"temperature": temperature}
    if max_tokens:
        kwargs["max_tokens"] = max_tokens  # a hard stop, so a rambling model cannot burn the free quota
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    last_error: Exception | None = None
    for provider in providers:
        try:
            response = provider.client.chat.completions.create(model=provider.model, messages=messages, **kwargs)
        except Exception as exc:
            if not _is_fallback_error(exc):
                raise
            logger.warning("AI provider %s failed (%s); trying next", provider.name, type(exc).__name__)
            last_error = exc
            continue
        _log_usage(provider, feature, response.usage, org_id, user_id)
        choice = response.choices[0]
        text = choice.message.content or ""
        if not text.strip():
            # Reasoning models can spend the whole token budget thinking and return nothing.
            logger.warning("AI provider %s (%s) returned an empty reply (finish_reason=%s); trying next",
                           provider.name, getattr(response, "model", provider.model), choice.finish_reason)
            last_error = AIUnavailableError("The AI returned an empty reply")
            continue
        return text

    raise AIUnavailableError("All AI providers failed") from last_error
