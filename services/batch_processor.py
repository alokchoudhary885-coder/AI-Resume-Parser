"""Process one job against a sequence of local resume files."""

import json
from collections.abc import Iterable
from pathlib import Path

from parsers.resume_parser import process_resume_file
from schemas.job_schema import JobDescription
from services import access
from services.llm_service import ProviderError
from services.matching_service import match_job_resume
from services.scoring import generate_summary

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "outputs"


def process_resumes(job: JobDescription, resume_files: Iterable[str | Path], *,
                    parse_file=None, match=None, progress=None, completed=None, matches=None) -> dict:
    """Authorized entry point for live file batches."""
    access.require_hr()
    files = list(resume_files)
    if not access.is_local():
        access.check_batch(len(files))
    return _process(job, files, parse_file=parse_file, match=match, progress=progress,
                    completed=completed, matches=matches)


def _process(job, resume_files, *, parse_file=None, match=None, progress=None, completed=None, matches=None):
    """Shared sequential processing for live and fixed demo data."""
    if not isinstance(job, JobDescription):
        raise TypeError("Provide a validated JobDescription.")

    seen = set()
    matches = {} if matches is None else matches
    results, evidence, skipped, review, failed = [], [], [], [], []
    for index, path in enumerate(resume_files, 1):
        name = Path(path).name
        if completed and path in completed:
            summary, detail = completed[path]
            results.append(summary)
            evidence.append({"file": name, "matching": detail})
            continue
        stage = "Resume parsing"
        try:
            if progress:
                progress(index, "Extracting resume data")
            resume = (parse_file or process_resume_file)(path, seen)
            if isinstance(resume, dict):
                if "manual review" in resume["reason"].lower():
                    review.append({**resume, "status": "Manual Review"})
                else:
                    skipped.append(resume)
                continue

            stage = "Semantic matching"
            if progress:
                progress(index, stage)
            if path not in matches:
                matches[path] = (match or match_job_resume)(job, resume)
            matching = matches[path]
            stage = "Scoring"
            if progress:
                progress(index, "Calculating coverage")
            summary = generate_summary(matching, resume)
            detail = matching.model_dump(mode="json")
        except ProviderError as error:
            reason = str(error)  # The shared service sanitizes SDK errors.
        except ValueError:
            reason = ("Invalid structured response or unsupported evidence" if stage == "Semantic matching"
                      else "Response failed validation. Check the document and try again.")
        except Exception as error:
            # Preserve the failure type without leaking SDK messages or document text.
            reason = f"Unable to process resume ({type(error).__name__})"
        else:
            results.append(summary)
            evidence.append({"file": name, "matching": detail})
            continue
        failed.append({"file": name, "status": "Failed", "stage": stage, "reason": reason})

    return build_batch(results, evidence, skipped, review, failed)


def build_batch(results, evidence, skipped, review, failed):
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
    access.require_hr()
    folder.mkdir(parents=True, exist_ok=True)
    for report, contents in batch.items():
        path = folder / f"{report}.json"
        path.write_text(json.dumps(contents, indent=2), encoding="utf-8")
