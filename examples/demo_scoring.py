"""Print and save one compact evaluation without calling Gemini."""

import json
import sys

from examples import demo_matching as files
from schemas.job_schema import JobDescription
from schemas.matching_schema import MatchingResult
from schemas.resume_schema import Resume
from services.matching_service import _check_evidence
from services.scoring import generate_summary


def main() -> int:
    try:
        job = files._load_model(files.JOB_FILE, JobDescription)
        resume = files._load_model(files.RESUME_FILE, Resume)
        result = files._load_model(files.OUTPUT_FILE, MatchingResult)
        _check_evidence(result, job, resume)
        output = json.dumps(generate_summary(result, resume), indent=2)
        files.OUTPUT_FILE.with_name("final_evaluation.json").write_text(output, encoding="utf-8")
        print(output)
    except (OSError, ValueError) as error:
        print(f"Evaluation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
