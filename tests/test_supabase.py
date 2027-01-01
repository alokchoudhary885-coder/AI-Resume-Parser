"""Mocked Supabase setup. Never connect to a provider or read real settings."""
import getpass
import socket
import ssl
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
import warnings

import pytest
import sqlalchemy as sa
import tomlkit

import setup_supabase as setup
from services import database, supabase

URI = ("postgresql://postgres.abcdefghijklmnopqrst:[YOUR-PASSWORD]"
       "@aws-0-test-region-1.pooler.supabase.com:5432/postgres")
RUNTIME = URI.replace("://postgres.", "://hirelens_app.")
OWNER_PASSWORD = "fake-migration-only"
APP_PASSWORD = "fictional+@:/#?%25$ []!"


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "ROOT", tmp_path)
    monkeypatch.setattr(setup.sys.stdin, "isatty", lambda: True)
    target = tmp_path / ".streamlit" / "secrets.toml"
    target.parent.mkdir()
    target.write_text('GROQ_API_KEY="offline1"\nGEMINI_API_KEY="offline2"\n'
                      '[auth]\nclient_secret="offline3"\ncookie_secret="offline4"\n')
    (tmp_path / ".env").write_text("# untouched")
    (tmp_path / "private").mkdir()
    (tmp_path / "private/hirelens.sqlite3").write_bytes(b"untouched")
    return target


@pytest.mark.parametrize("uri", [
    URI.replace("5432", "6543"), URI + "?sslmode=require", URI + "?sslmode=disable",
    URI + "?sslmode=verify-full&sslmode=disable", URI + "?sslrootcert=bad",
    URI + "?host=localhost", URI + "#fragment", URI.replace(".com", ".com.invalid"),
    URI.replace("postgres.", "service_role."), URI.replace("[YOUR-PASSWORD]", "embedded"),
    URI.replace("postgresql:", "http:"), URI.replace("aws-0-test-region-1.pooler", "db"),
    URI + "/other", URI.replace("abc", "@@"), URI.replace("abc", ""), URI + "\n",
])
def test_invalid_template(uri):
    with pytest.raises(setup.SetupError):
        setup.connection_url(uri, APP_PASSWORD)


def test_local_ca(local):
    path = setup.ROOT / "private/supabase-ca.crt"
    path.touch()
    url = setup.connection_url(URI + "?sslmode=verify-full", OWNER_PASSWORD)
    assert url.query == {"sslrootcert": str(path), "sslmode": "verify-full"}
    assert url.password == OWNER_PASSWORD


def test_no_echo_fallback(local, monkeypatch):
    def fallback(*args, **kwargs):
        warnings.warn("would echo", getpass.GetPassWarning)
        pytest.fail("unsafe fallback")

    monkeypatch.setattr(getpass, "getpass", fallback)
    assert setup.main() == 1
    monkeypatch.setattr(setup.sys.stdin, "isatty", lambda: False)
    with pytest.raises(setup.SetupError, match="interactive"):
        setup.hidden("test")


@pytest.fixture
def mocked(local, monkeypatch):
    monkeypatch.setattr(socket, "create_connection", MagicMock())
    password = Mock(side_effect=[URI, OWNER_PASSWORD, APP_PASSWORD])
    monkeypatch.setattr(getpass, "getpass", password)
    engine = MagicMock()
    db = engine.begin.return_value.__enter__.return_value
    db.scalar.return_value = 1
    monkeypatch.setattr(database, "new_engine", Mock(return_value=engine))
    monkeypatch.setattr(supabase, "needs_schema", Mock(return_value=True))
    monkeypatch.setattr(supabase, "check_role", Mock())
    monkeypatch.setattr(supabase, "initialize", Mock())
    monkeypatch.setattr(supabase, "verify_runtime", Mock())
    monkeypatch.setattr("builtins.input", Mock(side_effect=["INITIALIZE", "SAVE"]))
    # Keep the real Windows ACL calls in private_write.
    run = setup.subprocess.run

    def check(args, **kwargs):
        if args[0] == "git":
            return Mock(returncode=0)
        return run(args, **kwargs)

    monkeypatch.setattr(setup.subprocess, "run", check)
    return db


def test_confirmed_setup(local, mocked, capsys, caplog):
    before = tomlkit.parse(local.read_text()).unwrap()
    assert setup.main() == 0
    assert [call.kwargs["echo_char"] for call in getpass.getpass.call_args_list] == ["*", "*", "*"]
    assert any(str(call.args[0]) == "SELECT 1" for call in mocked.scalar.call_args_list)
    supabase.initialize.assert_called_once()
    supabase.verify_runtime.assert_called_once()
    doc = tomlkit.parse(local.read_text()).unwrap()
    saved = doc.pop("DATABASE_URL")
    assert before == doc
    assert OWNER_PASSWORD not in saved and "%40" in saved and "%2525" in saved
    assert database.postgres_url(saved, production=True) == setup.connection_url(RUNTIME, APP_PASSWORD)
    assert (setup.ROOT / ".env").read_text() == "# untouched"
    assert (setup.ROOT / "private/hirelens.sqlite3").read_bytes() == b"untouched"
    captured = capsys.readouterr()
    assert captured.out.count("Database password received.") == 1
    assert captured.out.count("Application password received.") == 1
    output = str(captured) + caplog.text
    assert all(item not in output for item in (URI, OWNER_PASSWORD, APP_PASSWORD, saved))


