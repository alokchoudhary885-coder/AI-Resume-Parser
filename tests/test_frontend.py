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
    monkeypatch.setattr(llm_service, "groq_client", client)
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


def button(app, label):
    return next(b for b in app.button if b.label == label)


def visible(app):
    return [b.key for b in app.button if b.key and b.key.startswith("view_")]


def test_live_search_and_combined_filters(app):
    app.button(key="nav_Candidates").click().run()
    app.text_input(key="search").set_value("dJanGO").run()
    assert visible(app) == ["view_1"]  # Skill outside the job requirements.
    app.button(key="view_1").click().run()
    button(app, "Back to candidates").click().run()
    assert visible(app) == ["view_1"]
    app.text_input(key="search").set_value("b.tech").run()
    assert visible(app) == ["view_1", "view_4"]
    app.selectbox(key="years").select("Experienced")
    app.multiselect(key="skills_filter").select("Python")
    app.multiselect(key="education_filter").select("B.Tech")
    app.slider(key="experience_range").set_value((2.0, 4.0)).run()
    assert visible(app) == ["view_4"]
    app.slider(key="coverage_range").set_value((0, 1)).run()
    assert not visible(app)
    button(app, "Reset filters").click().run()
    assert len(visible(app)) == 4
    app.button(key="save_0").click().run()
    app.selectbox(key="shortlist_filter").select("Shortlisted").run()
    assert visible(app) == ["view_0"]
    app.selectbox(key="shortlist_filter").select("Not shortlisted").run()
    assert "view_0" not in visible(app)


def test_manual_sort_and_ratings(app):
    app.button(key="nav_Candidates").click().run()
    rows = app.session_state["batch"]["batch_results"]
    for label, key in [("Coverage", lambda r: r["score"]),
                       ("Experience", lambda r: r["candidate_details"]["experience"]),
                       ("Name", lambda r: r["candidate_details"]["name"])]:
        for option in app.selectbox(key="sort").options:
            if option.startswith(label):
                app.selectbox(key="sort").select(option).run()
                expected = sorted(range(5), key=lambda i: key(rows[i]), reverse=option.endswith("\u2193"))
                assert visible(app) == [f"view_{i}" for i in expected[:4]]
    app.selectbox(key="rating_filter").select(rows[0]["rating"]).run()
    assert all(rows[int(k[-1])]["rating"] == rows[0]["rating"] for k in visible(app))
    assert not app.session_state["shortlist"]


def test_exports_and_session_isolation(app):
    labels = [d.label for d in app.get("download_button")]
    assert {"Complete results JSON", "Download CSV", "Skipped files report"} <= set(labels)
    app.button(key="save_0").click().run()
    app.button(key="nav_Shortlisted").click().run()
    assert app.button(key="nav_Shortlisted").label.endswith("(1)")
    assert "Download shortlisted CSV" in [d.label for d in app.get("download_button")]
    other = AppTest.from_file("../app.py", default_timeout=25).run()
    assert not other.session_state["shortlist"]
    assert app.session_state["originals"] is not other.session_state["originals"]
    app.button(key="nav_Settings").click().run()
    assert not any(b.key == "switch_mode" for b in app.button)
    assert app.session_state["shortlist"] == {0}


def test_live_edit_and_explicit_reanalysis(app, monkeypatch):
    docs, responses = workspace.demo_documents()
    job = Mock(return_value=workspace.sample_job())
    parse = Mock(side_effect=lambda text: workspace.Resume.model_validate_json(responses[text]))
    real_match = workspace.match_job_resume
    monkeypatch.setattr(workspace, "parse_job_description", job)
    monkeypatch.setattr(workspace, "parse_resume", parse)
    monkeypatch.setattr(workspace, "match_job_resume",
                        lambda j, r: real_match(j, r, generate=workspace.mock_matching))
    app.button(key="nav_Settings").click().run()
    app.button(key="switch_mode").click().run()
    app.text_area(key="jd").set_value("Original job")
    app.file_uploader(key="uploads").set_value([("example.pdf", docs["upload-1.pdf"][1], "application/pdf")])
    app.checkbox[0].check().run()
    button(app, "Analyze Resumes").click().run()
    assert app.session_state["batch"]["batch_summary"]["processed"] == 1
    button(app, "View Job Description").click().run()
    assert "Original job" in [t.value for t in app.text]
    button(app, "Edit Job Description").click().run()
    app.text_area(key="jd").set_value("Edited job").run()
    assert button(app, "Reanalyze Resumes").disabled
    app.button(key="nav_Dashboard").click().run()
    assert app.warning and not app.get("download_button") and not visible(app)
    assert job.call_count == parse.call_count == 1
    button(app, "Review edits").click().run()
    for box in app.checkbox:
        box.check()
    app.run()
    button(app, "Reanalyze Resumes").click().run()
    assert job.call_count == 2 and app.session_state["analyzed_text"] == "Edited job"
    assert app.session_state["batch"]["batch_summary"]["processed"] == 1
    button(app, "View Job Description").click().run()
    button(app, "Edit Job Description").click().run()
    app.text_area(key="jd").set_value("Discard this").run()
    button(app, "Discard edits").click().run()
    assert app.text_area(key="jd").value == "Edited job"
    assert job.call_count == 2


