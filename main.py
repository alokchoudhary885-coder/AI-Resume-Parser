"""Run the job parser. Reserve stdout for validated JSON."""

import sys
from pathlib import Path

from pydantic import ValidationError

from parsers.job_parser import parse_job_description
from services.llm_service import ProviderError

ROOT = Path(__file__).resolve().parent
INPUT_PATH = ROOT / "data" / "job_description.txt"
OUTPUT_PATH = ROOT / "outputs" / "job.json"


def main() -> int:
    """Save only validated results and return a shell-friendly exit code."""
    try:
        job_text = INPUT_PATH.read_text(encoding="utf-8-sig")
        job = parse_job_description(job_text)
        formatted = job.model_dump_json(indent=4)
        OUTPUT_PATH.parent.mkdir(exist_ok=True)
        OUTPUT_PATH.write_text(formatted, encoding="utf-8")
        print(formatted)
        return 0
    except FileNotFoundError as error:
        message = f"Missing file: {Path(error.filename).name}"
    except (OSError, UnicodeError):
        message = "Check input and prompt encoding (UTF-8) and file permissions."
    except ValidationError as error:
        # Avoid logging raw model output or document text.
        issue = error.errors(include_input=False)[0]
        if issue["type"] == "json_invalid":
            message = "AI returned invalid JSON."
        else:
            message = "AI output failed JobDescription schema validation."
    except (ProviderError, ValueError) as error:
        message = str(error)

    print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    from services.access import run_cli

    sys.exit(run_cli(main))
