"""Extract job facts from untrusted text using Gemini structured output."""

from pathlib import Path

from schemas.job_schema import JobDescription
from services.llm_service import generate_response

PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "job_prompt.txt"


def parse_job_description(job_text: str) -> JobDescription:
    """Request JSON and validate it before returning anything to the caller."""
    if not job_text.strip():
        raise ValueError("The job description is empty.")

    prompt = PROMPT_PATH.read_text(encoding="utf-8").strip()
    if not prompt:
        raise ValueError("The system prompt is empty.")

    # Ask Gemini for every field, even when Pydantic has a local default.
    schema = JobDescription.model_json_schema()
    schema["required"] = list(schema["properties"])
    # Enforce non-blank strings locally, keeping the API schema portable.
    for field in schema["properties"].values():
        field.get("items", field).pop("minLength", None)
    raw_json = generate_response(prompt, job_text, response_json_schema=schema)
    return JobDescription.model_validate_json(raw_json)