@pytest.mark.parametrize("failure", ["tls", "ping", "password", "role", "policy", "git", "toml"])
def test_fail_closed(local, mocked, monkeypatch, failure, capsys, caplog):
    if failure == "tls":
        mocked.connection.driver_connection.pgconn.ssl_in_use = False
    elif failure == "ping":
        mocked.scalar.return_value = 0
    elif failure == "password":
        getpass.getpass.side_effect = [URI, OWNER_PASSWORD, OWNER_PASSWORD]
    elif failure == "role":
        supabase.check_role.side_effect = RuntimeError(OWNER_PASSWORD)
    elif failure == "policy":
        supabase.verify_runtime.side_effect = RuntimeError(APP_PASSWORD)
    elif failure == "git":
        monkeypatch.setattr(setup.subprocess, "run", Mock(return_value=Mock(returncode=1)))
    else:
        local.write_text("broken = [")
    original = local.read_bytes()
    assert setup.main() == 1
    assert local.read_bytes() == original
    output = str(capsys.readouterr()) + caplog.text
    assert all(item not in output for item in (URI, OWNER_PASSWORD, APP_PASSWORD))
    if failure in {"tls", "ping", "password", "role"}:
        supabase.initialize.assert_not_called()


@pytest.mark.parametrize("fresh", [True, False])
def test_default_stop_and_existing_schema(local, mocked, monkeypatch, fresh):
    original = local.read_bytes()
    supabase.needs_schema.return_value = fresh
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert setup.main() == 0
    supabase.initialize.assert_not_called()
    assert supabase.verify_runtime.called == (not fresh)
    assert local.read_bytes() == original


def test_runtime_only(local, mocked, capsys):
    getpass.getpass.side_effect = [RUNTIME, APP_PASSWORD]
    assert setup.main() == 0
    assert getpass.getpass.call_args.kwargs["echo_char"] == "*"
    output = capsys.readouterr().out
    assert "Application password received." in output
    assert "Database password received." not in output
    assert APP_PASSWORD not in output
    supabase.initialize.assert_not_called()
    supabase.verify_runtime.assert_called_once()
    with pytest.raises(setup.SetupError):
        setup.save_runtime(setup.connection_url(URI, OWNER_PASSWORD))


@pytest.mark.skipif(not hasattr(getpass, "win_getpass"), reason="Windows console input")
def test_windows_masked_typing_backspace_and_paste(local, monkeypatch):
    # Simulate typed characters, a correction and the text delivered by terminal paste.
    console = Mock()
    console.getwch.side_effect = iter("xy\b" + APP_PASSWORD + "\r")
    monkeypatch.setattr(getpass, "msvcrt", console)
    monkeypatch.setattr(getpass, "sys", SimpleNamespace(stdin=setup.sys.stdin, __stdin__=setup.sys.stdin))
    assert setup.hidden("Prompt ") == "x" + APP_PASSWORD
    displayed = "".join(call.args[0] for call in console.putwch.call_args_list)
    assert displayed == "Prompt **\b \b" + "*" * len(APP_PASSWORD) + "\r\n"


@pytest.mark.parametrize("value", ["", "\x16"])
def test_failed_input_not_confirmed(local, mocked, capsys, value):
    getpass.getpass.side_effect = [URI, value]
    assert setup.main() == 1
    output = capsys.readouterr().out
    assert "password received" not in output
    if value:
        assert "right-click paste" in output
    socket.create_connection.assert_not_called()
    database.new_engine.assert_not_called()


def assert_private_failure(local, capsys, caplog, expected):
    original = local.read_bytes()
    assert setup.main() == 1
    assert local.read_bytes() == original
    captured = capsys.readouterr()
    assert expected in captured.out
    assert "No local connection saved" in captured.out
    output = captured.out + captured.err + caplog.text
    for private in (URI, OWNER_PASSWORD, APP_PASSWORD, "abcdefghijklmnopqrst", "pooler.supabase.com",
                    "offline1", "offline2", "offline3", "offline4", "private-marker", "%2525"):
        assert private not in output


def test_invalid_uri_before_password(local, mocked, capsys, caplog):
    getpass.getpass.side_effect = [URI.replace("[YOUR-PASSWORD]", OWNER_PASSWORD)]
    assert_private_failure(local, capsys, caplog, "Invalid Session pooler URI")
    getpass.getpass.assert_called_once()
    socket.create_connection.assert_not_called()
    database.new_engine.assert_not_called()


