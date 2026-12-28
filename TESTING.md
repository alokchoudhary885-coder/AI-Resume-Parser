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

## Limits and diagnostics

Live provider testing was deferred pending confirmation of credential replacement. Zero live requests were made. Live latency, quotas and output quality remain unverified. The browser connection failed, so desktop and mobile appearance, OS clipboard, external contact handlers, PDF rendering and saving downloads to disk were not verified visually.

A Windows loopback socket reproduced WinError 10054 when the peer reset the connection. An offline test verifies that a wrapped provider reset is reported without leaking the payload or retrying automatically. The original incident lacks a traceback, so its source remains unknown. If it recurs, record the action, time and sanitized stack frames to distinguish provider traffic from a browser disconnect. Do not include keys or documents.
