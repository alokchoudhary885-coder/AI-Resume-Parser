"""Run semantic matching from the validated Part 3 and Part 6 JSON files."""

import sys
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from schemas.job_schema import JobDescription
from schemas.resume_schema import Resume
from services.llm_service import ProviderError
from services.matching_service import match_job_resume

ROOT = Path(__file__).resolve().parents[1]
JOB_FILE = ROOT / "outputs" / "job.json"
RESUME_FILE = ROOT / "outputs" / "parsed_resume.json"
JOB_TEXT_FILE = ROOT / "data" / "job_description.txt"
OUTPUT_FILE = ROOT / "outputs" / "matching_result.json"
ModelT = TypeVar("ModelT", bound=BaseModel)


def _load_model(path: Path, model_type: type[ModelT]) -> ModelT:
    if not path.is_file():
        raise FileNotFoundError(f"Missing input file: {path}")
    try:
        return model_type.model_validate_json(path.read_text(encoding="utf-8-sig"))
    except (ValidationError, ValueError):
        raise ValueError(f"Input file failed {model_type.__name__} validation: {path}") from None


def _warn_if_stale(job: JobDescription, job_text: str) -> None:
    normalized = " ".join(job_text.casefold().split())
    role_is_present = job.role.casefold() in normalized
    required_present = sum(
        skill.casefold() in normalized for skill in job.required_skills
    )
    threshold = (len(job.required_skills) + 1) // 2
    newer = JOB_TEXT_FILE.stat().st_mtime_ns > JOB_FILE.stat().st_mtime_ns
    if not role_is_present or required_present < threshold or newer:
        print(
            "Warning: outputs/job.json may be stale; it does not appear to match "
            "the current data/job_description.txt. Matching uses the saved JSON.",
            file=sys.stderr,
        )


def main() -> int:
    try:
        job = _load_model(JOB_FILE, JobDescription)
        resume = _load_model(RESUME_FILE, Resume)
        if not JOB_TEXT_FILE.is_file():
            raise FileNotFoundError(f"Missing current job description: {JOB_TEXT_FILE}")
        _warn_if_stale(job, JOB_TEXT_FILE.read_text(encoding="utf-8"))
        result = match_job_resume(job, resume)
        formatted = result.model_dump_json(indent=4)
        OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_FILE.write_text(formatted, encoding="utf-8")
        print(formatted)
    except (ProviderError, OSError, ValueError, TypeError) as exc:
        print(f"Matching failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    from services.access import run_cli

    raise SystemExit(run_cli(main))
