"""Process one job against a sequence of local resume files."""

import json
from collections.abc import Iterable
from pathlib import Path

from parsers.resume_parser import process_resume_file
from schemas.job_schema import JobDescription
from services.llm_service import GeminiError
from services.matching_service import match_job_resume
from services.scoring import generate_summary

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "outputs"


def process_resumes(job: JobDescription, resume_files: Iterable[str | Path]) -> dict:
    """Return separate reports in input order. Each call starts a fresh batch."""
    if not isinstance(job, JobDescription):
        raise TypeError("Provide a validated JobDescription.")

    seen = set()
    results, evidence, skipped, review, failed = [], [], [], [], []
    for path in resume_files:
        name = Path(path).name
        try:
            resume = process_resume_file(path, seen)
            if isinstance(resume, dict):
                if "manual review" in resume["reason"].lower():
                    review.append({**resume, "status": "Manual Review"})
                else:
                    skipped.append(resume)
                continue

            matching = match_job_resume(job, resume)
            summary = generate_summary(matching, resume)
            detail = matching.model_dump(mode="json")
        except GeminiError as error:
            reason = str(error)  # The shared service sanitizes SDK errors.
        except ValueError:
            reason = "Invalid structured response or unsupported evidence"
        except Exception:
            # Isolate unexpected per-file errors without logging private input.
            reason = "Unable to process resume"
        else:
            results.append(summary)
            evidence.append({"file": name, "matching": detail})
            continue
        failed.append({"file": name, "status": "Failed", "reason": reason})

    duplicates = sum(item["reason"] == "Duplicate resume" for item in skipped)
    return {
        "batch_results": results,
        "batch_evidence": evidence,
        "skipped_resumes": skipped,
        "review_required": review,
        "failed_resumes": failed,
        "batch_summary": {
            "total_files": len(results) + len(skipped) + len(review) + len(failed),
            "processed": len(results),
            "duplicates": duplicates,
            "invalid": len(skipped) - duplicates,
            "manual_review": len(review),
            "failed": len(failed),
        },
    }


def save_batch(batch: dict, folder: Path = OUTPUT_DIR) -> None:
    """Replace the previous reports, including empty lists, after each run."""
    folder.mkdir(parents=True, exist_ok=True)
    for report, contents in batch.items():
        path = folder / f"{report}.json"
        path.write_text(json.dumps(contents, indent=2), encoding="utf-8")
