from types import SimpleNamespace

import httpx
import pytest
from openai import AuthenticationError, RateLimitError
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.ai import gateway
from app.ai.gateway import AIUnavailableError, _Provider
from app.models.ai_usage import AiUsage


def _fake_client(reply=None, error=None):
    def create(**kwargs):
        if error:
            raise error
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=reply))],
            usage=SimpleNamespace(prompt_tokens=11, completion_tokens=7),
        )

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def _status_error(cls, status):
    request = httpx.Request("POST", "https://example.test")
    response = httpx.Response(status, request=request)
    return cls("boom", response=response, body=None)


@pytest.fixture()
def use_db(db, monkeypatch):
    monkeypatch.setattr(gateway, "SessionLocal", sessionmaker(bind=db.get_bind(), expire_on_commit=False))
    return db


def _set_providers(monkeypatch, *providers):
    monkeypatch.setattr(gateway, "_providers", lambda: list(providers))


MSG = [{"role": "user", "content": "hi"}]


def test_uses_first_provider_and_logs_usage(use_db, monkeypatch):
    _set_providers(monkeypatch, _Provider("cerebras", _fake_client("from cerebras"), "m1"))
    assert gateway.chat(MSG, feature="tutor") == "from cerebras"
    row = use_db.scalars(select(AiUsage)).one()
    assert (row.provider, row.feature, row.prompt_tokens, row.completion_tokens) == ("cerebras", "tutor", 11, 7)


def test_falls_back_on_rate_limit(use_db, monkeypatch):
    _set_providers(
        monkeypatch,
        _Provider("cerebras", _fake_client(error=_status_error(RateLimitError, 429)), "m1"),
        _Provider("openrouter", _fake_client("from openrouter"), "m2"),
    )
    assert gateway.chat(MSG, feature="tutor") == "from openrouter"
    assert use_db.scalars(select(AiUsage)).one().provider == "openrouter"


def test_does_not_fall_back_on_bad_key(use_db, monkeypatch):
    _set_providers(
        monkeypatch,
        _Provider("cerebras", _fake_client(error=_status_error(AuthenticationError, 401)), "m1"),
        _Provider("openrouter", _fake_client("should not be used"), "m2"),
    )
    with pytest.raises(AuthenticationError):
        gateway.chat(MSG, feature="tutor")


def test_all_providers_failing_raises(use_db, monkeypatch):
    _set_providers(monkeypatch, _Provider("openrouter", _fake_client(error=_status_error(RateLimitError, 429)), "m2"))
    with pytest.raises(AIUnavailableError):
        gateway.chat(MSG, feature="tutor")


def test_no_provider_configured(monkeypatch):
    _set_providers(monkeypatch)
    with pytest.raises(AIUnavailableError):
        gateway.chat(MSG, feature="tutor")


def test_logging_failure_does_not_break_answer(monkeypatch):
    def broken():
        raise RuntimeError("db down")

    monkeypatch.setattr(gateway, "SessionLocal", broken)
    _set_providers(monkeypatch, _Provider("openrouter", _fake_client("still works"), "m2"))
    assert gateway.chat(MSG, feature="tutor") == "still works"


def test_providers_built_from_settings(monkeypatch):
    monkeypatch.setattr(gateway.settings, "cerebras_api_key", "")
    monkeypatch.setattr(gateway.settings, "openrouter_api_key", "k")
    assert [p.name for p in gateway._providers()] == ["openrouter"]
    monkeypatch.setattr(gateway.settings, "cerebras_api_key", "k2")
    assert [p.name for p in gateway._providers()] == ["cerebras", "openrouter"]
