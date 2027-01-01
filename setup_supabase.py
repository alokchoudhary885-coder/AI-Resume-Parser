"""Interactive local setup for the Supabase Session pooler. No SQLite access."""
from contextlib import contextmanager
import getpass
import logging
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import warnings

from utils.private_file import private_write

DRIVER_ERROR = ("Check the Python 3.14 virtual environment and reinstall the pinned "
                "SQLAlchemy and psycopg 3 binary dependencies with "
                r".\.venv\Scripts\python.exe -m pip install -r requirements.txt")

try:
    import certifi
    import psycopg
    import sqlalchemy as sa
    import tomlkit

    from services import database, supabase
    from services.supabase import SetupError
except (ImportError, OSError):
    if __name__ == "__main__":
        raise SystemExit(DRIVER_ERROR) from None
    raise

ROOT = Path(__file__).resolve().parent
POOLER = re.compile(
    r"postgres(?:ql)?://(?P<role>postgres|hirelens_app)\.(?P<ref>[a-z0-9]{20})"
    r"(?::(?:\[YOUR-(?:DATABASE-)?PASSWORD\])?)?@"
    r"(?P<host>aws-[0-9]+-[a-z0-9]+(?:-[a-z0-9]+)+\.pooler\.supabase\.com)"
    r":5432/postgres(?:\?sslmode=verify-full)?"
)
DNS_ERROR = ("DNS resolution failed. Copy the Session pooler template again and "
             "check your network, VPN and DNS settings.")
TCP_ERROR = ("TCP connection to port 5432 failed. Check project availability, "
             "network restrictions and outbound firewall rules.")
CA_ERROR = ("Cannot load the trusted CA bundle. Check read permissions and the PEM file "
            "at private/supabase-ca.crt if present, or reinstall certifi.")
TLS_ERROR = ("TLS certificate verification failed. Check the Session pooler hostname, "
             "system clock and trusted CA per DEPLOYMENT.md. Keep sslmode=verify-full.")
ENCODING_ERROR = ("Password encoding failed. Enter the original password separately, "
                  "without URL encoding, quotes or line breaks.")


def hidden(prompt):
    if not sys.stdin.isatty():
        raise SetupError("Use an interactive PowerShell terminal. Redirected input is disabled.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        # Windows Terminal delivers Ctrl+V and right-click paste as ordinary input.
        value = getpass.getpass(prompt, echo_char="*")
    if "\x16" in value:
        raise SetupError("The terminal did not handle Ctrl+V. Retry with right-click paste "
                         "or enable the Ctrl+V paste shortcut in Windows Terminal.")
    return value


def validate_uri(uri):
    match = POOLER.fullmatch(uri)
    if not match:
        raise SetupError("Invalid Session pooler URI. Copy the template from Connect with "
                         "the project-qualified login, password placeholder, port 5432 and "
                         "database postgres. Only sslmode=verify-full is accepted.")
    return match


def encoded_url(url):
    # Check the same serialization used for Streamlit without changing the driver password.
    try:
        value = url.render_as_string(hide_password=False).replace(" ", "%20")
        if database.postgres_url(value, production=True) == url:
            return value
    except (database.StorageError, UnicodeError, ValueError):
        pass
    raise SetupError(ENCODING_ERROR)


def validate_password(password):
    if not password or not password.isprintable():
        raise SetupError(ENCODING_ERROR)


def connection_url(uri, password):
    match = validate_uri(uri)
    validate_password(password)
    ca = ROOT / "private" / "supabase-ca.crt"
    try:
        ca.stat()
    except FileNotFoundError:
        if ca.is_symlink():
            raise SetupError(CA_ERROR) from None
        ca = certifi.where()
    except OSError:
        raise SetupError(CA_ERROR) from None
    url = sa.URL.create("postgresql+psycopg", username=match["role"] + "." + match["ref"],
                        password=password, host=match["host"], port=5432, database="postgres",
                        query={"sslmode": "verify-full", "sslrootcert": str(ca)})
    url = database.postgres_url(url, production=True)
    encoded_url(url)
    return url


def check_driver():
    if (not sa.__version__.startswith("2.") or not psycopg.__version__.startswith("3.")
            or not hasattr(psycopg.pq.PGconn, "ssl_in_use")):
        raise SetupError(DRIVER_ERROR)


def preflight(url):
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cafile=url.query["sslrootcert"])
        if not context.cert_store_stats()["x509_ca"]:
            raise SetupError(CA_ERROR)
    except (OSError, ValueError):
        raise SetupError(CA_ERROR) from None
    # create_connection resolves DNS and tries the returned addresses. No credentials sent.
    try:
        with socket.create_connection((url.host, 5432), timeout=5):
            pass
    except socket.gaierror:
        raise SetupError(DNS_ERROR) from None
    except OSError:
        raise SetupError(TCP_ERROR) from None
    print("Driver, CA file, DNS and TCP port 5432 checks passed.")