def test_contacts_and_missing_actions(app, monkeypatch):
    import streamlit as st
    preview = Mock(wraps=st.pdf)
    monkeypatch.setattr(st, "pdf", preview)
    from ui.candidates import contact_links
    assert contact_links({"phone": "+1 (202) 555-0111", "email": "a+b@example.invalid"}) == (
        "tel:+12025550111", "mailto:a%2Bb@example.invalid")
    assert contact_links({"phone": "abc", "email": "bad\nmail"}) == (None, None)
    person = app.session_state["batch"]["batch_results"][0]["candidate_details"]
    person.update(phone=None, email=None)
    app.button(key="view_0").click().run()
    assert button(app, "Call").disabled and button(app, "Email").disabled
    app.checkbox[0].check().run()
    preview.assert_called_once_with(app.session_state["originals"][0][1], alt="Original resume")
    assert not app.warning


def test_docx_profile_and_download(app):
    from ui.candidates import download_name
    app.button(key="view_1").click().run()
    filename, data, text = app.session_state["originals"][1]
    assert filename.endswith(".docx") and data.startswith(b"PK")
    assert text in [item.value for item in app.text]
    assert "Original resume" in [b.label for b in app.get("download_button")]
    assert download_name("../nested/unsafe\u202ename.docx") == "_nested_unsafe_name.docx"


def test_dashboard_retry_click(app, monkeypatch):
    docs, responses = workspace.demo_documents()
    first = {"upload-1.pdf": docs["upload-1.pdf"]}
    monkeypatch.setattr(workspace, "parse_job_description", lambda _: workspace.sample_job())
    parse = Mock(side_effect=[ValueError(), workspace.Resume.model_validate_json(responses[first["upload-1.pdf"][2]])])
    monkeypatch.setattr(workspace, "parse_resume", parse)
    real_match = workspace.match_job_resume
    monkeypatch.setattr(workspace, "match_job_resume",
                        lambda j, r: real_match(j, r, generate=workspace.mock_matching))
    result = workspace.evaluate(first, description="Example")
    for key, value in result.items():
        app.session_state[key] = value
    app.session_state["live"] = True
    app.run()
    button(app, "Retry Failed Files").click().run()
    assert app.session_state["batch"]["batch_summary"]["failed"] == 0
    assert "Python" in app.session_state["terms"][0]["skills"]
    assert visible(app) == ["view_0"]
    assert parse.call_count == 2


def test_csv_and_search_metadata():
    import csv
    from io import StringIO
    from ui.exports import csv_report

    docs, responses = workspace.demo_documents()
    data = workspace.evaluate(docs, responses=responses)
    rows = data["batch"]["batch_results"]
    rows[0]["candidate_details"]["name"] = " =danger(), test"
    exported = list(csv.reader(StringIO(csv_report(rows).decode("utf-8-sig"))))
    assert len(exported) == 6 and exported[1][0] == "' =danger(), test"
    assert rows[0]["candidate_details"]["name"].startswith(" =")
    assert set(rows[0]) == {"candidate_details", "score", "rating", "matched", "missing"}
    resume = workspace.Resume(education=[{"specialization": "Robotics"}],
                              experiences=[{"skills_used": ["C++"]}],
                              projects=[{"technologies_used": ["Rust"]}])
    assert workspace.review_fields(resume) == {"education": ["Robotics"], "skills": ["C++", "Rust"]}
