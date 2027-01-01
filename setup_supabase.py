"""Interactive local setup for the Supabase Session pooler. No SQLite access."""
from contextlib import contextmanager
import getpass
import logging
from pathlib import Path
import re
import subprocess
import sys
import warnings

import certifi
import sqlalchemy as sa
import tomlkit

from services import database, supabase
from services.supabase import SetupError
from utils.private_file import private_write

ROOT = Path(__file__).resolve().parent
POOLER = re.compile(
    r"postgres(?:ql)?://(?P<role>postgres|hirelens_app)\.(?P<ref>[a-z0-9]{20})"
    r"(?::(?:\[YOUR-(?:DATABASE-)?PASSWORD\])?)?@"
    r"(?P<host>aws-[0-9]+-[a-z0-9]+(?:-[a-z0-9]+)+\.pooler\.supabase\.com)"
    r":5432/postgres(?:\?sslmode=verify-full)?"
)


def hidden(prompt, *, mask=False):
    if not sys.stdin.isatty():
        raise SetupError("Use an interactive PowerShell terminal. Redirected input is disabled.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt, echo_char="*" if mask else None)


def connection_url(uri, password):
    match = POOLER.fullmatch(uri)
    if not match:
        raise SetupError("Use the original Session pooler template, port 5432, database postgres. "
                         "Keep the password placeholder. Only sslmode=verify-full is accepted.")
    if not password or not password.isprintable():
        raise SetupError("Enter the unencoded database password separately.")
    ca = ROOT / "private" / "supabase-ca.crt"
    url = sa.URL.create("postgresql+psycopg", username=match["role"] + "." + match["ref"],
                        password=password, host=match["host"], port=5432, database="postgres",
                        query={"sslmode": "verify-full",
                               "sslrootcert": str(ca if ca.is_file() else certifi.where())})
    return database.postgres_url(url, production=True)


@contextmanager
def connected(url, *, readonly=True):
    engine = database.new_engine(url)
    try:
        with engine.begin() as db:
            if readonly:
                db.execute(sa.text("SET TRANSACTION READ ONLY"))
            db.execute(sa.text("SET LOCAL search_path = pg_catalog"))
            db.execute(sa.text("SET LOCAL statement_timeout = '30s'"))
            # Check the client-to-pooler TLS session, not the pooler's upstream link.
            if not db.connection.driver_connection.pgconn.ssl_in_use:
                raise SetupError("TLS is required.")
            if db.scalar(sa.text("SELECT 1")) != 1 or not db.scalar(sa.text("""
                SELECT current_database() = 'postgres' AND current_user = session_user
                       AND current_user = :role
            """), {"role": url.username.split(".")[0]}):
                raise SetupError("PostgreSQL connection or role verification failed.")
            yield db
    finally:
        engine.dispose()


def save_runtime(url):
    if not url.username.startswith("hirelens_app."):
        raise SetupError("Only the restricted application login may be saved.")
    target = ROOT / ".streamlit" / "secrets.toml"
    if target.resolve() != target.absolute():
        raise SetupError("Use a regular local secrets file.")
    for name in ("secrets.toml", ".secrets-pending"):
        if subprocess.run(["git", "check-ignore", "-q", "--", ".streamlit/" + name],
                          cwd=ROOT, capture_output=True).returncode:
            raise SetupError("Check that local secrets are untracked and ignored by Git.")
    doc = tomlkit.parse(target.read_text(encoding="utf-8-sig") if target.exists() else "")
    # SQLAlchemy encodes URL delimiters and percent signs from the raw password.
    value = url.render_as_string(hide_password=False).replace(" ", "%20")
    if database.postgres_url(value, production=True) != url:
        raise SetupError("Could not validate the encoded runtime connection.")
    doc["DATABASE_URL"] = value
    private_write(target, tomlkit.dumps(doc))


def setup():
    uri = hidden("Session pooler URI with password placeholder (masked): ", mask=True)
    url = connection_url(uri, hidden("Database password for the URI role (hidden): "))
    if url.username.startswith("postgres."):
        with connected(url) as db:
            print("Migration login, verified TLS and SELECT 1 passed.")
            fresh = supabase.needs_schema(db)
            if fresh:
                print("Plan for a new hirelens schema only: v1 accounts and jobs, v2 history, "
                      "restricted grants and owner RLS. No data import.")
            else:
                print("Existing schema detected. Verification only. No upgrades will run.")
            supabase.check_role(db)
        password = hidden("Separate hirelens_app password (hidden): ")
        if not password or not password.isprintable() or password == url.password:
            raise SetupError("Enter a valid application password distinct from the migration password.")
        runtime = url.set(username=url.username.replace("postgres.", "hirelens_app."), password=password)
        if fresh:
            with connected(runtime) as db:
                supabase.check_role(db)
            if input("Confirm the project in Supabase. Type INITIALIZE to create the new schema: ") != "INITIALIZE":
                print("Stopped before making changes.")
                return
            with connected(url, readonly=False) as db:
                supabase.initialize(db)
            print("New schema committed. Rerunning setup will only verify it.")
    else:
        runtime = url

    with connected(runtime) as db:
        supabase.verify_runtime(db)
    print("Application SELECT 1, verified TLS, schema version, permissions and RLS passed.")
    if input("Type SAVE to set or replace only DATABASE_URL in local Streamlit secrets: ") == "SAVE":
        save_runtime(runtime)
        print("Local runtime configured. Restart HireLens for fictional testing only.")
    else:
        print("Local settings unchanged.")


def main():
    previous = logging.root.manager.disable
    try:
        # Driver warnings and errors may include connection details.
        logging.disable(logging.CRITICAL)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            setup()
        return 0
    except SetupError as error:
        print(error)
    except (KeyboardInterrupt, EOFError):
        print("Setup stopped.")
    except Exception:
        print("Setup failed. Check connection, verified CA, roles, schema and local file permissions. "
              "See DEPLOYMENT.md. No local connection saved.")
    finally:
        logging.disable(previous)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
