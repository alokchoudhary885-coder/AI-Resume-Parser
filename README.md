# AI Resume Evaluator

The job description parser converts a plain-text job posting into six validated JSON fields using Gemini. Separating mandatory skills from preferences makes it easier to review requirements consistently. The resume parser extracts nested candidate records. Part 7 compares those records with job requirements using evidence-backed semantic matching. Scoring and a frontend are not implemented.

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

Install development dependencies before running the full offline suite. No API key is needed.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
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

`tests/test_resume_schema.py` covers nested errors, multiple records, missing information and JSON round trips. Part 6 reuses these models for structured extraction.

## Part 5 - Local PDF and DOCX text extraction

Install the development requirements for the full test suite and fictional demo. This includes the runtime dependencies and ReportLab, which generates the searchable PDF fixture. Reading existing documents only requires the runtime dependencies.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m examples.demo_file_reader
.\.venv\Scripts\python.exe -m pytest -q
```

The demo regenerates `sample_resume.pdf` and `sample_resume.docx` in the reserved `data/resumes/fictional/` folder. Keep private documents outside this subfolder. It prints the cleaned text and character counts and writes `outputs/sample_pdf_text.txt` and `outputs/sample_docx_text.txt`. Tests build their own fixtures in temporary folders. No Gemini calls are made.

### Reading an existing document

```python
from pathlib import Path
from utils.file_reader import read_resume

