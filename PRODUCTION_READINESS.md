# HireLens production readiness

**Status on December 31, 2026** · Prepared for controlled staging. Production release is pending operator configuration and hosted verification. No deployment, billing change, cloud provisioning or real data migration was performed.

| Area | Evidence | Remaining checks |
| --- | --- | --- |
| Workflow | Existing Streamlit tests cover dashboard, job management, candidate search and review, saved shortlists, analytics and report content. Scoring rules are unchanged. | Verify mobile and desktop layout, fullscreen, contact handlers, inline PDF viewing and actual browser downloads on the intended host. |
| Providers | Fictional live Groq checks reached valid PDF and DOCX evaluations in separate runs. Retry behavior and failures are in [TESTING.md](TESTING.md). Gemini tests use mocks. | Confirm the approved provider, quota, privacy terms and request interval. A full two-document live batch did not complete in one run. |
| Storage | Local SQLite adoption, SQLAlchemy PostgreSQL 17 tests, owner filters, version checks, archived evidence and manual shortlists. No original upload files in the database. | Verify hosted TLS, pool size, role grants, region, restore drill and account isolation on the actual service. |
| Authentication | Verified Google issuer, unexpired claims, approved email and session subject checks exercised with fictional claims. | Register the real redirect, restrict app sharing, rotate secrets securely and test genuine Google login and revocation. |
| Data handling | Disabled downloads omit payloads. CSV formula guards, document limits, selected active-content rejections, evidence checks and sanitized application errors have regression coverage. | Review provider and host logging, malware controls, consent, retention and deletion obligations before accepting real documents. |

## Operator sign-off

- Follow [DEPLOYMENT.md](DEPLOYMENT.md). Confirm the reviewed commit on GitHub, install dependencies in the target environment, apply migrations and run the hosted smoke checks with fictional inputs first.
- Set the HR allowlist, per-session usage limits and provider pacing. Limits reset with sessions. Shared quotas require provider-side monitoring. Never log connection URLs, OAuth cookies, candidate records, prompts or raw SDK exceptions.
- Restrict database access and backups. The private schema and app ownership checks assume a trusted app server. Anyone with the runtime database credentials can read across accounts.
- Assign responsibility for manual archive purges, deletion of current jobs and expiry of downloaded copies and backups. Review access to retained Google subject IDs. Archives contain candidate information even when a newer analysis replaces the visible batch.
- Keep human review mandatory. Upload filters and prompt checks reduce risk but cannot establish the truth of resume claims or detect every harmful document or instruction. Do not make automated hiring decisions.
- Before changing versions, back up the database and test restoration in isolation. Pause intake on migration errors. Keep the previous deployment and database available until validation completes. Never auto-downgrade a database or silently redirect writes to SQLite.
