"""Offline security checks with fictional identity claims and no OAuth traffic."""
import time
from unittest.mock import Mock

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from services import access, batch_processor, llm_service as llm
from ui import exports, workspace


@pytest.fixture
def operator():
    # Use real authorization and replace only the Streamlit inputs.
    return False


@pytest.fixture
def config(monkeypatch):
    settings = {
        "auth": {"server_metadata_url": access.GOOGLE_METADATA, "client_id": "fictional",
                 "client_secret": "example", "cookie_secret": "x" * 48,
                 "redirect_uri": "http://localhost:8501/oauth2callback"},
        "HR_EMAILS": "HR@example.invalid, second@example.invalid",
    }
    monkeypatch.setattr(access, "secret", settings.get)
    monkeypatch.setattr(st, "user", {})
    st.session_state.clear()
    yield settings
    st.session_state.clear()


@pytest.fixture
def hr(config):
    st.user.update(is_logged_in=True, sub="subject-1", email="hr@example.invalid",
                   email_verified=True, iss="https://accounts.google.com", exp=time.time() + 300)
    st.session_state["_owner"] = "subject-1"
    return config


def app():
    page = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not page.exception
    return page


def button(page, label):
    return next(b for b in page.button if b.label == label)


@pytest.mark.parametrize("change", [
    {"is_logged_in": False}, {"email_verified": False}, {"email_verified": "true"},
    {"email": "other@example.invalid"}, {"email": "hr@example.invalid.evil"},
    {"iss": "https://example.invalid"}, {"sub": ""}, {"exp": 0}, {"exp": None},
])
def test_fail_closed(hr, change):
    st.user.update(change)
    with pytest.raises(access.AccessDenied):
        access.require_hr()


def test_empty_allowlist_and_changed_owner(hr):
    access.require_hr()
    hr["HR_EMAILS"] = ""
    assert access.identity() is None
    hr["HR_EMAILS"] = "hr@example.invalid"
    st.user["sub"] = "subject-2"
    with pytest.raises(access.AccessDenied):
        access.require_hr()


def test_login_screen_and_guest(config, monkeypatch):
    config.clear()
    blocked = Mock(side_effect=AssertionError("Guest request"))
    monkeypatch.setattr(llm, "groq_client", blocked)
    monkeypatch.setattr(llm, "get_client", blocked)
    page = app()
    assert button(page, "Sign in with Google").disabled
    assert not any(b.label == "Explore Demo" for b in page.button)
    page.session_state["_guest"] = True
    page.run()
    assert "batch" not in page.session_state and not page.file_uploader
    blocked.assert_not_called()


def test_login_delegates_to_streamlit(config, monkeypatch):
    login = Mock()
    monkeypatch.setattr(st, "login", login)
    page = app()
    button(page, "Sign in with Google").click().run()
    login.assert_called_once_with()
    assert "batch" not in page.session_state


def test_unapproved_user_cannot_enter_live(hr):
    st.user["email"] = "visitor@example.invalid"
    page = app()
    assert page.warning and "batch" not in page.session_state
    page.session_state["_guest"] = True
    page.session_state["live"] = True
    page.run()
    assert "batch" not in page.session_state and not page.file_uploader


def test_hr_clear_logout_and_quota(hr, monkeypatch):
    page = app()
    page.button(key="nav_Settings").click().run()
    page.button(key="nav_NewAnalysis").click().run()
    assert len(page.file_uploader) == 2
    page.session_state["_usage"] = {"analyses": 3, "requests": []}
    page.session_state["originals"] = [("a.pdf", b"sample", "example")]
    page.button(key="nav_Settings").click().run()
    next(c for c in page.checkbox if c.label == "Confirm clearing this workspace").check().run()
    button(page, "Clear session data").click().run()
    assert not page.session_state["originals"]
    assert page.session_state["_usage"]["analyses"] == 3
    logout = Mock(side_effect=st.user.clear)
    monkeypatch.setattr(st, "logout", logout)
    page.button(key="logout").click().run()
    logout.assert_called_once()
    for key in ("batch", "originals", "parsed_text", "_usage", "_owner"):
        assert key not in page.session_state
    assert not page.exception


def test_revocation_clears_workspace(hr):
    page = app()
    page.session_state["shortlist"] = {0}
    hr["HR_EMAILS"] = ""
    page.run()
    assert page.warning and "shortlist" not in page.session_state
    assert "originals" not in page.session_state


def test_direct_operations_denied(config, monkeypatch):
    st.session_state.update(live=True, _owner="forged")
    blocked = Mock(side_effect=AssertionError("Private data escaped"))
    monkeypatch.setattr(exports, "_browser_file", blocked)
    for operation in (
        lambda: workspace.screen([]), lambda: workspace.evaluate({}, description="job"),
        lambda: workspace.retry_failed(None), lambda: batch_processor.process_resumes(None, []),
        lambda: batch_processor.save_batch({}), llm.groq_client, llm.get_client,
        lambda: llm.check_connection("groq"), lambda: llm.generate_response("a", "b"),
        lambda: exports.download("report", "private", "a.json", "application/json"),
        lambda: exports.private_file("preview", b"pdf", "a.pdf", "application/pdf", preview=True),
    ):
        with pytest.raises(access.AccessDenied):
            operation()
    blocked.assert_not_called()


