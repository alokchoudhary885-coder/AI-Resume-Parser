"""Mocked Supabase setup. Never connect to a provider or read real settings."""
import getpass
from unittest.mock import MagicMock, Mock
import warnings

import pytest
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
    monkeypatch.setattr(database, "new_engine", Mock(side_effect=AssertionError))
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
    assert [call.kwargs["echo_char"] for call in getpass.getpass.call_args_list] == ["*", None, None]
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
    output = str(capsys.readouterr()) + caplog.text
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


def test_runtime_only(local, mocked):
    getpass.getpass.side_effect = [RUNTIME, APP_PASSWORD]
    assert setup.main() == 0
    supabase.initialize.assert_not_called()
    supabase.verify_runtime.assert_called_once()
    with pytest.raises(setup.SetupError):
        setup.save_runtime(setup.connection_url(URI, OWNER_PASSWORD))
