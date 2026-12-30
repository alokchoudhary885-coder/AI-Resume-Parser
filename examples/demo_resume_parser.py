"""Run one live extraction using an isolated, fictional Part 5 sample."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.demo_file_reader import create_samples
from parsers.resume_parser import parse_resume_file
from services.llm_service import ProviderError

OUTPUT = Path(__file__).resolve().parents[1] / "outputs" / "parsed_resume.json"


def main() -> int:
    """Print and save only a validated result. Keep diagnostics on stderr."""
    try:
        # Generate a fresh fixture so a replaced local file cannot be uploaded.
        with TemporaryDirectory() as folder:
            pdf, _ = create_samples(Path(folder))
            parsed_resume = parse_resume_file(pdf)
        formatted = parsed_resume.model_dump_json(indent=4)
        OUTPUT.parent.mkdir(exist_ok=True)
        OUTPUT.write_text(formatted, encoding="utf-8")
        print(formatted)
        return 0
    except ProviderError as exc:
        print(exc, file=sys.stderr)
    except OSError:
        print("Check the prompt file and local file permissions.", file=sys.stderr)
    except ValueError:
        print("Invalid input or AI resume JSON. Check the sample and schema.", file=sys.stderr)
    except Exception:
        # Do not print raw SDK or document exceptions at the CLI boundary.
        print("Resume extraction failed unexpectedly.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    from services.access import run_cli

    sys.exit(run_cli(main))
