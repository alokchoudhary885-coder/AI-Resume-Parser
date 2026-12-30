"""Fictional users and a temporary SQLite file for every test."""
import time
from unittest.mock import Mock

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from services import access, jobs
from ui import workspace


@pytest.fixture
def operator():
    return False


@pytest.fixture
def login(monkeypatch):
    settings = {"HR_EMAILS": "first@example.invalid,second@example.invalid"}
    monkeypatch.setattr(access, "google_ready", lambda: True)
    monkeypatch.setattr(access, "secret", settings.get)

    def sign_in(subject):
        monkeypatch.setattr(st, "user", dict(is_logged_in=True, sub=subject,
                            email=f"{subject}@example.invalid", email_verified=True,
                            iss="https://accounts.google.com", exp=time.time() + 3600))
        st.session_state.clear()
        st.session_state["_owner"] = subject

    sign_in("first")
    return sign_in


def test_all_operations_scoped_to_verified_subject(login):
    job_id = jobs.create("Private", "First job")
    login("second")
    assert not jobs.list_jobs()
    for attempt in (lambda: jobs.load(job_id),
                    lambda: jobs.edit(job_id, 1, "X", "changed", confirm=True),
                    lambda: jobs.save_shortlist(job_id, 1, {0}),
                    lambda: jobs.delete(job_id, 1, confirm=True)):
        with pytest.raises(jobs.JobError):
            attempt()
    result = workspace.evaluate({}, responses={})
    with pytest.raises(jobs.JobError):
        jobs.save_analysis(result, ("gemini", "offline"), job_id, 1, confirm=True)
    st.user["email_verified"] = False
    with pytest.raises(access.AccessDenied):
        jobs.list_jobs()
    login("first")
    assert jobs.load(job_id)["description"] == "First job"
    with pytest.raises(jobs.JobError):
        jobs.delete(job_id, 1)
    jobs.edit(job_id, 1, "Renamed", "First job")
    with pytest.raises(jobs.JobError):
        jobs.delete(job_id, 1, confirm=True)


def test_storage_and_confirmation(login):
    for title, text in [(" ", "description"), ("title", "")]:
        with pytest.raises(jobs.JobError):
            jobs.create(title, text)
    docs, responses = workspace.demo_documents()
    analysis = workspace.evaluate(docs, responses=responses)
    source = ("groq", "offline")
    job_id, version = jobs.save_analysis(analysis, source)
    version = jobs.save_shortlist(job_id, version, {1, 3})
    other = jobs.create("Other", "New description")
    assert "batch" not in jobs.load(other)
    with pytest.raises(jobs.JobError):
        jobs.edit(job_id, version, "Role", "Updated")
    with pytest.raises(jobs.JobError):
        jobs.save_analysis(analysis, source, job_id, version)
    jobs.edit(job_id, version, "Renamed", analysis["analyzed_text"])
    saved = jobs.load(job_id)
    assert saved["shortlist"] == {1, 3}
    assert saved["batch"] == analysis["batch"]
    assert saved["terms"] == analysis["terms"]
    assert saved["job"] == analysis["job"]
    assert saved["analysis_source"] == source
    assert "originals" not in saved and not saved["parsed_text"] and not saved["analyzed_docs"]
    raw = jobs.DATABASE.read_bytes()
    for _, data, text in analysis["originals"]:
        assert data not in raw and text.encode() not in raw
    jobs.edit(job_id, saved["job_version"], "Role", "Updated", confirm=True)
    assert "batch" not in jobs.load(job_id)
    assert all(row["candidates"] == row["shortlisted"] == 0 for row in jobs.list_jobs())


def app():
    page = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not page.exception
    return page


def click(page, label):
    next(b for b in page.button if b.label == label).click().run()
    assert not page.exception


