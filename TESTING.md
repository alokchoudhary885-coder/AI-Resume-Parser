# HireLens verification

## Parts 16 and 17 verification, December 31, 2026

Windows, Python 3.14.7, project virtual environment. Baseline **284 passed**. The final suite with temporary PostgreSQL and SQLite passed **306 tests**, with zero failures and zero skips. `pip check` reported no broken dependencies. The runtime and development pins resolved in the installed Windows environment. Linux hosting remains untested.

Install `requirements-dev.txt` first. Without `PG_TEST_BIN` the PostgreSQL integration test skips. To include it, point the variable at a local PostgreSQL bin directory containing initdb, postgres and pg_ctl, then run the following from the project root.

```powershell
$env:PG_TEST_BIN = "C:\Program Files\PostgreSQL\17\bin"
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m pip check
```

The suite ignores the real database URL, secrets and provider keys. The integration test initializes a password-protected cluster under pytest's temporary directory on a random loopback port, then stops it. PostgreSQL 17.12 was used here. Coverage includes legacy SQLite adoption, schema upgrades, dry-run source integrity, migration into an empty target, transactional rollback, restricted runtime grants, owner separation, archived evidence, stale edits, shortlist persistence and job deletion. The suite also covers unsafe Office packages, PDF JavaScript, hidden CSV prefixes, disabled download payloads and instruction-like citations.

The staged source snapshot passed all 306 tests independently of local edits. Both TOML templates and the Streamlit configuration parsed successfully. A local loopback Streamlit process returned HTTP 200 and `ok` at `/_stcore/health` and was stopped after the check.

### Controlled live Groq test

Exactly **15 HTTP attempts**, including retries, to `openai/gpt-oss-120b`. Only the generated fictional job and PDF/DOCX fixtures from `examples.demo_batch` were used. A temporary harness used the committed matching prompt, counted HTTP client dispatches, disabled SDK retries and redirects, and set each run's hard cap to the remaining budget. JSON round trips and CSV row counts were checked in memory. No real resumes, saved database or output directory were used.

| Run | HTTP statuses in order | Result |
| --- | --- | --- |
| PDF and DOCX, initial | 200, 200, 200, 200, 429, 200 | Job and both parses passed. PDF scored 100. DOCX matching retried after 10.14 seconds. The response still failed the matching stage and no score was issued. The exact validation cause was not captured. |
| PDF and DOCX, after pacing fix | 200, 200, 200, 200, 429, 429 | PDF scored 100. The second 429 after 13.59 seconds stopped DOCX matching without a score. |
| DOCX only, 10-second interval | 200, 200, 200 | Job and DOCX parsed, evidence validated, score 50 and reports generated. |

The initial first HTTP gap was 2.65 seconds with a 3-second setting. Recording the actual HTTP dispatch fixed the early start. Measured gaps in the second run were 3.00, 3.01, 3.00, 3.00 and 13.59 seconds. The final run measured 10.01 seconds twice. No additional live quota was consumed for regression tests. The live checks preceded the final prompt and evidence hardening. Only automated tests exercised those final changes.

Real Google OAuth, Gemini, managed PostgreSQL TLS, browser rendering, Supabase backups and hosted deployment require separate verification. See [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md).

## Groq recovery checks, December 30, 2026

Run the full offline command below or focus on recovery with `.\.venv\Scripts\python.exe -m pytest -q tests/test_groq.py tests/test_frontend.py`. Tests use a fake clock, synthetic documents, temporary SQLite databases and mocked providers. No live quota is needed.

- The matching request returns HTTP 429 with Retry-After 38. The clock records 38 through 0, one job parse, one resume parse and two identical matching requests exactly 38 seconds apart.
- Tests cover the 60-second boundary, longer waits, HTTP dates, explicit quota exhaustion, timeouts, 500/502/503/504, pacing and the shared schema retry budget.
- Streamlit AppTest checks disabled and re-enabled retry controls across reruns. Separate tests verify scoring recovery without AI calls and stable shortlists. Browser timer scheduling and live provider limits require separate verification.

## Historical Part 12 baseline

Windows, project virtual environment, December 28, 2026. The baseline passed 215 tests. The final offline suite passed 221 tests with zero failures. `pip check` found no broken dependencies.

## Reproduce offline

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

- Streamlit AppTest exercised Dashboard, New Analysis, Candidates, Shortlisted, Analytics and Settings with fictional data. Checks covered file uploads, editing and discarding a job, explicit reanalysis, navigation, filters, sorting, themes, profiles, manual selections, retry and export payloads.
- Eight uploads yielded five successful PDF/DOCX evaluations, one duplicate, one invalid file and one image-only PDF for manual review. The mocked Groq client received one job request, five resume requests and five matching requests. Review interactions added zero calls. The real parsers, evidence validation, scoring and JSON/CSV generation ran locally.
- Adding a third resume to two reordered documents plus a duplicate required one new extraction, one new resume parse and one match. Changing the job triggered three fresh matches and no repeated resume parses.
- Scoring tests covered partial and unclear evidence, missing skills, overlapping periods, alternative degrees, normalized weights, rating thresholds and compact JSON. Uncertainty remains in the detailed evidence.
- Tests checked session separation, demo folder cleanup, credential masking and fictional markers in captured logs. Live-mode uploads are validated in memory. Git checks found no tracked credentials, resumes or generated reports. Keep private exports outside the repository.

## Historical live Groq check before automatic cooldown recovery

One fictional job, one PDF and one DOCX were submitted to `openai/gpt-oss-120b` after the offline suite passed. The HTTP client recorded five generation requests in order.

| Operation | HTTP status | Outcome |
| --- | --- | --- |
| Job parsing | 200 | Validated |
| PDF parsing | 200 | Validated |
| PDF matching | 200 | Validated, local score 100 (Excellent), human review required |
| DOCX parsing | 200 | Validated |
| DOCX matching | 429 | Rate limit, retry delay 10 seconds, no score |

One of two evaluations completed. JSON round-trip and CSV export preserved the successful result. No automatic retries or provider switches occurred. No live documents or responses were saved. Gemini was tested offline only.

## Limits and diagnostics

The browser connection failed, so desktop and mobile appearance, OS clipboard, external contact handlers, PDF rendering and saving downloads to disk were not verified visually.

A Windows loopback socket reproduced WinError 10054 when the peer reset the connection. An offline test verifies that a wrapped provider reset is reported without leaking the payload or retrying automatically. The original incident lacks a traceback, so its source remains unknown. If it recurs, record the action, time and sanitized stack frames to distinguish provider traffic from a browser disconnect. Do not include keys or documents.
