# Deploy HireLens on Streamlit Community Cloud

This is a manual runbook. Start with an empty database and fictional test users. Keep the app private. Stop if either service requests payment or a billing upgrade. Never paste a secret in GitHub, chat, terminal arguments, screenshots or build logs.

## 1. Create a free Supabase project

1. Sign in at [Supabase](https://supabase.com/dashboard), choose a Free organization and select **New project**. Use a separate project for testing.
2. Pick an approved data region and a strong, unique database password. Save it in a password manager. Confirm the cost is zero before continuing. Wait for provisioning.
3. Keep the `hirelens` schema out of exposed API schemas. HireLens uses a server-side PostgreSQL connection. It needs neither a Supabase API key nor Supabase Auth.

## 2. Connect and initialize PostgreSQL

Open **Connect** in the Supabase project and choose **Session pooler**. Copy the PostgreSQL URI privately. Use the exact pooler host, username including the project reference and port 5432. The [Supabase connection guide](https://supabase.com/docs/guides/database/connecting-to-postgres) covers IPv4 session pooling and direct IPv6 connections. Use the database password, percent-encoding special characters in the password component locally. Never use an online encoder.

The URL has this shape, with placeholders only.

```text
postgresql://postgres.PROJECT_REF:ENCODED_PASSWORD@POOLER_HOST:5432/postgres?sslmode=verify-full
```

HireLens requires [verified TLS](https://www.postgresql.org/docs/17/libpq-ssl.html) for hosted and non-loopback connections. System roots are the default. If the endpoint requires a provider CA, obtain it from the provider and specify a trusted CA file using `&sslrootcert=/absolute/path/to/ca.crt` on the host. Check that the selected endpoint has a verifiable certificate before deployment. Do not downgrade TLS. Only `sslmode` and `sslrootcert` query options are supported.

From a **clean local checkout** with no overriding Streamlit secrets, create a virtual environment with Python 3.14 and install the runtime requirements. For this one-time operator step enter the migration owner's URL at the masked prompt. It must be able to create a schema and tables. Check the project reference first.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:APP_ENV = "production"
$secure = Read-Host "Migration owner URL" -AsSecureString
try {
    $env:DATABASE_URL = [System.Net.NetworkCredential]::new("", $secure).Password
    .\.venv\Scripts\python.exe -m migrate upgrade
} finally {
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    $secure.Dispose()
}
```

Expect **PostgreSQL schema is current**. The command applies pending versions transactionally. Never run it against an unrelated database. Back up before every future upgrade. The running app checks the version and has no need for DDL privileges.

Create a dedicated login role named `hirelens_app` with a strong private password in the database role manager. Do not grant administrator privileges, role memberships or bypass privileges. As the database owner run the following grants in SQL Editor, including after future schema changes.

```sql
REVOKE ALL ON SCHEMA hirelens FROM PUBLIC;
GRANT USAGE ON SCHEMA hirelens TO hirelens_app;
GRANT SELECT ON hirelens.schema_version TO hirelens_app;
GRANT SELECT, INSERT ON hirelens.hr_accounts TO hirelens_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON hirelens.jobs TO hirelens_app;
GRANT SELECT, INSERT, DELETE ON hirelens.analysis_history TO hirelens_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA hirelens TO hirelens_app;
```

Build the **runtime URL** using the new role's password and `hirelens_app.PROJECT_REF` for the session pooler username. Keep the migration owner's URL out of Streamlit. The application enforces account isolation using verified Google subjects. The database login has access across those accounts, so never distribute it to HR users.

### Optional data transfer after separate approval

Skip this for a fresh deployment. Use only an authorized offline copy with the app stopped. Keep the source and backup encrypted. Run the following from the checkout with the virtual environment. The default and `--dry-run` validate the source in read-only mode, print counts and never connect to a target.

```powershell
.\.venv\Scripts\python.exe -m migrate copy "C:\secure\approved-copy.sqlite3" --dry-run
```

After explicit migration approval, verify the counts and destination, stop all writers, and use the masked **migration owner** prompt above with the command inside the try block changed to the following.

```powershell
.\.venv\Scripts\python.exe -m migrate copy "C:\secure\approved-copy.sqlite3" --apply
```

The target must be upgraded and empty. The copy locks the application tables, assigns new job IDs, remaps history, checks totals and commits once. A failed copy rolls back its rows. Never clear a populated target to retry. Verify the same Google subjects can reopen their own jobs, scores, evidence and shortlists before switching over. Keep the old database intact and offline.

## 3. Prepare Streamlit Community Cloud

Sign in to [Community Cloud](https://share.streamlit.io/) with the GitHub account authorized for the repository. Choose **Create app** and the GitHub deployment option. Select `alokchoudhary885-coder/AI-Resume-Parser`, branch `main`, entry point `app.py`. Confirm GitHub contains the reviewed commit first. Choose an available app subdomain and record the exact HTTPS address. Under **Advanced settings**, select Python 3.14 if available, matching the tested environment. Verify the pinned dependencies on any other Python version before use. See [Streamlit deployment settings](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy).

## 4. Prepare private secrets

Copy the **contents** of [.streamlit/secrets.toml.example](.streamlit/secrets.toml.example) into the private **Secrets** editor in Advanced settings. Keep the top-level settings above `[auth]`. Never upload the completed file to GitHub.

- Keep `APP_ENV = "production"`. Paste the runtime PostgreSQL URL into `DATABASE_URL`.
- Set `HR_EMAILS` to the comma-separated verified Google addresses allowed to sign in. Empty denies all access. Start with a test account.
- Supply the desired Groq or Gemini key. Leave unused keys blank. Choose a request interval and per-session budgets below the provider quota. Retries count. These controls do not cap spending across sessions or workers.
- Set `HISTORY_RETENTION_DAYS` to the approved archive age. Purging needs an explicit HR confirmation. No background deletion runs.
- Generate a fresh cookie secret of at least 32 random bytes with a password manager. Keep it stable across restarts. Rotation signs users out.

## 5. Configure Google login

In [Google Cloud Console](https://console.cloud.google.com/), select your project and open **Google Auth Platform**. Configure branding, audience and test users as needed. In **Clients**, create a separate **Web application** OAuth client. Register the exact authorized redirect URI, replacing the example host with the chosen subdomain.

```text
https://YOUR-APP.streamlit.app/oauth2callback
```

Use the identical URI in `[auth].redirect_uri`. Paste the client ID and secret into the private editor. Keep Google's metadata URL as supplied. Check the domain and trailing path carefully against [Streamlit login configuration](https://docs.streamlit.io/develop/api-reference/user/st.login). Leave the local OAuth client and credentials unchanged.

## 6. Deploy from GitHub when authorized

Confirm the repository, branch, entry point, runtime, secrets, free plan and sharing restrictions. Select **Deploy** only when approved. Review sanitized build status. Restrict app sharing to approved viewers where supported. Future pushes to a connected branch may redeploy the app, so coordinate database upgrades before publishing schema changes.

## 7. Verify the deployment

1. Run `curl.exe --fail https://YOUR-APP.streamlit.app/_stcore/health` after startup. Expect HTTP 200. This [Streamlit health check](https://docs.streamlit.io/deploy/tutorials/docker) only checks server responsiveness.
2. Confirm signed-out and unapproved Google users cannot open the workspace. Sign in as a test HR account and create a fictional job. Restart and reopen it. Use a second approved test account to confirm it cannot see the first account's jobs, reports or history.
3. With an approved request budget, process a fictional PDF and DOCX. Inspect evidence, coverage, filters, graphs, preview, exports and manual shortlists. Reopen after logout. Original files should no longer be available. Verify reanalysis archives the prior batch and confirmed deletion removes the test job and its archives.
4. Check themes, fullscreen and mobile layout in real browsers. Inspect logs for accidental personal data or keys. If a check fails, keep the app private, stop intake and investigate before using real data.

## Backup and recovery

- Assign an operator, frequency, retention period and restore drill schedule. Check [Supabase backup availability](https://supabase.com/docs/guides/platform/backups) for your plan. Keep independent encrypted backups off the app host. Include jobs, accounts, version table, history and sequences. Save credentials separately in a secrets manager.
- With PostgreSQL client tools matching or newer than the server, configure a private libpq service `hirelens_backup` with verified TLS and a protected password file. Run `pg_dump --dbname=service=hirelens_backup --schema=hirelens --format=custom --file=NEW_UNIQUE_PATH.dump` using a **new** encrypted destination each time. Verify with `pg_restore --list NEW_UNIQUE_PATH.dump`. Never put database passwords on the command line.
- Restore to a **new empty** database using a separate service and `pg_restore --dbname=service=hirelens_restore --no-owner --no-acl --single-transaction NEW_UNIQUE_PATH.dump`. Reapply grants, verify the schema version and counts, honor deletion requests since the snapshot, then test ownership and reports. No destructive restore flags. Only switch the runtime URL and restart after approval. Keep the original database for rollback.
- For SQLite, stop the app and use SQLite's backup API or an offline consistent snapshot. Test a separate copy in isolation. Never commit local databases, archives or reports. A job deletion does not remove existing downloads or backups. Apply the organization's expiry rules to those separately.
