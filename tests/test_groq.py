"""Offline SDK boundary tests. No real model calls."""
from unittest.mock import Mock

import groq
import httpx
import pytest
from pydantic import ValidationError

from parsers.job_parser import parse_job_description
from services import llm_service as service


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "offline")
    factory = Mock()
    monkeypatch.setattr(service.groq, "Groq", factory)
    monkeypatch.setattr(service, "get_client", Mock(side_effect=AssertionError("fallback")))
    return factory.return_value


def test_native_job_schema(client):
    create = client.chat.completions.create
    choice = Mock()
    choice.message.content = '{"role":"Engineer","required_skills":[],"minimum_experience":null,"responsibilities":[]}'
    create.return_value.choices = [choice]
    assert parse_job_description("Engineer").role == "Engineer"
    kwargs = create.call_args.kwargs
    assert kwargs["model"] == "openai/gpt-oss-120b"
    assert kwargs["response_format"]["json_schema"]["strict"]
    assert kwargs["messages"][1]["content"] == "Engineer"
    choice.message.content = "malformed"
    with pytest.raises(ValidationError):
        parse_job_description("Engineer")


def test_metadata_only(client):
    client.models.list.return_value.data = []
    with pytest.raises(service.ProviderError, match="unavailable"):
        service.check_connection("groq")
    client.models.list.return_value.data = [Mock(id=service.MODELS["groq"], active=True)]
    service.check_connection("groq")
    client.chat.completions.create.assert_not_called()


@pytest.mark.parametrize("code, message", [(401, "Invalid"), (429, "rate limit"),
                                            (503, "unavailable"), (404, "model")])
def test_safe_failure_and_delay(client, code, message):
    create = client.chat.completions.create
    request = httpx.Request("POST", "https://example.invalid")
    response = httpx.Response(code, request=request, headers={"Retry-After": "30"})
    create.side_effect = groq.APIStatusError("private-marker", response=response, body=None)
    with pytest.raises(service.ProviderError, match=message) as caught:
        parse_job_description("Engineer")
    assert "private-marker" not in str(caught.value)
    with pytest.raises(service.ProviderError, match="paused"):
        parse_job_description("Engineer")
    create.assert_called_once()


def test_timeout(client):
    client.chat.completions.create.side_effect = groq.APITimeoutError(
        request=httpx.Request("POST", "https://example.invalid"))
    with pytest.raises(service.ProviderError, match="timed out"):
        parse_job_description("Engineer")


def test_explicit_choice_is_scoped(client, monkeypatch):
    gemini = Mock()
    gemini.return_value.models.generate_content.return_value.text = "OK"
    monkeypatch.setattr(service, "get_client", gemini)
    with service.use_provider("gemini"):
        assert service.generate_response("system", "hello") == "OK"
    assert service._selected.get() is None
    client.chat.completions.create.assert_not_called()
