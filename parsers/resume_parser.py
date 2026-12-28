"""Extract and validate a single resume using the shared AI service."""

from pathlib import Path

from pydantic import ValidationError

from schemas.resume_schema import Resume
from services.llm_service import generate_response
from utils.file_reader import (
    InvalidResume, extract_text, is_duplicate, validate_bytes, validate_file, validate_resume_text,
)

PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "resume_prompt.txt"


def _response_schema() -> dict:
    """Inline the three nested record types for AI's JSON schema."""
    schema = Resume.model_json_schema()
    records = schema.pop("$defs")
    for field in schema["properties"].values():
        items = field.get("items", {})
        if "$ref" in items:
            name = items["$ref"].split("/")[-1]
            field["items"] = records[name]

    # Keep model defaults local. Ask AI to explicitly return every key.
    for record in [schema, *records.values()]:
        record["required"] = list(record["properties"])
        for field in record["properties"].values():
            field.pop("default", None)
            # Leave minimum string length enforcement to Pydantic.
            field.get("items", {}).pop("minLength", None)
            for option in field.get("anyOf", []):
                option.pop("minLength", None)
    return schema


def parse_resume(resume_text: str) -> Resume:
    """Send untrusted text separately from extraction instructions."""
    validate_resume_text(resume_text)
    return _request_resume(resume_text)


def _request_resume(resume_text: str) -> Resume:
    prompt = PROMPT_PATH.read_text(encoding="utf-8").strip()
    if not prompt:
        raise ValueError("Resume system prompt is empty.")

    # Give nested extraction more time without retrying a chargeable request.
    raw = generate_response(
        prompt, resume_text, response_json_schema=_response_schema(), timeout_ms=120_000
    )
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("AI returned no usable resume JSON.")
    try:
        resume = Resume.model_validate_json(raw)
    except ValidationError as exc:
        # Validation messages may contain candidate data. Report only the category.
        if exc.errors(include_input=False)[0]["type"] == "json_invalid":
            raise ValueError("AI returned invalid JSON.") from None
        raise ValueError("AI output failed resume schema validation.") from None

    # An unrelated empty object would otherwise pass because fields have defaults.
    if not resume.model_fields_set:
        raise ValueError("AI returned an empty resume object.")
    return resume


def _prepare_file(file_path: str | Path, seen: set[str] | None) -> str:
    """Validate and fingerprint the same bytes before sending extracted text."""
    return _prepare_bytes(validate_file(file_path), seen)


def _prepare_bytes(data, seen, cached_text=None):
    if seen is not None and is_duplicate(data, None, seen):
        raise InvalidResume("Duplicate resume")
    text = cached_text
    if text is None:
        text = extract_text(data)
        validate_resume_text(text)
    if seen is not None and is_duplicate(None, text, seen):
        raise InvalidResume("Duplicate resume")
    return text


def parse_resume_file(file_path: str | Path, *, seen: set[str] | None = None) -> Resume:
    return _request_resume(_prepare_file(file_path, seen))


def prepare_resume_file(file_path: str | Path, seen: set[str], *, data=None, cached_text=None) -> str | dict:
    """Screen an upload locally and return text or a skip record."""
    try:
        if data is None:
            text = _prepare_file(file_path, seen)
        else:
            validate_bytes(Path(file_path).suffix.lower(), data)
            text = _prepare_bytes(data, seen, cached_text)
    except InvalidResume as error:
        reason = str(error)
    except PermissionError:
        reason = "Password-protected or inaccessible document"
    except OSError:
        reason = "Resume file unavailable"
    else:
        return text
    return {"file": Path(file_path).name, "status": "Skipped", "reason": reason}


def process_resume_file(file_path: str | Path, seen: set[str]) -> Resume | dict:
    prepared = prepare_resume_file(file_path, seen)
    return prepared if isinstance(prepared, dict) else _request_resume(prepared)