def test_private_files_never_use_shared_media(hr, monkeypatch):
    st.session_state.live = True
    render = Mock()
    monkeypatch.setattr(exports, "_browser_file", render)
    monkeypatch.setattr(st, "download_button", Mock(side_effect=AssertionError("shared URL")))
    exports.download("report", "example", "a.json", "application/json")
    assert render.call_args.kwargs["data"]["content"] == "ZXhhbXBsZQ=="
    hr["HR_EMAILS"] = ""
    with pytest.raises(access.AccessDenied):
        exports.download("report", "example", "a.json", "application/json")
    render.assert_called_once()


def test_upload_and_jd_limits(hr, monkeypatch):
    hr.update(MAX_BATCH_FILES=1, MAX_FILE_MB=1, MAX_JD_CHARS=5)
    blocked = Mock(side_effect=AssertionError("Unexpected parsing"))
    monkeypatch.setattr(workspace, "parse_job_description", blocked)
    with pytest.raises(access.LimitReached):
        workspace.screen([("a.pdf", b""), ("b.pdf", b"")])
    with pytest.raises(access.LimitReached):
        workspace.screen([("a.pdf", bytes(1048577))])
    with pytest.raises(access.LimitReached):
        workspace.evaluate({}, description="long job")
    assert "_usage" not in st.session_state
    blocked.assert_not_called()


def test_rate_window_includes_connection_checks(hr, monkeypatch):
    hr["REQUESTS_PER_MINUTE"] = 1
    client = Mock()
    monkeypatch.setattr(llm, "get_client", lambda: client)
    llm.check_connection("gemini")
    with pytest.raises(llm.ProviderError, match="Request limit"):
        llm.generate_response("a", "b")
    client.models.generate_content.assert_not_called()
    st.session_state["_usage"]["requests"][0] -= 61
    llm.check_connection("gemini")
    assert client.models.get.call_count == 2


def test_failed_attempt_counts(hr, monkeypatch):
    hr["ANALYSES_PER_SESSION"] = 1
    parse = Mock(side_effect=llm.ProviderError("Unavailable"))
    monkeypatch.setattr(workspace, "parse_job_description", parse)
    with pytest.raises(llm.ProviderError):
        workspace.evaluate({}, description="job")
    with pytest.raises(access.LimitReached):
        workspace.evaluate({}, description="job")
    parse.assert_called_once()


def test_cloud_settings_override_dotenv(config, monkeypatch):
    access.ENV_FILE.write_text("MAX_BATCH_FILES=4\nGROQ_MODEL=local\n")
    monkeypatch.delenv("MAX_BATCH_FILES", raising=False)
    assert access.limit("MAX_BATCH_FILES") == 4
    assert llm.model_name("groq") == "local"
    config.update(MAX_BATCH_FILES=2, GROQ_MODEL="cloud")
    assert access.limit("MAX_BATCH_FILES") == 2
    assert llm.model_name("groq") == "cloud"


def test_cli_disabled_in_web_runtime(config, monkeypatch):
    monkeypatch.setattr(st.runtime, "exists", lambda: True)
    with pytest.raises(access.AccessDenied):
        access.run_cli(lambda: None)


def test_google_configuration_rejects_nonlocal_http(config):
    config["auth"]["redirect_uri"] = "http://example.invalid/oauth2callback"
    assert not access.google_ready()


def test_cached_client_still_checks_authorization(hr, monkeypatch):
    factory = Mock()
    monkeypatch.setattr(llm.genai, "Client", factory)
    assert llm.get_client() is factory.return_value
    st.user.clear()
    with pytest.raises(access.AccessDenied):
        llm.get_client()
    factory.assert_called_once()


@pytest.mark.parametrize("text", ["\ufeff=1", "  \u200b+1", "＠name", "＝1", "\tvalue", "\rvalue"])
def test_csv_hidden_prefixes(text):
    assert exports.cell(text) == "'" + text


def test_disabled_download_omits_bytes(hr, monkeypatch):
    component = Mock()
    monkeypatch.setattr(exports, "_browser_file", component)
    exports.private_file("report", "private", "report.json", "application/json", disabled=True)
    assert component.call_args.kwargs["data"]["content"] == ""


def test_untrusted_filenames(hr):
    docs = workspace.screen([("../folder/cv\u202e.pdf", b"invalid")])
    name, _, record = next(iter(docs.values()))
    assert name == record["file"] == "cv_.pdf"
