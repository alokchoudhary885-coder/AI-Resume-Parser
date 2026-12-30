"""Explicit live smoke test using only fictional text. No uploads or saved reports."""
import json

from parsers.job_parser import parse_job_description
from parsers.resume_parser import parse_resume
from services.llm_service import ProviderError, use_provider
from services.matching_service import match_job_resume
from services.scoring import generate_summary


def main():
    with use_provider("groq"):
        job = parse_job_description("Junior Developer. Required skills: Python, SQL. Freshers welcome.")
        print("Job validated", job.role, job.required_skills)
        resume = parse_resume("Alex Example. Fresher. Skills: Python, SQL. Education: BSc Computer Science.")
        print("Resume validated", resume.skills)
        result = match_job_resume(job, resume)
        summary = generate_summary(result, resume)
        print(json.dumps(summary, separators=(",", ":")))
        if not {"python", "sql"} <= {s.lower() for s in summary["matched"]["skills"]}:
            raise ValueError("Expected skills missing")


if __name__ == "__main__":
    from services.access import run_cli

    try:
        run_cli(main)
    except ProviderError as error:
        raise SystemExit(str(error)) from None
    except ValueError:
        raise SystemExit("Live response failed validation or evidence checks.") from None
