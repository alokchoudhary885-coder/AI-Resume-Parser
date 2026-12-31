"""Offline SDK boundary tests. No real model calls."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import groq
import httpx
import pytest
from pydantic import ValidationError

from examples import demo_batch as demo
from parsers.job_parser import parse_job_description
from ui import workspace
from services import llm_service as service


@pytest.fixture
def client(monkeypatch):
    clock = SimpleNamespace(now=100, time=lambda: 100)
    clock.monotonic = lambda: clock.now
    clock.sleep = lambda delay: setattr(clock, "now", clock.now + delay)
    monkeypatch.setattr(service, "time", clock)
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
    assert create.call_count == (2 if code in (429, 503) else 1)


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


def rejection(status=400, code="json_validate_failed", nested=True):
    request = httpx.Request("POST", "https://example.invalid")
    response = httpx.Response(status, request=request)
    payload = {"code": code, "failed_generation": "private-marker"}
    return groq.APIStatusError("model returned private-marker json_validate_failed",
                               response=response, body={"error": payload} if nested else payload)


def completion(content):
    choice = Mock()
    choice.message.content = content
    return Mock(choices=[choice])


def assert_strict_schema(node, root):
    if "$ref" in node:
        node = root["$defs"][node["$ref"].split("/")[-1]]
    if node.get("type") == "object":
        assert node["additionalProperties"] is False
        assert set(node["required"]) == set(node["properties"])
        for value in node["properties"].values():
            assert_strict_schema(value, root)
    if node.get("type") == "array":
        assert_strict_schema(node["items"], root)
    for option in node.get("anyOf", []):
        assert_strict_schema(option, root)
    assert "default" not in node


@pytest.mark.parametrize("stage", ["Job parsing", "Resume parsing", "Semantic matching"])
def test_strict_retry_and_reuse(client, stage, caplog):
    docs, responses = workspace.demo_documents()
    calls = []

    def reply(**kwargs):
        schema = kwargs["response_format"]["json_schema"]
        assert schema["strict"] is True
        assert_strict_schema(schema["schema"], schema["schema"])
        text = kwargs["messages"][1]["content"]
        current = ("Job parsing" if text == demo.JOB_TEXT else
                   "Resume parsing" if text in responses else "Semantic matching")
        calls.append(current)
        if current == stage and calls.count(stage) == 1:
            raise rejection(nested=stage != "Resume parsing")
        if current == "Job parsing":
            return completion(demo.sample_job().model_dump_json())
        if current == "Resume parsing":
            return completion(responses[text])
        return completion(demo.mock_matching("", text))

    create = client.chat.completions.create
    create.side_effect = reply
    result = workspace.evaluate({"upload-1.pdf": docs["upload-1.pdf"]}, description=demo.JOB_TEXT)
    assert result["batch"]["batch_summary"]["processed"] == 1
    expected = ["Job parsing", "Resume parsing", "Semantic matching"]
    index = expected.index(stage)
    expected.insert(index, stage)
    assert calls == expected
    first, second = [call.kwargs for call in create.call_args_list[index:index + 2]]
    assert first["response_format"] == second["response_format"]
    assert first["messages"][1] == second["messages"][1]
    assert second["messages"][0]["content"].startswith(first["messages"][0]["content"])
    assert "Regenerate one valid JSON" in second["messages"][0]["content"]
    assert "private-marker" not in str(second) + caplog.text


@pytest.mark.parametrize("stage", ["Resume parsing", "Semantic matching"])
def test_exhausted_retry_records_stage_and_no_score(client, stage, caplog):
    docs, responses = workspace.demo_documents()
    doc = docs["upload-1.pdf"]
    create = client.chat.completions.create
    parsed = completion(responses[doc[2]])
    replies = [completion(demo.sample_job().model_dump_json())]
    if stage == "Semantic matching":
        replies.append(parsed)
    create.side_effect = replies + [rejection(), rejection()]
    state = SimpleNamespace(**workspace.evaluate({"upload-1.pdf": doc}, description=demo.JOB_TEXT),
                            revision=0)
    assert create.call_count == len(replies) + 2
    assert not state.batch["batch_results"]
    failure, = state.batch["failed_resumes"]
    assert failure["stage"] == stage and "HTTP 400" in failure["reason"]
    assert "private-marker" not in json.dumps(failure) + caplog.text
    if stage == "Semantic matching":
        content = create.call_args.kwargs["messages"][1]["content"]
        create.side_effect = [completion(demo.mock_matching("", content))]
        workspace.retry_failed(state)
        assert create.call_count == 5
        assert state.batch["batch_summary"]["processed"] == 1


@pytest.mark.parametrize("status, code", [(400, "invalid_request_error"), (429, "json_validate_failed")])
def test_unrelated_errors_never_trigger_schema_correction(client, status, code):
    create = client.chat.completions.create
    create.side_effect = rejection(status, code)
    with pytest.raises(service.ProviderError, match=f"HTTP {status}"):
        parse_job_description("Engineer")
    if status == 429:
        with pytest.raises(service.ProviderError, match="paused"):
            parse_job_description("Engineer")
    assert create.call_count == (2 if status == 429 else 1)
    assert create.call_args_list[0] == create.call_args_list[-1]


def test_retry_still_requires_pydantic_and_obeys_cooldown(client):
    create = client.chat.completions.create
    create.side_effect = [rejection(), completion('{"role":42}')]
    with pytest.raises(ValidationError):
        parse_job_description("Engineer")
    assert create.call_count == 2
    create.side_effect = [rejection(), rejection(429, "rate_limit_exceeded")]
    with pytest.raises(service.ProviderError, match="HTTP 429"):
        parse_job_description("Engineer")
    with pytest.raises(service.ProviderError, match="paused"):
        parse_job_description("Engineer")
    assert create.call_count == 4


def test_retry_obeys_request_budget(client, monkeypatch):
    charge = Mock(side_effect=[None, service.access.LimitReached("Request limit reached")])
    monkeypatch.setattr(service.access, "charge", charge)
    create = client.chat.completions.create
    create.side_effect = rejection()
    with pytest.raises(service.ProviderError, match="Request limit"):
        parse_job_description("Engineer")
    assert charge.call_count == 2
    create.assert_called_once()


def test_unstructured_request_is_not_retried(client):
    create = client.chat.completions.create
    create.side_effect = rejection()
    with pytest.raises(service.ProviderError, match="HTTP 400"):
        service.generate_response("system", "text")
    create.assert_called_once()


def rate_error(delay, code="rate_limit_exceeded", status=429):
    response = httpx.Response(status, request=httpx.Request("POST", "https://example.invalid"),
                              headers={"Retry-After": str(delay)})
    return groq.APIStatusError("private-marker", response=response, body={"error": {"code": code}})


def test_matching_38_second_recovery(client):
    docs, responses = workspace.demo_documents()
    doc = docs["upload-1.pdf"]
    create = client.chat.completions.create
    times = []

    def reply(**kwargs):
        times.append(service.time.now)
        text = kwargs["messages"][1]["content"]
        if len(times) == 1:
            return completion(demo.sample_job().model_dump_json())
        if len(times) == 2:
            return completion(responses[doc[2]])
        if len(times) == 3:
            raise rate_error(38)
        return completion(demo.mock_matching("", text))

    create.side_effect = reply
    ticks = []
    with service.show_countdown(ticks.append):
        result = workspace.evaluate({"upload-1.pdf": doc}, description=demo.JOB_TEXT)
    assert times == [100, 100, 100, 138]
    assert ticks == list(range(38, -1, -1))
    assert create.call_args_list[2] == create.call_args_list[3]
    assert result["batch"]["batch_summary"]["processed"] == 1
    assert result["pending"] is None


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_one_retry_only(client, status):
    create = client.chat.completions.create
    create.side_effect = rate_error(60, status=status)
    with pytest.raises(service.ProviderError, match=f"HTTP {status}"):
        service.generate_response("system", "text")
    assert create.call_count == 2 and service.time.now == 160
    assert service.remaining_seconds("groq") == 60


@pytest.mark.parametrize("delay,code,message", [
    (61, "rate_limit_exceeded", "61 seconds"),
    (38, "insufficient_quota", "Quota exhausted"),
    ("Thu, 01 Jan 1970 00:03:00 GMT", "rate_limit_exceeded", "80 seconds"),
])
def test_manual_only(client, delay, code, message):
    create = client.chat.completions.create
    create.side_effect = rate_error(delay, code)
    with pytest.raises(service.ProviderError, match=message):
        service.generate_response("system", "text")
    create.assert_called_once()
    assert service.time.now == 100


def test_pacing_includes_first_request_setup(client, monkeypatch):
    monkeypatch.setenv("GROQ_REQUEST_INTERVAL_SECONDS", "3")
    service._pace("groq")
    service.time.sleep(0.6)
    service._record_dispatch(None)
    service._pace("groq")
    assert service.time.now == pytest.approx(103.6)


def test_timeout_and_pacing(client, monkeypatch):
    monkeypatch.setenv("GROQ_REQUEST_INTERVAL_SECONDS", "5")
    create = client.chat.completions.create
    create.side_effect = [TimeoutError(), completion("ok"), completion("next")]
    assert service.generate_response("system", "text") == "ok"
    assert service.time.now == 105
    assert service.generate_response("system", "next") == "next"
    assert service.time.now == 110