text = read_resume(Path("data/resumes/example.pdf"))
```

1. `read_resume` checks the path and selects the reader by the last extension, ignoring case.
2. `read_pdf` uses pypdf to read selectable text in page order. `read_docx` uses python-docx to walk body paragraphs and tables in order. A vertical bar separates table cells.
3. `clean_text` normalizes whitespace while retaining line breaks, Unicode and punctuation such as C++, C#, .NET and Node.js. The result is a string, ready for review.

Missing files, unsupported formats, locked PDFs, damaged documents and empty results raise exceptions. Mixed PDFs can contain photos. Image-only pages yield no text and there is no OCR. Multi-column PDFs can read out of order. Word headers and footers are included, but text boxes and embedded images may be missed.

## Part 6 - Structured resume extraction

Run the full offline test suite with the development dependencies installed. For a live demo configure GEMINI_API_KEY as above, then run

```powershell
.\.venv\Scripts\python.exe -m examples.demo_resume_parser
```

The demo creates a fresh fictional Part 5 PDF in a temporary folder. It sends only the extracted sample text, schema and system instructions to Gemini. One run requests one generation and may consume quota. Successful runs print formatted JSON and write `outputs/parsed_resume.json`. The Part 4 example remains in `outputs/resume.json`. Check the exit code and stderr before trusting an existing file after a failure.

### Architecture

1. `parse_resume_file(path)` validates file contents and extracted text locally. For text that is already available, `parse_resume(text)` applies the same resume content checks.
2. `prompts/resume_prompt.txt` defines extraction rules. Resume content goes in a separate untrusted user message. The model is instructed to ignore embedded requests, keep jobs separate, exclude academic projects from employment and count overlapping months once.
3. The shared Gemini service requests application/json using an expanded version of the Resume schema. Nested Experience, Education and Project objects appear in arrays. The resume request allows 120 seconds with no automatic retries. A server can still return HTTP 504 earlier.
4. Pydantic validates JSON locally, including nested field types, nonnegative durations, unknown fields and status. Missing scalar facts use null, lists use [] and missing experience status stays Unknown.

Illustrative output for a short fictional entry, independent of live API results

```json
{
    "name": "Alex Example",
    "email": null,
    "phone": null,
    "address": null,
    "total_experience_years": null,
    "experience_status": "Unknown",
    "skills": ["Python"],
    "experiences": [],
    "education": [],
    "projects": [
        {"project_name": "Lab demo", "description": null, "technologies_used": ["Python"]}
    ],
    "certifications": []
}
```

The unit tests mock Gemini. Check live values against the source, especially dates, overlapping jobs and skill attribution. Validation does not prove factual accuracy or prevent every prompt injection. There is no scoring.

**Privacy:** Both parser entry points transmit resume text to Gemini. Use only documents you have permission to process externally. Keep private files and extracted JSON out of logs and version control. Use the Part 5 reader alone for local extraction.

## Part 7 - Evidence-based semantic matching

Call `match_job_resume(job, resume)` with validated `JobDescription` and `Resume` objects.
The shared Gemini client requests JSON using the Pydantic schema. Each comparison includes
the original requirement, status, explanation and, when supported, an exact quote and
source path such as `experiences[0].responsibilities[0]`. Pydantic checks status groups
even when reloading a saved result. The service also checks citations against the inputs.
Remove contact information from the posting before running the demo. Detected contact
details block the request so the original requirement text can be preserved.

Generate both parsed inputs first. Check the saved job against the current posting, then run the matching demo.

~~~powershell
.\.venv\Scripts\python.exe -m examples.demo_matching
~~~

The demo validates outputs/job.json and outputs/parsed_resume.json. A newer job description or a mismatch in role or skills triggers a warning on stderr. This is a heuristic. Matching still uses the saved job. Run main.py separately to refresh it if necessary. Each live command may consume Gemini quota.

- Exact matches use the same term. Semantic matching also recognizes equivalent terms like ML and Machine Learning, NLP and Natural Language Processing, JS and JavaScript, or Postgres and PostgreSQL. Java and JavaScript remain distinct.
- Gemini receives the job and selected qualifications. The service excludes contact fields, employers, institutions, graduation year and overall experience totals. It masks repeated identifiers in free text. This cannot guarantee anonymity. Inspect free text before transmitting it.
- The response groups required skills, preferred skills, education and responsibilities by Matched, Partial Match, Not Found and Unclear. Not Found means missing evidence. It says nothing about undocumented abilities.
- Local checks verify job requirement coverage, status groups, citation paths, literal quotes and selected skill boundaries. Project and certification evidence stay separate from employment. For example, SQL inside MySQL alone is insufficient. A real quotation can still be irrelevant. Review the explanations and citations manually.
- Only cited professional periods count. Overlapping months are merged. When some dates are missing, the conservative lower bound is the larger of the merged dated history and the longest undated role. Reversed or future dates require review. Relevance and time spent on specific duties need human review, especially when only a role title is cited.
- Successful runs print JSON to stdout and save outputs/matching_result.json. No rating, percentage, ranking or hiring decision is produced. Document text is untrusted and prompt instructions alone cannot prevent every injection attempt.

## Part 8 - Compact coverage summary

Run the following command after Part 7 using the same saved job and resume.

```powershell
.\.venv\Scripts\python.exe -m examples.demo_scoring
```

The demo validates `outputs/job.json`, `outputs/parsed_resume.json` and
`outputs/matching_result.json` and checks the saved requirements and citations.
It prints only JSON and saves the same summary to `outputs/final_evaluation.json`.
Scoring runs offline. Keep both reports private. The last field, `candidate_details`,
contains contact information and reported total experience. Neither affects scoring.

Required skills carry 40%, preferred skills 10%, relevant experience 25%,
responsibilities 15% and education 10%. Each category averages full matches (1),
partial matches (0.5), missing evidence (0) and unclear evidence (0 pending review).
Empty categories and absent or zero experience minimums are excluded. The remaining
weights scale to 100%. No applicable requirements returns 0. Required skills take
priority over duplicates. Listed education options count once using the best match.

Only full matches and missing evidence appear in the compact lists. Check
`matching_result.json` for partial and unclear evidence. Experience and education
use null for partial, unclear or inapplicable requirements. Coverage is rounded to
two decimals before rating. Excellent starts at 90, Very Good at 75, Good at 60,
Bad at 40 and Very Bad covers lower scores. HR retains all hiring decisions.

## Part 8.1 - Validate uploads before Gemini

Use a fresh set for each upload session. Pass the same set for each file in that session.
The example makes a Gemini request only for an accepted, unique resume.

```python
import json
from parsers.resume_parser import process_resume_file

