"""Small, synchronous Gemini text service. Importing it makes no API calls."""

import os
from functools import lru_cache
from pathlib import Path

import httpx2
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
DEFAULT_MODEL = "gemini-3.5-flash"


class GeminiError(Exception):
    """A message safe to show without exposing raw SDK errors."""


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


def _api_error_message(error: errors.APIError) -> str:
    # Inspect the error locally. Never forward the raw message or request URL.
    detail = str(error).lower()
    if error.code in (408, 504):
        return "Gemini request timed out. Try again later."
    if error.code == 503:
        return "Gemini service unavailable. Try again later."
    if error.code == 429:
        return "Gemini rate limit or quota reached. Check quota and retry later."
    if error.code == 401 or "api key" in detail or "api_key_invalid" in detail:
        return "Invalid or restricted Gemini API key. Check your credentials."
    if error.code == 403:
        return "Gemini access denied. Check API key permissions and model access."
    if error.code == 404 or (error.code == 400 and "model" in detail):
        return "Unsupported or unavailable model. Check GEMINI_MODEL."
    return "Gemini API request failed. Check the request or try again later."


def generate_response(
    system_prompt: str,
    user_prompt: str,
    *,
    response_json_schema: dict | None = None,
    timeout_ms: int | None = None,
) -> str:
    """Send separate instructions and user content, then return plain text."""
    client = get_client()
    model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
    config = types.GenerateContentConfig(system_instruction=system_prompt)
    if timeout_ms is not None:
        config.http_options = types.HttpOptions(
            timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1)
        )
    # Plain text remains the default for the original connection test.
    if response_json_schema is not None:
        config.response_mime_type = "application/json"
        config.response_json_schema = response_json_schema
    try:
        response = client.models.generate_content(
            model=model,
            contents=user_prompt,
            config=config,
        )
        text = getattr(response, "text", None)
        if text is not None and not isinstance(text, str):
            raise GeminiError("Gemini returned an invalid text response.")
        text = (text or "").strip()
    except errors.APIError as error:
        status = f" (HTTP {error.code})" if isinstance(error.code, int) else ""
        raise GeminiError(_api_error_message(error) + status) from None
    except (httpx2.RequestError, OSError):
        raise GeminiError("Network error. Check your connection and try again.") from None

    if not text:
        raise GeminiError("Gemini returned an empty response. Check the prompt or safety filters.")
    return text