def test_saved_job_workflow(login, monkeypatch):
    docs, responses = workspace.demo_documents()
    monkeypatch.setattr(workspace, "parse_job_description", lambda _: workspace.sample_job())
    monkeypatch.setattr(workspace, "parse_resume",
                        lambda text: workspace.Resume.model_validate_json(responses[text]))
    match = workspace.match_job_resume
    monkeypatch.setattr(workspace, "match_job_resume",
                        lambda j, r, **kwargs: match(j, r, generate=workspace.mock_matching))
    page = app()
    click(page, "Manage Jobs")
    page.text_input(key="new_title").set_value("First role")
    page.text_area(key="new_description").set_value("Fictional job")
    click(page, "Save job")
    assert page.session_state["live"] and page.text_area(key="jd").value == "Fictional job"
    page.file_uploader(key="uploads").set_value([("example.pdf", docs["upload-1.pdf"][1], "application/pdf")])
    page.checkbox(key="consent_gemini").check().run()
    click(page, "Analyze Resumes")
    page.button(key="save_0").click().run()
    first = jobs.list_jobs()[0]
    assert first["shortlisted"] == first["candidates"] == 1
    second = jobs.create("Another role", "Other requirements")
    click(page, "Manage Jobs")
    page.button(key=f"open_{second}").click().run()
    assert page.session_state["description"] == "Other requirements"
    assert not page.session_state["shortlist"] and not page.session_state["originals"]
    assert not page.session_state["batch"]["batch_results"]
    monkeypatch.setattr(st, "logout", Mock(side_effect=st.user.clear))
    click(page, "Log out")
    assert "job_id" not in page.session_state
    assert "Explore Demo" not in [b.label for b in page.button]
    assert "Manage Jobs" not in [b.label for b in page.button]
    assert "batch" not in page.session_state
    login("first")
    page = app()
    click(page, "Manage Jobs")
    click(page, "View results")
    assert page.session_state["shortlist"] == {0}
    assert not page.session_state["originals"]
    page.button(key="view_0").click().run()
    assert not page.exception
    assert not any(c.label == "View original PDF" for c in page.checkbox)
    click(page, "Manage Jobs")
    key = f'{first["id"]}_{first["version"]}'
    page.text_area(key=f"body_{key}").set_value("Changed requirements").run()
    assert page.button(key=f"edit_{key}").disabled
    page.checkbox(key=f"reset_{key}").check().run()
    page.button(key=f"edit_{key}").click().run()
    assert "batch" not in jobs.load(first["id"])
    assert not page.session_state["shortlist"]
    key = f"{second}_1"
    assert page.button(key=f"delete_{key}").disabled
    page.checkbox(key=f"remove_{key}").check().run()
    page.button(key=f"delete_{key}").click().run()
    assert not page.exception and len(jobs.list_jobs()) == 1


def test_stale_tab_cannot_replace_newer_shortlist(login):
    docs, responses = workspace.demo_documents()
    result = workspace.evaluate(docs, responses=responses)
    job_id, version = jobs.save_analysis(result, ("gemini", "offline"))
    page = app()
    click(page, "Manage Jobs")
    click(page, "View results")
    jobs.save_shortlist(job_id, version, {2})
    page.button(key="save_0").click().run()
    assert not page.exception and page.warning
    assert not page.session_state["shortlist"]
    assert jobs.load(job_id)["shortlist"] == {2}
    click(page, "Return to saved jobs")
    click(page, "View results")
    assert page.session_state["shortlist"] == {2}
    page.button(key="save_2").click().run()
    assert not jobs.load(job_id)["shortlist"]


def test_dashboard_scores_are_owner_scoped(login):
    import json
    documents, responses = workspace.demo_documents()
    results = workspace.evaluate(documents, responses=responses)
    jobs.save_analysis(results, ("groq", "offline"), None, None, confirm=False)
    jobs.create("Unfilled", "Role with no uploads")
    empty, saved = jobs.list_jobs(with_scores=True)
    assert json.loads(empty["scores"]) == []
    assert len(json.loads(saved["scores"])) == saved["candidates"] == 5
    assert "scores" not in jobs.list_jobs()[0].keys()
    login("second")
    assert not jobs.list_jobs(with_scores=True)


def test_dashboard_graphs():
    from ui.insights import distribution, pipeline
    assert "Awaiting upload" in pipeline([])
    assert "No results" in pipeline([dict(analyzed=1, candidates=0, shortlisted=0)])
    markup = distribution([0, 19.9, 20, 40, 60, 80, 100])
    assert markup.count("<b>2</b><i") == 2
    assert "Excellent<b>1</b>" in markup
    assert "Very Bad<b>3</b>" in markup
