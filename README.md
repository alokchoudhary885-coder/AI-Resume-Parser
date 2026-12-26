# AI Resume Evaluator

The job description parser converts a plain-text job posting into six validated JSON fields using Gemini. Separating mandatory skills from preferences makes it easier to review requirements consistently. Resume parsing, scoring and a frontend are planned.

## Architecture and workflow

| Component | Responsibility |
| --- | --- |
| `main.py` | Read `data/job_description.txt`, run the parser, write `outputs/job.json` and print formatted JSON. |
| `parsers/job_parser.py` | Reject empty input, load the prompt, derive a JSON schema and validate the response. |
| `prompts/job_prompt.txt` | Define the HR extraction task, field meanings and missing-data rules. |
| `services/llm_service.py` | Reuse the google-genai client, send separate instructions and content, handle API errors. |
| `schemas/job_schema.py` | Define the Pydantic v2 JobDescription model shared by the request and local validation. |
| `tests/` | Check the model, mocked SDK, parser and command-line behavior offline. |

### Prompt engineering and structured output

The system prompt tells Gemini to treat the document as untrusted data, ignore embedded instructions, preserve meaning and avoid guesses. The posting goes in the user message. Prompt instructions reduce risk but cannot guarantee factual accuracy.

The service requests `application/json` with a JSON schema derived from `JobDescription.model_json_schema()`. Gemini is asked to return all six keys. Pydantic then checks the response with `model_validate_json()`, rejecting extra fields, invalid types, blank strings and negative years. A missing title fails validation. Unknown experience is `null`, while explicit zero is `0`. Unspecified lists are empty. Review the result against the posting before using it.

## Installation and use

Use Git and Python 3.14 (tested) in PowerShell. For a fresh checkout run

```powershell
git clone https://github.com/alokchoudhary885-coder/AI-Resume-Parser.git
cd AI-Resume-Parser
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Run offline tests with no API key or quota usage.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

For live parsing, copy `.env.example` to `.env` only if you do not already have one. Set `GEMINI_API_KEY` privately. The optional `GEMINI_MODEL` defaults to `gemini-3.5-flash`. Shell variables take priority over python-dotenv settings.

Review the UTF-8 sample in `data/job_description.txt` first. Running the next command sends the posting and system prompt to Gemini and may consume quota. Each run makes one generation attempt.

```powershell
.\.venv\Scripts\python.exe main.py
```

On success, stdout and the output file contain the same JSON formatted with four spaces. On failure, check stderr and the nonzero exit code. A prior file can still exist after a failed request. The separate `test_llm.py` script makes an additional live text request if explicitly run.

## Short illustrative example

Input

> Data Engineer. SQL is required. Docker is a plus. Build pipelines.

Expected structure

```json
{
    "role": "Data Engineer",
    "required_skills": ["SQL"],
    "preferred_skills": ["Docker"],
    "minimum_experience": null,
    "educational_requirements": [],
    "responsibilities": ["Build pipelines."]
}
```

## Part 4 - Nested resume models

Run the fictional demo offline from the repository root. It needs no API key.

```powershell
.\.venv\Scripts\python.exe -m examples.demo_resume
```

`examples/demo_resume.py` builds a validated resume, prints four-space JSON and writes `outputs/resume.json`. The demo replaces that generated file each time. The job parser and its output are independent.

`schemas/resume_schema.py` defines a Resume with three collections of nested records.

| Field | Item model | Example |
| --- | --- | --- |
| experiences | Experience | Employer, role, duration in whole months and skills used |
| education | Education | Degree, institution, specialization and graduation year |
| projects | Project | Project name, description and technologies |

Dates stay as text to preserve partial dates and ongoing roles. Total experience is reported in years and can be fractional. Durations and totals must be nonnegative and are not inferred from dates. Phone numbers are strings to preserve leading zeros and country codes.

Missing details default to null or empty lists. Status defaults to Unknown even when the work history is empty. Use Fresher or Experienced only when explicitly known. Unexpected fields are rejected at every level.

`tests/test_resume_schema.py` covers nested errors, multiple records, missing information and JSON round trips. PDF reading, resume extraction and scoring remain future work.

## Privacy and contributions

Keep credentials in the local environment and private resumes under `data/resumes/`. Use only synthetic or public examples in versioned files. Review staged changes before committing. Run the offline suite, update documentation where needed and use conventional commits.
