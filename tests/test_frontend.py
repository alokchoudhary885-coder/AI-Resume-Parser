"""Streamlit interactions and upload isolation, always offline."""

from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from services import llm_service
from ui import workspace


@pytest.fixture
def app(monkeypatch):
    client = Mock(side_effect=AssertionError("No network in frontend tests"))
    monkeypatch.setattr(llm_service, "get_client", client)
    page = AppTest.from_file("../app.py", default_timeout=25).run()
    assert not page.exception
    yield page
    assert not page.exception
    client.assert_not_called()


def test_dashboard_and_analytics(app):
    assert app.session_state["batch"]["batch_summary"]["processed"] == 5
    app.button(key="nav_Analytics").click().run()
    assert len(app.get("plotly_chart")) == 6
    app.button(key="theme").click().run()
    assert app.session_state["light"]


def test_profile_and_shortlist(app):
    app.button(key="view_0").click().run()
    assert app.session_state["profile"] == 0
    assert len(app.get("download_button")) == 2
    app.button(key="save_0").click().run()
    app.button(key="nav_Shortlisted").click().run()
    assert app.session_state["shortlist"] == {0}
    app.button(key="save_0").click().run()
    assert not app.session_state["shortlist"]


def test_filters_and_pagination(app):
    app.button(key="nav_Candidates").click().run()
    next(b for b in app.button if b.label == "Next").click().run()
    assert app.button(key="view_4")
    app.text_input(key="search").set_value("Blair").run()
    assert app.button(key="view_1")
    app.selectbox(key="years").select("Fresher").run()
    assert app.info
    next(b for b in app.button if b.label == "Reset filters").click().run()
    assert app.button(key="view_0")


def test_analysis_and_mode_isolation(app):
    app.button(key="nav_NewAnalysis").click().run()
    next(b for b in app.button if b.label == "Analyze Resumes").click().run()
    assert app.session_state["page"] == "Dashboard"
    app.button(key="nav_Settings").click().run()
    app.button(key="switch_mode").click().run()
    assert app.session_state["live"]
    assert not app.session_state["batch"]["batch_results"]
    assert not app.session_state["originals"]
    assert next(b for b in app.button if b.label == "Analyze Resumes").disabled


def test_screen_same_names_and_invalid():
    docs, responses = workspace.demo_documents()
    pdf = docs["upload-1.pdf"][1]
    other = docs["upload-3.pdf"][1]
    files = workspace.screen([("../same.pdf", pdf), ("same.pdf", other), ("copy.pdf", pdf),
                              ("empty.docx", b"")])
    data = workspace.evaluate(files, responses=responses)
    summary = data["batch"]["batch_summary"]
    assert summary["duplicates"] == summary["invalid"] == 1
    assert [item[1] for item in data["originals"]] == [pdf, other]
    assert [item[0] for item in data["originals"]] == ["same.pdf", "same.pdf"]


def test_clear_session(app):
    app.button(key="nav_Settings").click().run()
    app.checkbox[0].check().run()
    next(b for b in app.button if b.label == "Clear session data").click().run()
    assert app.session_state["batch"]["batch_summary"]["total_files"] == 0
    assert not app.session_state["originals"]


def test_live_adapter_only_sends_valid_unique_documents(monkeypatch):
    docs, responses = workspace.demo_documents()
    parse_job = Mock(return_value=workspace.sample_job())
    parse = Mock(side_effect=lambda text: workspace.Resume.model_validate_json(responses[text]))
    real_match = workspace.match_job_resume
    match = Mock(side_effect=lambda j, r: real_match(j, r, generate=workspace.mock_matching))
    monkeypatch.setattr(workspace, "parse_job_description", parse_job)
    monkeypatch.setattr(workspace, "parse_resume", parse)
    monkeypatch.setattr(workspace, "match_job_resume", match)
    progress = Mock()
    results = workspace.evaluate(docs, description="Example job", progress=progress)
    parse_job.assert_called_once_with("Example job")
    assert parse.call_count == match.call_count == 5
    assert results["batch"]["batch_summary"]["processed"] == 5
    assert progress.call_args_list[2].args == (1, "Calculating coverage")


def test_provider_selection_and_consent(app, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "offline")
    app.button(key="nav_Settings").click().run()
    app.selectbox(key="provider_picker").select("groq").run()
    app.button(key="switch_mode").click().run()
    assert "Groq" in app.checkbox[0].label
    app.checkbox[0].check().run()
    app.button(key="nav_Settings").click().run()
    app.selectbox(key="provider_picker").select("gemini").run()
    app.button(key="nav_NewAnalysis").click().run()
    assert "Google Gemini" in app.checkbox[0].label
    assert not app.checkbox[0].value


def test_retry_keeps_success_and_reuses_parsed_resume(monkeypatch):
    from types import SimpleNamespace
    docs, responses = workspace.demo_documents()
    job = Mock(return_value=workspace.sample_job())
    parse = Mock(side_effect=lambda text: workspace.Resume.model_validate_json(responses[text]))
    real_match = workspace.match_job_resume
    attempts = []

    def match(j, r):
        attempts.append(r)
        if len(attempts) == 2:
            raise llm_service.ProviderError("Temporary failure")
        return real_match(j, r, generate=workspace.mock_matching)

    monkeypatch.setattr(workspace, "parse_job_description", job)
    monkeypatch.setattr(workspace, "parse_resume", parse)
    monkeypatch.setattr(workspace, "match_job_resume", match)
    state = SimpleNamespace(**workspace.evaluate(docs, description="Example"), revision=0)
    assert state.batch["batch_summary"]["failed"] == 1
    state.shortlist.add(0)
    original = state.originals[0]
    workspace.retry_failed(state)
    assert state.originals[0] == original and state.shortlist == {0}
    assert state.pending is None and state.batch["batch_summary"]["processed"] == 5
    assert attempts[-1] is attempts[1] and len(attempts) == 6
    assert job.call_count == 1 and parse.call_count == 5
