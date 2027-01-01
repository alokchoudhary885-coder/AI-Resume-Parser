# Deploy HireLens on Streamlit Community Cloud

This is a manual runbook. Start with an empty database and fictional test users. Keep the app private. Stop if either service requests payment or a billing upgrade. Never paste a secret in GitHub, chat, terminal arguments, screenshots or build logs.

## 1. Create a free Supabase project

1. Sign in at [Supabase](https://supabase.com/dashboard), choose a Free organization and select **New project**. Use a separate project for testing.
2. Pick an approved data region and a strong, unique database password. Save it in a password manager. Confirm the cost is zero before continuing. Wait for provisioning.
3. Keep the `hirelens` schema out of exposed API schemas. HireLens uses a server-side PostgreSQL connection. It needs neither a Supabase API key nor Supabase Auth.

## 2. Connect and initialize PostgreSQL

### Part 18.1 local setup

Stop Streamlit. Check the project reference in **hirelens-ai** and keep the free plan. Work from the Git checkout with the Python 3.14 virtual environment and runtime requirements installed. This section ends at local validation. Leave data transfer, deployment and billing untouched.

1. In [Database Roles](https://supabase.com/dashboard/project/_/database/roles), create a dedicated `hirelens_app` login with a unique strong password. Keep all memberships, admin, database creation, role creation, replication and RLS bypass privileges off. Store both passwords separately in a password manager. Setup checks the login and never issues SQL containing passwords.
2. Open **Connect**, choose **Session pooler** and **URI**, and copy the unmodified template. Expect a project-qualified `postgres` username, an AWS pooler hostname ending in `.pooler.supabase.com`, port 5432 and database `postgres`. Leave `[YOUR-PASSWORD]` or `[YOUR-DATABASE-PASSWORD]` in place. See the [Supabase pooler guide](https://supabase.com/docs/guides/database/connecting-to-postgres).
3. Run the following in interactive PowerShell. Do not use command-line credentials, pasted SQL, input redirection, terminal recording or an online encoder.

```powershell
.\.venv\Scripts\python.exe setup_supabase.py
```

4. Paste the URI into the masked prompt. Enter the raw project database password at the next prompt, then the separate application password. In Windows Terminal, type or paste one value at a time with Ctrl+V or right-click. Each prompt displays asterisks. Use Backspace to correct input and Enter to submit. A password receipt confirms input only. Wait for the login checks to complete.

   The script encodes special characters once. It accepts an omitted SSL mode or `?sslmode=verify-full` only. It uses verified TLS with the installed certifi CA bundle by default. If the pooler needs the [Supabase CA](https://supabase.com/docs/guides/platform/ssl-enforcement), download the trusted certificate from Database Settings to `private/supabase-ca.crt` and retry. This file overrides the default bundle. Never weaken TLS. Keep the local CA path out of hosted configuration.
5. Review the plan below. Press Enter to stop at a confirmation. Only type **INITIALIZE** after checking the target. Only type **SAVE** after the runtime checks pass and you intend to switch local storage. This replaces the top-level `DATABASE_URL` in `.streamlit/secrets.toml`, preserving Groq, Gemini, Google OAuth and other settings. The file contains an encoded, recoverable password. The writer checks Git ignore rules and applies current-user permissions on Windows before atomic replacement. It leaves `.env` unchanged.
6. Restart HireLens locally. Test with two approved accounts and fictional records only. Each account should see only its own jobs and history. To return to local SQLite, stop the app, remove only the local `DATABASE_URL` entry, ensure no other database URL is set, and restart in local mode with the localhost callback. Existing SQLite records remain separate.

### Local setup diagnostics

Retry with the same interactive PowerShell command from step 3. The script reports a fixed message for the failed check and suppresses raw driver errors. Share only the name of the failed check if you need help. Keep the URI, project details, credentials, secrets file and screenshots private.

| Check | What to do |
| --- | --- |
| Session pooler URI | Copy the Session pooler template again. Keep the project suffix and placeholder. Check port 5432, the database name and the SSL option in step 4. |
| Password encoding | Enter the original characters at the masked prompt, including literal percent signs. Setup checks that the encoded URL decodes to the same password. It cannot tell whether you typed an already encoded value. |
| SQLAlchemy or psycopg | Use the project's Python 3.14 environment. Restore the pinned packages with `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`. |
| CA file or TLS | Check read access and PEM format for the optional CA in step 4. A local CA file overrides certifi. A successful file check only confirms that CA certificates loaded. PostgreSQL checks the server certificate chain and hostname with [verify-full](https://www.postgresql.org/docs/current/libpq-ssl.html). Check the pooler hostname, system clock and trusted issuer. Keep verification enabled. |
| DNS or TCP | The socket check resolves the pooler and tries port 5432 with a five-second timeout per address. It sends no credentials. For DNS failures check the template, resolver and VPN. For TCP failures check project status, outbound firewall rules and Supabase network restrictions. |
| Authentication or pooler login | Check that the project, region and role belong together. Use the project database password for the migration login and the separate role password for the application login. API keys cannot authenticate these logins. |
| Role, grants or schema | Review Database Roles and the checks below. A missing schema requires first-time setup with the migration login. For an existing schema, review versions, objects, grants and RLS before retrying. Preserve the schema and its data. |
| Local save | Check TOML syntax privately, Git ignore rules and local file permissions. If initialization already committed, rerun verification without recreating the schema. |

### Migration and permission checks

- The setup uses `SELECT 1` and checks the actual TLS session and database identity. The migration login stays in memory. To check a previously initialized target with only the application login, substitute `hirelens_app` for the `postgres` username prefix while keeping the same project suffix and URI placeholder.
- With no `hirelens` schema, the confirmed transaction takes the existing migration lock, creates a new namespace, applies v1 (schema version, accounts and jobs) and v2 (analysis history), then installs grants and RLS. Creation fails if the namespace already exists. An error in this transaction rolls it back. No SQLite source is opened. There is no import, deletion or replacement of tables.
- The login has schema usage, usage on the jobs ID sequence, read-only schema version access, select/insert on accounts, select/insert/update/delete on jobs and select/insert/delete on history. The setup checks effective privileges, role attributes, active RLS and the expected policies. Keep `hirelens` out of exposed API schemas.
- Each job transaction sets `hirelens.owner` locally to the verified Google subject. Policies require a matching owner for reads and writes. The version row has a separate read policy. A trusted server controls this value. Anyone with the login can set it, so never distribute the login to HR users. Supabase Auth tokens are unnecessary.
- A successful initialization is committed before the independent runtime check. If that check or the file write fails, keep the schema and retry after reviewing the problem. Existing schemas always get read-only checks. Unexpected versions, permissions or policies require operator review. Do not drop tables or disable RLS to retry.

### Future upgrades only

Skip this section for Part 18.1. Before future changes, back up and test recovery. Review pending versions in `services/database.py`, grants and RLS, including the setup verifier. Use a separate clean checkout without any overriding Streamlit secrets. Supply the verified, correctly encoded migration-owner URI only at the hidden prompt. The generic upgrade command handles schema versions alone. Review and apply any new policies and grants separately before checking with the app login.

```powershell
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
