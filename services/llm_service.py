"""Synchronous provider adapters. Only explicit requests contact the selected API."""

import math
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from email.utils import parsedate_to_datetime
from functools import lru_cache
from pathlib import Path

import groq
import httpx2
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
DEFAULT_MODEL = "gemini-3.5-flash"
MODELS = {"groq": "openai/gpt-oss-120b", "gemini": DEFAULT_MODEL}
LABELS = {"groq": "Groq GPT-OSS-120B", "gemini": "Google Gemini"}
_selected = ContextVar("provider", default=None)
_deadlines = {}


class ProviderError(Exception):
    """Safe to display without exposing SDK errors or document text."""


GeminiError = ProviderError  # Compatibility for existing callers.


def configured(provider):
    load_dotenv(ENV_FILE, override=False, interpolate=False)
    return bool(os.getenv(f"{provider.upper()}_API_KEY", "").strip())


def default_provider():
    return "groq" if configured("groq") or not configured("gemini") else "gemini"


def model_name(provider):
    load_dotenv(ENV_FILE, override=False, interpolate=False)
    name = os.getenv(f"{provider.upper()}_MODEL", "").strip() or MODELS[provider]
    if _contains_key(name):
        return "Invalid model configuration"
    return name


def _contains_key(value):
    for variable in ("GROQ_API_KEY", "GEMINI_API_KEY"):
        key = os.getenv(variable, "").strip()
        if key and key in value:
            return True
    return False


@contextmanager
def use_provider(provider):
    """Pin one provider for a whole workflow, isolated across Streamlit sessions."""
    if provider not in MODELS:
        raise ProviderError("Unknown AI provider.")
    token = _selected.set(provider)
    try:
        yield
    finally:
        _selected.reset(token)


@lru_cache(maxsize=1)
def groq_client():
    if not configured("groq"):
        raise ProviderError("Missing GROQ_API_KEY. Configure it locally.")
    return groq.Groq(api_key=os.environ["GROQ_API_KEY"].strip(), max_retries=0, timeout=60)


@lru_cache(maxsize=1)
def get_client() -> genai.Client:
    """Create the client on first use and reuse it for later requests."""
    # Existing environment variables take priority over local .env values.
    load_dotenv(ENV_FILE, override=False, interpolate=False)
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise GeminiError("Missing GEMINI_API_KEY. Set it in .env or the environment.")

    return genai.Client(
        api_key=key,
        vertexai=False,
        http_options=types.HttpOptions(
            timeout=60_000,  # Milliseconds
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def _retry_seconds(error, code):
    headers = getattr(getattr(error, "response", None), "headers", None) or {}
    value = headers.get("retry-after") or headers.get("Retry-After")
    if not value and isinstance(error, errors.APIError):
        details = getattr(error, "details", None) or []
        if isinstance(details, dict):
            payload = details.get("error", details)
            details = payload.get("details", []) if isinstance(payload, dict) else []
        for detail in details or []:
            if isinstance(detail, dict) and detail.get("retryDelay"):
                value = str(detail["retryDelay"]).removesuffix("s")
                break
    if value:
        try:
            return max(1, math.ceil(float(value)))
        except (ValueError, OverflowError):
            try:
                return max(1, math.ceil(parsedate_to_datetime(value).timestamp() - time.time()))
            except (TypeError, ValueError, OverflowError):
                pass
    return {429: 60, 503: 10}.get(code, 0)


def _api_error(provider, error):
    code = getattr(error, "status_code", None) or getattr(error, "code", None)
    detail = str(error).lower()
    if code in (408, 504):
        message = "Request timed out."
    elif code == 503:
        message = "AI service unavailable."
    elif code == 429:
        message = "AI rate limit or quota reached."
    elif code == 401 or "api key" in detail or "api_key_invalid" in detail:
        message = "Invalid or restricted API key."
    elif code == 403:
        message = "Provider access denied. Check model permissions."
    elif code == 404 or (code == 400 and "model" in detail):
        message = "Unsupported or unavailable model. Check model configuration."
    elif "json_validate_failed" in detail:
        message = "Invalid JSON response."
    else:
        message = "API request failed. Check the request or try again later."
    delay = _retry_seconds(error, code)
    if delay:
        _deadlines[provider] = max(_deadlines.get(provider, 0), time.monotonic() + delay)
        message += f" Retry after {delay} seconds."
    return ProviderError(f"{LABELS[provider]} (HTTP {code}) {message}")


@contextmanager
def _request(provider):
    remaining = math.ceil(_deadlines.get(provider, 0) - time.monotonic())
    if remaining > 0:
        raise ProviderError(f"{LABELS[provider]} paused. Retry after {remaining} seconds.")
    try:
        yield
    except (errors.APIError, groq.APIStatusError) as error:
        raise _api_error(provider, error) from None
    except (groq.APITimeoutError, httpx2.TimeoutException, TimeoutError):
        raise ProviderError("Network error. Request timed out.") from None
    except (groq.APIConnectionError, httpx2.RequestError, OSError) as error:
        cause = error
        visited = set()
        while cause is not None and id(cause) not in visited:
            visited.add(id(cause))
            if isinstance(cause, ConnectionResetError) or getattr(cause, "winerror", None) == 10054:
                raise ProviderError("Network error. Connection reset by peer. Retry the affected request.") from None
            cause = cause.__cause__
        raise ProviderError("Network error. Check your connection and try again.") from None
    except (groq.GroqError, ValueError, IndexError, AttributeError, TypeError):
        raise ProviderError("Invalid provider response or configuration.") from None


def check_connection(provider):
    """Read model metadata only. Groq model IDs can contain a slash."""
    model = model_name(provider)
    with _request(provider):
        if provider == "groq":
            if not any(m.id == model and m.active for m in groq_client().models.list().data):
                raise ProviderError("Unsupported or unavailable Groq model.")
        else:
            get_client().models.get(model=model)


def _gemini(system_prompt, user_prompt, model, response_json_schema, timeout_ms):
    client = get_client()
    config = types.GenerateContentConfig(system_instruction=system_prompt)
    if timeout_ms is not None:
        config.http_options = types.HttpOptions(
            timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1)
        )
    # Plain text remains the default for the original connection test.
    if response_json_schema is not None:
        config.response_mime_type = "application/json"
        config.response_json_schema = response_json_schema
    response = client.models.generate_content(model=model, contents=user_prompt, config=config)
    return getattr(response, "text", None)


def _groq(system_prompt, user_prompt, model, schema, timeout_ms):
    options = {}
    if schema is not None:
        options["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "evaluation", "strict": True, "schema": schema},
        }
    response = groq_client().chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system_prompt},
                  {"role": "user", "content": user_prompt}],
        timeout=(timeout_ms or 60000) / 1000,
        **options,
    )
    return response.choices[0].message.content


def generate_response(system_prompt: str, user_prompt: str, *,
                      response_json_schema: dict | None = None,
                      timeout_ms: int | None = None) -> str:
    """Parsers validate the returned JSON against their original Pydantic models."""
    provider = _selected.get() or default_provider()
    generate = _groq if provider == "groq" else _gemini
    with _request(provider):
        text = generate(system_prompt, user_prompt, model_name(provider),
                        response_json_schema, timeout_ms)
    if text is not None and not isinstance(text, str):
        raise ProviderError("Provider returned an invalid text response.")
    if not text or not text.strip():
        raise ProviderError("Provider returned an empty response.")
    if response_json_schema is not None and _contains_key(text):
        raise ProviderError("Provider response contained a credential and was discarded.")
    return text.strip()
