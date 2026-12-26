"""Extract and validate a single resume using the shared Gemini service."""

from pathlib import Path

from pydantic import ValidationError

from schemas.resume_schema import Resume
from services.llm_service import generate_response
from utils.file_reader import read_resume

PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "resume_prompt.txt"


def _response_schema() -> dict:
    """Inline the three nested record types for Gemini's JSON schema."""
    schema = Resume.model_json_schema()
    records = schema.pop("$defs")
    for field in schema["properties"].values():
        items = field.get("items", {})
        if "$ref" in items:
            name = items["$ref"].split("/")[-1]
            field["items"] = records[name]

    # Keep model defaults local. Ask Gemini to explicitly return every key.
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
    if not isinstance(resume_text, str) or not resume_text.strip():
        raise ValueError("Resume text is empty or invalid.")

    prompt = PROMPT_PATH.read_text(encoding="utf-8").strip()
    if not prompt:
        raise ValueError("Resume system prompt is empty.")

    # Give nested extraction more time without retrying a chargeable request.
    raw = generate_response(
        prompt, resume_text, response_json_schema=_response_schema(), timeout_ms=120_000
    )
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Gemini returned no usable resume JSON.")
    try:
        resume = Resume.model_validate_json(raw)
    except ValidationError as exc:
        # Validation messages may contain candidate data. Report only the category.
        if exc.errors(include_input=False)[0]["type"] == "json_invalid":
            raise ValueError("Gemini returned invalid JSON.") from None
        raise ValueError("Gemini output failed resume schema validation.") from None

    # An unrelated empty object would otherwise pass because fields have defaults.
    if not resume.model_fields_set:
        raise ValueError("Gemini returned an empty resume object.")
    return resume


def parse_resume_file(file_path: str | Path) -> Resume:
    """Read and clean once using Part 5 before making one generation request."""
    return parse_resume(read_resume(file_path))
