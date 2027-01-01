# HireLens AI · Intelligent Resume Analysis

HireLens AI is a Streamlit workspace for comparing resumes against a job description. Review documented coverage, inspect evidence and manually shortlist candidates. A coverage rating never makes a hiring decision.

## Part 18.1 · Connect locally to Supabase

For a new project, stop Streamlit and create a dedicated **hirelens_app** login in Supabase Database Roles. Use a unique password and no memberships or elevated rights. Keep the **hirelens** schema out of the Data API. See the [setup and migration plan](DEPLOYMENT.md#2-connect-and-initialize-postgresql) before continuing.

From the repository root in an interactive PowerShell terminal with Git and the Python 3.14 environment installed, run

```powershell
.\.venv\Scripts\python.exe setup_supabase.py
```

Paste the **Session pooler** URI template for the correct project, with its password placeholder intact. Enter the raw database password and the separate application password when prompted. All three prompts show `*` as you type or paste. In Windows Terminal, use **Ctrl+V** or right-click to paste, **Backspace** to correct input and **Enter** to submit. Each password gets a receipt confirmation. Authentication is checked separately.

Setup validates the template before asking for a password. It checks password encoding, drivers, the CA file, DNS and TCP port 5432, then verifies TLS with `verify-full`, authentication, permissions and schema state. If a check fails, follow the [setup diagnostics](DEPLOYMENT.md#local-setup-diagnostics) and retry. Keep credentials and connection details private.

**INITIALIZE** creates the two schema revisions and owner RLS only in a new namespace. Existing schemas get read-only checks. **SAVE** switches the local app to PostgreSQL using only the restricted login in ignored Streamlit secrets. Enter skips each confirmation. Restart the dashboard and use fictional records only. SQLite stays on disk. There is no data transfer, deployment or billing step.

## Parts 16 and 17 · Storage and deployment

See [deployment instructions](DEPLOYMENT.md), [production readiness](PRODUCTION_READINESS.md) and [verification results](TESTING.md). Use Python 3.14 for the tested environment. Install `requirements-dev.txt` for pytest.

- Local development uses `APP_ENV=local` with an empty `DATABASE_URL` and upgrades SQLite in place on first database access. Back up existing databases first. No user data is sent to PostgreSQL automatically.
- Use the setup above for first-time Supabase initialization. For future managed PostgreSQL upgrades, use a separate migration owner and review grants and RLS. Production mode or a hosted HTTPS OAuth callback requires PostgreSQL. Missing or invalid settings block storage. There is no SQLite fallback.
- `python -m migrate copy PATH --dry-run` checks a read-only offline SQLite snapshot. See the deployment guide for approval, empty-target checks, recovery and explicit import.
- Replacing a saved analysis archives the previous results, evidence, job description and manual shortlist. **Manage Jobs > Analysis history** lets the owner download a snapshot and confirm purging archived versions older than `HISTORY_RETENTION_DAYS` (default 90). Purging is manual. Confirmed job deletion also deletes that job's history. The owner's Google subject remains in the HR account table.
- The hosted template is `.streamlit/secrets.toml.example`. The local template is `.streamlit/secrets.example.toml`. Never commit filled templates, private documents or database backups.

## Start the dashboard

From the project root in PowerShell, with the project virtual environment created, run

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

Open [HireLens locally](http://localhost:8501) and sign in with an approved Google account. The dashboard shows your saved jobs or a first-job action. No sample candidates are loaded. Inter is bundled under the SIL Open Font License.

- The home dashboard shows hiring stages and job status until results exist. Coverage and rating charts then summarize the latest saved batch per job for the signed-in account. Each application counts once per job. Opening a reviewed role narrows the graphs to its current batch.
- **Dashboard** shows actual file counts, coverage, candidate profiles, exceptions and report downloads.
- **Manage Jobs** lets approved HR users create jobs and reopen saved results.
- **New Analysis** lets you paste a job or upload TXT, PDF or DOCX, and add PDF or DOCX resumes. Review local validation, confirm permission and select **Analyze Resumes**. Live analysis requires the selected provider key and may consume quota. The key indicator checks configuration only.
- **Candidates** supports search, filters, sorting, pagination, per-requirement evidence, contact links, JSON downloads, inline PDF viewing and DOCX text previews. Both formats support original file downloads.
- **Shortlisted** holds only your manual selections and exports their compact summaries.
- **Analytics** shows six interactive Plotly charts for the current batch. Job skill counts refer to matched job requirements.
- **Settings** controls the provider and session clearing. Use the sun or moon in the header to change theme. Use the fullscreen icon beside the theme button to enter or exit fullscreen in supported browsers. Esc also exits fullscreen.
- Collapse the sidebar to expand the workspace. On phones the navigation opens over the page. Cards, charts and candidate rows adapt to the available space when you resize or zoom.

The UI keeps documents in the current Streamlit session, validates upload bytes in memory and does not write private batch reports to the shared CLI output folder. Live results are saved in the configured database. Keep the database and downloads private.

### Google sign-in on Windows

Stop Streamlit first. Use the Google **Web application** OAuth client with the exact authorized redirect URI `http://localhost:8501/oauth2callback`. Keep the downloaded JSON outside the repository. After installing requirements, run from the project root in PowerShell

```powershell
.\.venv\Scripts\python.exe .\setup_google.py
if ($LASTEXITCODE -eq 0) { .\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 }
```

Select the JSON in the Windows picker. If no HR allowlist exists, enter your approved Google email in the local dialog. The script writes the client settings and a fresh random cookie secret to the ignored `.streamlit/secrets.toml` with Windows access restricted to your account. Rerunning rotates the cookie secret and invalidates existing sessions. Other settings are retained. Never share or commit the JSON, secrets file or `.env`.

Open [localhost](http://localhost:8501) using that hostname throughout login. Select **Sign in with Google**. Only verified Google emails in the comma-separated `HR_EMAILS` setting are authorized. To change access, edit the top-level setting above `[auth]` and restart. Streamlit secrets take precedence over shell variables and `.env`. Signed-out users cannot access the workspace.

## Part 13 - Manage Jobs and SQLite

1. Sign in with an approved Google account. Open **Manage Jobs > Create a job**, enter a title and description, then select **Save job**. This opens the existing live upload screen.
2. Upload resumes, confirm permission and run **Analyze Resumes**. The active job appears in the page header. Starting a live analysis without a selected job automatically creates one using the parsed role.
3. Return to **Manage Jobs** to see candidate and shortlist counts. Choose **Upload resumes** for an empty job or **View results** for a saved analysis. Use **New Analysis** to replace that job's batch after confirmation. Shortlist changes save immediately.
4. Under **Job details and editing**, renaming keeps existing results. Changing an analyzed description requires confirmation to archive that job's current results and shortlist. Alternatively, edit from the dashboard and confirm reanalysis. Deleting a job requires separate confirmation.

SQLite is included with Python. HireLens creates `private/hirelens.sqlite3` automatically. After a refresh, restart or logout, sign in with the same account and reopen the job on this machine. Session clearing leaves saved jobs intact.

The app scopes jobs to the verified Google subject. The database contains job descriptions, candidate contact details, matching evidence, scores, search fields, filenames and shortlists. It is unencrypted. Restrict filesystem access to trusted operators and protect any backups. The private directory, SQLite files and credentials are ignored by Git.

Original uploads, full extracted resume text and retry caches stay in the active session. Switching jobs releases them. Reopen saved results without AI calls, or upload files again for a new analysis. Changes in another tab may require reopening the job to avoid overwriting newer work.

## Part 12 - Verification and reuse

See [TESTING.md](TESTING.md) for the offline results, request counts, Windows reset investigation and browser limitations. Run the offline suite from the project root with `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider`.

Within the current session, changing the upload list reuses verified text for identical documents and rebuilds duplicate checks in input order. For the same provider and model, an unchanged job can reuse its parsed requirements and completed evaluations for identical resume text. An edited job requires explicit reanalysis. HireLens parses the new job and rematches the resumes, reusing validated resume fields. Clear the session to force a fresh evaluation.

Keep private reports outside the repository. The ignore rules cover the dashboard download names, including numbered browser copies. If a key was exposed, revoke it, replace it locally and restart the app before running any live checks. Never paste credentials into a chat or include them in logs.

## Part 11 - HR candidate review

- **Candidates** searches as you type across names, degrees, specializations, resume skills, work skills and project technologies. Select multiple skills to require all of them. Education matches any selected qualification. Combine these with experience status and years, coverage from 0 to 100, rating and shortlist status. Reset filters restores input order and the first page.
- **Review** keeps every successfully processed candidate available. Sort by coverage, name or experience. Unknown years stay visible by default and sort last. A narrowed year range includes only documented values. Sorting or filtering never changes the shortlist.
- **Shortlisted** shows your manual selection count. Use the bookmark or profile button to add or remove someone. Selections survive reruns in the same session. Clearing or replacing a live analysis requires confirmation.
- **Contact & background** shows the address and contact details. Call and Email open the configured device handlers only on click. Copy buttons require clipboard permission. Missing or invalid contact actions are disabled. Review original PDFs inline where supported. DOCX offers extracted text and an original file download. Open only trusted files.
- **Dashboard > View Job Description** shows the analyzed text and parsed requirements. Edit Job Description to reuse the original batch or upload replacements. A changed draft blocks reports, retry, analytics and candidate review. Discard edits to restore the original job or confirm replacement, give permission and click Reanalyze Resumes.
- **Export reports** offers complete compact results JSON, CSV, skipped files JSON and full batch reports. The shortlist has separate JSON and CSV downloads. Individual JSON stays in the profile. CSV protects formula-like text with a leading apostrophe. Reports may contain personal information. Store them privately.

Search, sorting, review, shortlisting and downloads run locally without AI requests. Search metadata and original documents remain separate from the compact results. Run the Streamlit interaction tests with `python -m pytest tests/test_frontend.py` using the project environment. They use fictional data and block both provider clients.

## Live AI providers

Keep credentials in a local, ignored `.env`. Use `.env.example` as a template if needed. Shell variables take precedence. Restart Streamlit after changing credentials or model names.

| Provider | Private key variable | Model variable | Default model |
| --- | --- | --- | --- |
| Groq | `GROQ_API_KEY` | `GROQ_MODEL` | `openai/gpt-oss-120b` |
| Google Gemini | `GEMINI_API_KEY` | `GEMINI_MODEL` | `gemini-3.5-flash` |

Groq is the default when configured. With only a Gemini key, new sessions start on Gemini. Choose a provider in **Settings**. **Test Connection** checks model metadata without sending documents. The dashboard pins the selection for the entire analysis. Switching providers closes the active workspace and clears uploads and consent. Saved jobs remain available. No failure triggers a provider switch or a demo result.

The CLI uses the same defaults independently of the dashboard. Python callers can wrap a whole batch in `with use_provider("gemini"):` from `services.llm_service`. Groq uses strict JSON Schema and Gemini uses structured JSON. The parsers validate responses with Pydantic and verify matching evidence before local scoring.

### Groq structured output errors

HireLens uses [Groq strict structured outputs](https://console.groq.com/docs/structured-outputs) with all fields required and extra properties forbidden, including in nested objects. A structured Groq HTTP 400 with code `json_validate_failed` triggers one additional attempt for that stage only. It keeps the same input, model and schema, adds formatting instructions and never sends the rejected output back. This extra request counts toward usage limits. Local Pydantic failures and unsupported evidence do not trigger automatic retries. Failed candidates receive no score.

**New Analysis** shows job parsing errors. **Dashboard > Failed files** identifies resume parsing, semantic matching or scoring for new failures. Previously saved failures have no stage information. If matching fails, retry in the same upload session to reuse the parsed resume and job.

### Groq cooldowns and batch pacing

Groq GPT-OSS-120B remains the primary model. Each generation has **at most two attempts**, including any schema correction. HTTP 429, 408, 500, 502, 503, 504 and network timeouts qualify for one automatic retry when the delay is at most 60 seconds. Every attempt passes authorization and usage checks. An explicit quota or billing exhaustion response requires manual review. No failure changes providers or generates a substitute score.

The app honors Retry-After seconds and HTTP dates, rounding up. Without a valid header it waits 60 seconds for 429, 10 for 503 and 3 for other transient Groq errors. During automatic recovery the active screen counts down. Longer waits and repeated failures leave **Dashboard > Retry Failed Files** disabled until the countdown expires. For a failed job parse use **New Analysis**. Leaving the screen can interrupt automatic recovery. Resume in the same session to keep stage checkpoints.

Set the optional environment variable `GROQ_REQUEST_INTERVAL_SECONDS` before starting Streamlit to space Groq request starts (default 3 seconds, accepts 0 to 3600, including fractions). For example, use `$env:GROQ_REQUEST_INTERVAL_SECONDS = "6"` in PowerShell for about ten starts per minute. Zero disables extra pacing. The app serializes requests per provider within one process. Separate workers and other clients sharing the key can still consume quota. Adjust pacing for your account and token usage. Session request and analysis limits still apply.

Matching sends compact JSON and requests concise explanations while keeping all evidence checks. Manual retry reuses completed parsing and matching stages and appends recovered results without moving shortlisted candidates. If a replacement batch has unfinished files, the previous saved results and shortlist remain in Manage Jobs while recovery continues in a separate job.

Run the offline suite and optional live check separately. The live command sends a fictional job and resume to Groq and uses three generation requests when each stage succeeds on the first attempt.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m examples.live_groq
```

## Architecture and workflow

| Component | Responsibility |
| --- | --- |
| `main.py` | Read `data/job_description.txt`, run the parser, write `outputs/job.json` and print formatted JSON. |
| `parsers/job_parser.py` | Reject empty input, load the prompt, derive a JSON schema and validate the response. |
| `prompts/job_prompt.txt` | Define the HR extraction task, field meanings and missing-data rules. |
| `services/llm_service.py` | Reuse the Groq and Google Gen AI clients, send separate instructions and content, handle API errors. |
| `schemas/job_schema.py` | Define the Pydantic v2 JobDescription model shared by the request and local validation. |
| `tests/` | Check the model, mocked SDK, parser and command-line behavior offline. |

### Prompt engineering and structured output

The system prompt tells the model to treat the document as untrusted data, ignore embedded instructions, preserve meaning and avoid guesses. The posting goes in the user message. Prompt instructions reduce risk but cannot guarantee factual accuracy.

The service requests `application/json` with a JSON schema derived from `JobDescription.model_json_schema()`. The provider is asked to return all six keys. Pydantic then checks the response with `model_validate_json()`, rejecting extra fields, invalid types, blank strings and negative years. A missing title fails validation. Unknown experience is `null`, while explicit zero is `0`. Unspecified lists are empty. Review the result against the posting before using it.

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

Configure a provider as described above before running live commands.

Review the UTF-8 sample in `data/job_description.txt` first. Running the next command sends the posting and system prompt to the selected provider and may consume quota. A run normally makes one generation request. The Groq retry rule above applies.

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

The demo regenerates `sample_resume.pdf` and `sample_resume.docx` in the reserved `data/resumes/fictional/` folder. Keep private documents outside this subfolder. It prints the cleaned text and character counts and writes `outputs/sample_pdf_text.txt` and `outputs/sample_docx_text.txt`. Tests build their own fixtures in temporary folders. No AI calls are made.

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

Run the full offline test suite with the development dependencies installed. For a live demo configure a provider as above, then run

```powershell
.\.venv\Scripts\python.exe -m examples.demo_resume_parser
```

The demo creates a fresh fictional Part 5 PDF in a temporary folder. It sends only the extracted sample text, schema and system instructions to the selected provider. A run normally requests one generation and may consume quota. Successful runs print formatted JSON and write `outputs/parsed_resume.json`. The Part 4 example remains in `outputs/resume.json`. Check the exit code and stderr before trusting an existing file after a failure.

### Architecture

1. `parse_resume_file(path)` validates file contents and extracted text locally. For text that is already available, `parse_resume(text)` applies the same resume content checks.
2. `prompts/resume_prompt.txt` defines extraction rules. Resume content goes in a separate untrusted user message. The model is instructed to ignore embedded requests, keep jobs separate, exclude academic projects from employment and count overlapping months once.
3. The shared AI service requests application/json using an expanded version of the Resume schema. Nested Experience, Education and Project objects appear in arrays. Each resume request allows 120 seconds per attempt. A server can still return HTTP 504 earlier.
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

The unit tests mock both providers. Check live values against the source, especially dates, overlapping jobs and skill attribution. Validation does not prove factual accuracy or prevent every prompt injection. There is no scoring.

**Privacy:** Both parser entry points transmit resume text to the selected provider. Use only documents you have permission to process externally. Keep private files and extracted JSON out of logs and version control. Use the Part 5 reader alone for local extraction.

## Part 7 - Evidence-based semantic matching

Call `match_job_resume(job, resume)` with validated `JobDescription` and `Resume` objects.
The shared AI client requests JSON using the Pydantic schema. Each comparison includes
the original requirement, status, explanation and, when supported, an exact quote and
source path such as `experiences[0].responsibilities[0]`. Pydantic checks status groups
even when reloading a saved result. The service also checks citations against the inputs.
Remove contact information from the posting before running the demo. Detected contact
details block the request so the original requirement text can be preserved.

Generate both parsed inputs first. Check the saved job against the current posting, then run the matching demo.

~~~powershell
.\.venv\Scripts\python.exe -m examples.demo_matching
~~~

The demo validates outputs/job.json and outputs/parsed_resume.json. A newer job description or a mismatch in role or skills triggers a warning on stderr. This is a heuristic. Matching still uses the saved job. Run main.py separately to refresh it if necessary. Each live command may consume AI quota.

- Exact matches use the same term. Semantic matching also recognizes equivalent terms like ML and Machine Learning, NLP and Natural Language Processing, JS and JavaScript, or Postgres and PostgreSQL. Java and JavaScript remain distinct.
- The provider receives the job and selected qualifications. The service excludes contact fields, employers, institutions, graduation year and overall experience totals. It masks repeated identifiers in free text. This cannot guarantee anonymity. Inspect free text before transmitting it.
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

## Part 8.1 - Validate uploads before AI

Use a fresh set for each upload session. Pass the same set for each file in that session.
The example makes an API request only for an accepted, unique resume.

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
raises on invalid input. Provider errors still propagate separately.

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
  request counts for that session even if the provider fails.

## Part 9 - Multiple resumes for one job

Install the development requirements for the fictional PDF and DOCX generator.
The default demo mocks the provider and uses real extraction, validation, matching
checks and scoring. It creates five fictional resumes, one copy and one PNG in
a temporary folder. It never reads your private resume folder.

```powershell
.\.venv\Scripts\python.exe -m examples.demo_batch
.\.venv\Scripts\python.exe -m pytest -q
```

The optional live demo uses the same fictional inputs and requires a configured
API key. Without retries a successful run can use 11 requests, one job parse and two requests
per unique resume. Both demos replace the local batch reports and print only
the counts. Save previous reports elsewhere first if you need them.

```powershell
.\.venv\Scripts\python.exe -m examples.demo_batch --live
```

### Using your own files

Keep a validated job in `outputs/job.json` and place resumes directly under
`data/resumes/incoming/`, for example `first.pdf` and `second.docx`. The following
code makes live requests for accepted resumes. Only use files you have permission
to send to the selected provider.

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
bytes skip extraction. Different files with the same normalized text skip AI processing.
Processing is sequential with the bounded Groq retry described above. One failed file does not
stop the next. Each file counts once, and no score triggers a hiring decision.

| Private report under `outputs/` | Contents |
| --- | --- |
| `batch_results.json` | Compact five-field summaries in successful input order |
| `batch_evidence.json` | Filename and detailed matching evidence in the same order |
| `skipped_resumes.json` | Invalid files and duplicates with reasons |
| `review_required.json` | Files flagged by local text checks before AI |
| `failed_resumes.json` | Processing errors including HTTP 429 and 504 |
| `batch_summary.json` | Total, processed, duplicates, invalid, manual review and failed counts |

## Privacy and contributions

Keep credentials in the local environment and private resumes under `data/resumes/`. Use only synthetic or public examples in versioned files. Review staged changes before committing. Run the offline suite, update documentation where needed and use conventional commits.
