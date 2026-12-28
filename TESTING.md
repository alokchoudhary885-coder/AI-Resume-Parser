# HireLens Part 12 verification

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

## Live Groq check after key replacement confirmation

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
