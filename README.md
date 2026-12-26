# AI Resume Evaluator

A Python project for comparing resumes with job descriptions. The current version validates a manually prepared job description and includes a separate Gemini connectivity test. It does not yet read or score resumes.

## Problem

Job postings mix required skills, optional qualifications and responsibilities in free text. Comparing a resume against that text manually makes it easy to miss a requirement or treat a preference as mandatory. This project starts by defining a consistent format for the job requirements.

## Implemented

- Validate six job fields with Pydantic. Reject blank entries, unknown fields and invalid experience values.
- Export the sample as formatted JSON to `outputs/job.json`.
- Send separate system and user prompts through a reusable Gemini client. Handle API errors without printing raw responses from failed requests.
- Test the schema and Gemini service offline using pytest and mocks.

## Roadmap

- Extract structured job requirements from text and validate Gemini output.
- Parse resumes with candidate consent and validate extracted fields.
- Compare skills and experience, show supporting evidence and explain gaps.
- Add a Streamlit interface for human review.

## Technology stack

| Tool | Role |
| --- | --- |
| Python 3.14 | Tested runtime |
| Pydantic v2 | Validation and JSON serialization |
| google-genai | Gemini API client |
| python-dotenv | Local environment settings |
| pytest and unittest.mock | Offline tests |

## Installation

Use Python 3.14 and Git. Run these commands in PowerShell for a fresh checkout.

```powershell
git clone https://github.com/alokchoudhary885-coder/AI-Resume-Parser.git
cd AI-Resume-Parser
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run offline

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe main.py
Get-Content outputs/job.json
```

No API key is needed for these commands. The example in `main.py` mirrors `data/job_description.txt`. Editing the text file alone will not change the output. Each successful run replaces the generated JSON.

## Optional Gemini connection test

If you do not already have a local `.env`, copy `.env.example` to `.env`. Set `GEMINI_API_KEY` privately. Optionally set `GEMINI_MODEL` to a supported model. The default is `gemini-3.5-flash`. Existing shell variables take priority.

```powershell
.\.venv\Scripts\python.exe test_llm.py
```

This sends one sample question about resume parsers to Gemini and may consume quota. It sends no resume files. A successful run prints the answer. Offline tests alone cannot confirm live API access.

## Project structure

```text
data/job_description.txt    Public sample job posting
schemas/job_schema.py       JobDescription validation rules
services/llm_service.py     Gemini client and response handling
parsers/job_parser.py       Placeholder for job extraction
prompts/job_prompt.txt      Placeholder for extraction instructions
tests/test_job_schema.py    Schema tests
tests/test_llm_service.py   Mocked Gemini tests
main.py                     Local JSON example
test_llm.py                 Explicit live connection test
outputs/                    Generated locally, ignored by Git
.env.example                Configuration template without secrets
requirements.txt            Pinned dependencies
```

## Privacy and contributions

Keep credentials in the local environment and private resumes under `data/resumes/`. Only synthetic examples belong in tests and documentation. Review the staged diff and filenames before committing. Run the offline suite, update documentation where needed and use conventional commit messages.
