"""Offline tests. Replace both dotenv loading and the real SDK client."""

from unittest.mock import patch

import httpx2
import pytest
from google.genai import errors

from services import llm_service as service
import test_llm


@pytest.fixture
def sdk(monkeypatch):
    service.get_client.cache_clear()
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    with patch.object(service, "load_dotenv"), patch.object(service.genai, "Client") as factory:
        factory.return_value.models.generate_content.return_value.text = "  Success  "
        yield factory
    service.get_client.cache_clear()


def test_prompts_and_client_reuse(sdk, monkeypatch):
    assert service.generate_response("Teach simply", "Explain AI") == "Success"
    generate = sdk.return_value.models.generate_content
    assert generate.call_args.kwargs["model"] == service.DEFAULT_MODEL
    assert generate.call_args.kwargs["contents"] == "Explain AI"
    assert generate.call_args.kwargs["config"].system_instruction == "Teach simply"
    monkeypatch.setenv("GEMINI_MODEL", "custom-flash")
    service.generate_response("Teach simply", "Explain ML")
    assert generate.call_args.kwargs["model"] == "custom-flash"
    sdk.assert_called_once()
    assert sdk.call_args.kwargs["http_options"].retry_options.attempts == 1


def test_missing_key(sdk, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(service.GeminiError, match="Missing"):
        service.generate_response("system", "question")
    sdk.assert_not_called()


@pytest.mark.parametrize("code, message, expected", [
    (400, "API_KEY_INVALID", "Invalid"),
    (401, "Unauthorized", "Invalid"),
    (403, "Forbidden", "access denied"),
    (429, "Quota exhausted", "rate limit"),
    (404, "Not found", "Unsupported"),
    (400, "Model not supported", "Unsupported"),
    (500, "Server error", "request failed"),
    (503, "Unavailable", "service unavailable"),
    (504, "Deadline exceeded", "timed out"),
])
def test_safe_api_errors(sdk, code, message, expected):
    sdk.return_value.models.generate_content.side_effect = errors.APIError(
        code, {"error": {"message": message + " fake-test-key"}}
    )
    with pytest.raises(service.GeminiError, match=expected) as caught:
        service.generate_response("system", "question")
    assert "fake-test-key" not in str(caught.value)
    assert f"HTTP {code}" in str(caught.value)


@pytest.mark.parametrize("error", [httpx2.ConnectError("offline"), TimeoutError()])
def test_network_errors(sdk, error):
    sdk.return_value.models.generate_content.side_effect = error
    with pytest.raises(service.GeminiError, match="Network"):
        service.generate_response("system", "question")


@pytest.mark.parametrize("text", [None, "", "  "])
def test_empty_response(sdk, text):
    sdk.return_value.models.generate_content.return_value.text = text
    with pytest.raises(service.GeminiError, match="empty response"):
        service.generate_response("system", "question")


def test_live_script_offline(sdk, capsys):
    generate = sdk.return_value.models.generate_content
    generate.return_value.text = "Example fake-test-key"
    assert test_llm.main() == 0
    generate.assert_called_once()
    assert generate.call_args.kwargs["contents"] == (
        "Explain what an AI Resume Parser is in two sentences."
    )
    assert capsys.readouterr().out == "Example [REDACTED]\n"