seen = set()
skipped = []
result = process_resume_file("data/resumes/example.pdf", seen)
if isinstance(result, dict):
    skipped.append(result)
    print(json.dumps(result))
else:
    resume = result  # Validated Resume for matching
```

Invalid files return a separate record such as
`{"file":"resume.png","status":"Skipped","reason":"Unsupported image format"}`.
Originals stay untouched. The existing `parse_resume_file(path, seen=seen)` API
raises on invalid input. Gemini errors still propagate separately.

- Configure limits in `utils/file_reader.py`. Defaults are 5 MiB per file, 50 PDF
  pages, 100,000 text characters, 500 Word archive entries and 25 MiB for expanded
  Word contents or PDF stream decoding work per stream. Signatures and document
  structure must match the PDF or DOCX extension.
- Short text (fewer than 25 letters), invoice or receipt headings, and fewer than
  two resume indicators trigger manual review. These English keyword checks can
  miss unusual layouts or languages. Freshers can qualify through skills and education.
- SHA-256 compares the file bytes and normalized full text, ignoring case,
  whitespace and common list separators. Formatting differences that change
  extracted words can prevent a match. Hashes stay in memory. An attempted
  request counts for that session even if Gemini fails.

## Part 9 - Multiple resumes for one job

Install the development requirements for the fictional PDF and DOCX generator.
The default demo mocks Gemini and uses real extraction, validation, matching
checks and scoring. It creates five fictional resumes, one copy and one PNG in
a temporary folder. It never reads your private resume folder.

```powershell
.\.venv\Scripts\python.exe -m examples.demo_batch
.\.venv\Scripts\python.exe -m pytest -q
```

The optional live demo uses the same fictional inputs and requires a configured
Gemini key. A successful run can use 11 requests, one job parse and two requests
per unique resume. Both demos replace the local batch reports and print only
the counts. Save previous reports elsewhere first if you need them.

```powershell
.\.venv\Scripts\python.exe -m examples.demo_batch --live
```

### Using your own files

Keep a validated job in `outputs/job.json` and place resumes directly under
`data/resumes/incoming/`, for example `first.pdf` and `second.docx`. The following
code makes live requests for accepted resumes. Only use files you have permission
to send to Gemini.

```python
from pathlib import Path
from schemas.job_schema import JobDescription
from services.batch_processor import process_resumes, save_batch

job = JobDescription.model_validate_json(Path("outputs/job.json").read_bytes())
folder = Path("data/resumes/incoming")
files = sorted(path for path in folder.iterdir() if path.is_file())
batch = process_resumes(job, files)
save_batch(batch)
```

The job is loaded once. Each batch tracks duplicates independently. Identical file
bytes skip extraction. Different files with the same normalized text skip Gemini.
Processing is sequential, with no automatic retries. One failed file does not
stop the next. Each file counts once, and no score triggers a hiring decision.

| Private report under `outputs/` | Contents |
| --- | --- |
| `batch_results.json` | Compact five-field summaries in successful input order |
| `batch_evidence.json` | Filename and detailed matching evidence in the same order |
| `skipped_resumes.json` | Invalid files and duplicates with reasons |
| `review_required.json` | Files flagged by local text checks before Gemini |
| `failed_resumes.json` | Processing errors including HTTP 429 and 504 |
| `batch_summary.json` | Total, processed, duplicates, invalid, manual review and failed counts |

## Privacy and contributions

Keep credentials in the local environment and private resumes under `data/resumes/`. Use only synthetic or public examples in versioned files. Review staged changes before committing. Run the offline suite, update documentation where needed and use conventional commits.