def database_failure(error, *, runtime, fallback):
    """Classify locally. libpq connection failures often have no SQLSTATE."""
    cause = getattr(error, "orig", error)
    state = getattr(cause, "sqlstate", None)
    detail = str(cause).lower()
    if isinstance(cause, socket.gaierror) or any(
            s in detail for s in ("could not translate host", "getaddrinfo failed", "name resolution")):
        return DNS_ERROR
    if "root certificate file" in detail or "could not load root certificate" in detail:
        return CA_ERROR
    if isinstance(cause, ssl.SSLError) or "certificate" in detail or "verify failed" in detail:
        return TLS_ERROR
    if any(s in detail for s in ("ssl error", "ssl connection", "does not support ssl",
                                 "tls handshake", "ssl handshake", "tls negotiation")):
        return ("TLS negotiation failed. Check the Session pooler endpoint and network "
                "for TLS interception. Keep sslmode=verify-full.")
    if "tenant or user not found" in detail or state == "3D000":
        return ("Pooler project or login not found. Recopy the Session pooler template "
                "for this project and check the role in Database Roles.")
    if state in ("28000", "28P01") or any(
            s in detail for s in ("authentication failed", "invalid password", "no password supplied")):
        login = "separate hirelens_app password" if runtime else "project database password"
        return ("PostgreSQL authentication failed. Check the role and project, then enter the "
                f"original {login} without URL encoding. Do not use an API key.")
    if state == "42501" or "permission denied" in detail:
        return ("PostgreSQL permission denied. Check CONNECT and the restricted grants "
                "in DEPLOYMENT.md." if runtime else
                "Migration permission denied. Check the migration login and its database "
                "and schema creation rights in DEPLOYMENT.md.")
    if state in ("3F000", "42P01", "42703", "42P06", "42P07"):
        return ("Schema objects are missing or conflict with setup. Review migrations "
                "and rerun verification. Keep existing tables intact.")
    if state in ("53300", "57P03") or "max client connections" in detail:
        return "Pooler unavailable or full. Check project status and idle sessions before retrying."
    if isinstance(cause, (TimeoutError, ConnectionError)) or any(
            s in detail for s in ("connection refused", "timeout expired", "network is unreachable")):
        return TCP_ERROR
    if isinstance(cause, (ImportError, sa.exc.NoSuchModuleError)) or any(
            s in detail for s in ("prepare_threshold", "invalid connection option", "unexpected keyword argument")):
        return DRIVER_ERROR
    return fallback


@contextmanager
def connected(url, *, readonly=True):
    runtime = url.username.startswith("hirelens_app.")
    engine = None
    failure = DRIVER_ERROR
    try:
        engine = database.new_engine(url)
        failure = ("PostgreSQL session failed after the TCP check. Verify project status, "
                   "pooler access and login settings in DEPLOYMENT.md.")
        with engine.begin() as db:
            failure = DRIVER_ERROR
            # Check the client-to-pooler TLS session, not the pooler's upstream link.
            if not db.connection.driver_connection.pgconn.ssl_in_use:
                raise SetupError("No active TLS session. Check the pooler and keep sslmode=verify-full.")
            failure = "Session checks failed. Verify the database, pooler mode and login privileges."
            if readonly:
                db.execute(sa.text("SET TRANSACTION READ ONLY"))
            db.execute(sa.text("SET LOCAL search_path = pg_catalog"))
            db.execute(sa.text("SET LOCAL statement_timeout = '30s'"))
            if db.scalar(sa.text("SELECT 1")) != 1:
                raise SetupError("SELECT 1 failed. Check project availability and retry.")
            if not db.scalar(sa.text("""
                SELECT current_database() = 'postgres' AND current_user = session_user
                       AND current_user = :role
            """), {"role": url.username.split(".")[0]}):
                raise SetupError("Unexpected database or role. Recopy the correct Session pooler template.")
            failure = ("Role or schema verification failed. Review the restricted grants, "
                       "migrations and RLS in DEPLOYMENT.md." if readonly else
                       "Schema initialization failed. Check migration rights and retry verification "
                       "before making further changes.")
            yield db
    except SetupError:
        raise
    except Exception as error:
        raise SetupError(database_failure(error, runtime=runtime, fallback=failure)) from None
    finally:
        if engine is not None:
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
    doc["DATABASE_URL"] = encoded_url(url)
    private_write(target, tomlkit.dumps(doc))


def setup():
    check_driver()
    uri = hidden("Session pooler URI with password placeholder (masked): ")
    role = validate_uri(uri)["role"]
    label = "Database" if role == "postgres" else "Application"
    url = connection_url(uri, hidden(f"{label} password (masked, unencoded): "))
    print(f"{label} password received.")
    preflight(url)
    if url.username.startswith("postgres."):
        with connected(url) as db:
            print("Migration login, verified TLS and SELECT 1 passed.")
            fresh = supabase.needs_schema(db)
            if fresh:
                if not db.scalar(sa.text("SELECT has_database_privilege(current_database(), 'CREATE')")):
                    raise SetupError("Migration login lacks CREATE on the database. Check the project "
                                     "and migration role before first-time setup.")
                print("Plan for a new hirelens schema only: v1 accounts and jobs, v2 history, "
                      "restricted grants and owner RLS. No data import.")
            else:
                print("Existing schema detected. Verification only. No upgrades will run.")
            supabase.check_role(db)
        password = hidden("Separate hirelens_app password (masked, unencoded): ")
        validate_password(password)
        print("Application password received.")
        if password == url.password:
            raise SetupError("Enter a valid application password distinct from the migration password.")
        runtime = url.set(username=url.username.replace("postgres.", "hirelens_app."), password=password)
        encoded_url(runtime)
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
        try:
            save_runtime(runtime)
        except SetupError:
            raise
        except tomlkit.exceptions.ParseError:
            raise SetupError("Invalid local secrets TOML. Check its syntax privately before retrying.") from None
        except Exception:
            raise SetupError("Local save failed. Check Git, file permissions and access to "
                             "Streamlit secrets. See DEPLOYMENT.md.") from None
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
    except getpass.GetPassWarning:
        print("Hidden input unavailable. Use an interactive PowerShell terminal.")
    except (ImportError, database.StorageError):
        print(DRIVER_ERROR)
    except (KeyboardInterrupt, EOFError):
        print("Setup stopped.")
    except Exception:
        print("Unexpected setup error. Check the virtual environment and retry using DEPLOYMENT.md.")
    finally:
        logging.disable(previous)
    print("No local connection saved.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