@pytest.mark.parametrize("problem, message", [
    ("password", "Password encoding"), ("ca", "trusted CA bundle"),
    ("sqlalchemy", "SQLAlchemy"), ("psycopg", "psycopg 3"),
])
def test_local_checks_before_network(local, mocked, monkeypatch, capsys, caplog, problem, message):
    if problem == "password":
        getpass.getpass.side_effect = [URI, APP_PASSWORD + "\n"]
    elif problem == "ca":
        (setup.ROOT / "private/supabase-ca.crt").write_text("private-marker")
    elif problem == "sqlalchemy":
        monkeypatch.setattr(sa, "__version__", "1.4")
    else:
        monkeypatch.setattr(setup.psycopg, "__version__", "2.9")
    assert_private_failure(local, capsys, caplog, message)
    socket.create_connection.assert_not_called()
    database.new_engine.assert_not_called()


@pytest.mark.parametrize("error, message", [
    (socket.gaierror, "DNS resolution"), (TimeoutError, "TCP connection"),
    (ConnectionRefusedError, "TCP connection"),
])
def test_network_failure(local, mocked, capsys, caplog, error, message):
    socket.create_connection.side_effect = error(URI + OWNER_PASSWORD)
    assert_private_failure(local, capsys, caplog, message)
    socket.create_connection.assert_called_once_with(("aws-0-test-region-1.pooler.supabase.com", 5432),
                                                      timeout=5)
    database.new_engine.assert_not_called()


@pytest.mark.parametrize("results, expected", [
    ([0], "SELECT 1 failed"), ([1, False], "Unexpected database or role"),
    ([1, True, False], "Migration login lacks CREATE"),
])
def test_session_checks_before_initialization(local, mocked, capsys, caplog, results, expected):
    mocked.scalar.side_effect = results
    assert_private_failure(local, capsys, caplog, expected)
    supabase.initialize.assert_not_called()
    assert getpass.getpass.call_count == 2


@pytest.mark.parametrize("cause, expected", [
    (ssl.SSLCertVerificationError("private-marker"), "TLS certificate"),
    (setup.psycopg.OperationalError("server certificate does not match private-marker"), "TLS certificate"),
    (setup.psycopg.OperationalError("password authentication failed " + URI), "project database password"),
    (setup.psycopg.OperationalError("Tenant or user not found " + URI), "project or login"),
    (setup.psycopg.errors.InvalidPassword(OWNER_PASSWORD + "?sslmode=verify-full"), "PostgreSQL authentication"),
    (setup.psycopg.errors.InsufficientPrivilege(APP_PASSWORD), "Migration permission"),
    (setup.psycopg.errors.UndefinedTable("private-marker"), "Schema objects"),
    (setup.psycopg.errors.TooManyConnections(URI), "Pooler unavailable"),
    (TypeError("unexpected keyword argument 'prepare_threshold' " + URI), "SQLAlchemy"),
    (RuntimeError("offline1 private-marker"), "PostgreSQL session"),
])
def test_wrapped_driver_error(local, mocked, capsys, caplog, cause, expected):
    engine = database.new_engine.return_value
    engine.begin.side_effect = sa.exc.OperationalError("private-marker", [APP_PASSWORD], cause)
    assert_private_failure(local, capsys, caplog, expected)
    engine.dispose.assert_called_once()
    supabase.initialize.assert_not_called()


def test_actual_dialect_hidden_password_and_tls(local, monkeypatch, capsys, caplog):
    # Exercise the installed SQLAlchemy dialect right up to the mocked psycopg boundary.
    monkeypatch.setattr(socket, "create_connection", MagicMock())
    monkeypatch.setattr(getpass, "getpass", Mock(side_effect=[RUNTIME, APP_PASSWORD]))
    connect = Mock(side_effect=setup.psycopg.OperationalError("password authentication failed " + APP_PASSWORD))
    monkeypatch.setattr(setup.psycopg, "connect", connect)
    assert_private_failure(local, capsys, caplog, "separate hirelens_app password")
    connect.assert_called_once()
    options = connect.call_args.kwargs
    assert options["password"] == APP_PASSWORD
    assert options["sslmode"] == "verify-full"
    assert options["sslrootcert"] == setup.certifi.where()
    assert options["prepare_threshold"] is None and options["connect_timeout"] == 10


@pytest.mark.parametrize("row, expected", [
    (None, "Missing restricted"), ((False, True, False, False, False), "LOGIN"),
    ((True, False, False, False, False), "CONNECT"), ((True, True, True, False, False), "RLS bypass"),
    ((True, True, False, True, False), "memberships"), ((True, True, False, False, True), "CREATE"),
])
def test_restricted_role_diagnostics(row, expected):
    db = MagicMock()
    db.execute.return_value.one_or_none.return_value = row
    with pytest.raises(setup.SetupError, match=expected):
        supabase.check_role(db)


@pytest.mark.parametrize("checks, expected", [
    ([True], "schema missing"), ([False, False], "sequence missing"),
    ([False, True, False], "schema and sequence"), ([False, True, True], "missing HireLens tables"),
])
def test_runtime_schema_diagnostics(checks, expected):
    db = MagicMock()
    db.execute.return_value.one_or_none.return_value = (True, True, False, False, False)
    db.scalar.side_effect = checks
    with pytest.raises(setup.SetupError, match=expected):
        supabase.verify_runtime(db)
