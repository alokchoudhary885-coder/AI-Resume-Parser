"""Streamlit interactions and upload isolation, always offline."""

from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from services import llm_service
from ui import workspace


@pytest.fixture
def empty_app(monkeypatch):
    client = Mock(side_effect=AssertionError("No network in frontend tests"))
    monkeypatch.setattr(llm_service, "get_client", client)
    monkeypatch.setattr(llm_service, "groq_client", client)
    page = AppTest.from_file("../app.py", default_timeout=25).run()
    assert not page.exception
    yield page
    assert not page.exception
    client.assert_not_called()


@pytest.fixture
def app(empty_app, monkeypatch):
    from ui import exports
    docs, responses = workspace.demo_documents()
    for key, value in workspace.evaluate(docs, responses=responses).items():
        empty_app.session_state[key] = value
    monkeypatch.setattr(exports, "private_file", Mock(wraps=exports.private_file))
    return empty_app.run()


def downloads():
    from ui import exports
    return [call.args[0] for call in exports.private_file.call_args_list]


def test_dashboard_and_analytics(app):
    assert app.session_state["batch"]["batch_summary"]["processed"] == 5
    app.button(key="nav_Analytics").click().run()
    assert len(app.get("plotly_chart")) == 6
    app.button(key="theme").click().run()
    assert app.session_state["light"]


def test_profile_and_shortlist(app):
    app.button(key="view_0").click().run()
    assert app.session_state["profile"] == 0
    assert "Candidate JSON" in downloads() and "Original resume" in downloads()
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


def test_real_workspace_starts_empty(empty_app):
    app = empty_app
    assert button(app, "Create a job")
    assert "sample" not in app.session_state
    app.button(key="nav_NewAnalysis").click().run()
    assert not any(b.label in ("Load example", "Switch to demo") for b in app.button)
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
    next(c for c in app.checkbox if c.label == "Confirm clearing this workspace").check().run()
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


def test_provider_selection_and_consent(empty_app, monkeypatch):
    app = empty_app
    monkeypatch.setenv("GROQ_API_KEY", "offline")
    app.button(key="nav_Settings").click().run()
    app.selectbox(key="provider_picker").select("groq").run()
    app.button(key="nav_NewAnalysis").click().run()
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
    labels = downloads()
    assert {"Complete results JSON", "Download CSV", "Skipped files report"} <= set(labels)
    app.button(key="save_0").click().run()
    app.button(key="nav_Shortlisted").click().run()
    assert app.button(key="nav_Shortlisted").label.endswith("(1)")
    assert "Download shortlisted CSV" in downloads()
    other = AppTest.from_file("../app.py", default_timeout=25).run()
    assert not other.session_state["shortlist"]
    assert app.session_state["originals"] is not other.session_state["originals"]
    app.button(key="nav_Settings").click().run()
    assert not any(b.key == "switch_mode" for b in app.button)
    assert app.session_state["shortlist"] == {0}


def test_live_edit_and_explicit_reanalysis(empty_app, monkeypatch):
    app = empty_app
    docs, responses = workspace.demo_documents()
    job = Mock(return_value=workspace.sample_job())
    parse = Mock(side_effect=lambda text: workspace.Resume.model_validate_json(responses[text]))
    real_match = workspace.match_job_resume
    monkeypatch.setattr(workspace, "parse_job_description", job)
    monkeypatch.setattr(workspace, "parse_resume", parse)
    monkeypatch.setattr(workspace, "match_job_resume",
                        lambda j, r: real_match(j, r, generate=workspace.mock_matching))
    app.button(key="nav_Settings").click().run()
    app.button(key="nav_NewAnalysis").click().run()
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
    assert parse.call_count == 1  # A job edit requires fresh matching only.
    assert app.session_state["batch"]["batch_summary"]["processed"] == 1
    button(app, "View Job Description").click().run()
    button(app, "Edit Job Description").click().run()
    app.text_area(key="jd").set_value("Discard this").run()
    button(app, "Discard edits").click().run()
    assert app.text_area(key="jd").value == "Edited job"
    assert job.call_count == 2


def test_contacts_and_missing_actions(app, monkeypatch):
    import streamlit as st
    from ui import exports
    from ui.candidates import contact_links
    assert contact_links({"phone": "+1 (202) 555-0111", "email": "a+b@example.invalid"}) == (
        "tel:+12025550111", "mailto:a%2Bb@example.invalid")
    assert contact_links({"phone": "abc", "email": "bad\nmail"}) == (None, None)
    person = app.session_state["batch"]["batch_results"][0]["candidate_details"]
    person.update(phone=None, email=None)
    app.button(key="view_0").click().run()
    assert button(app, "Call").disabled and button(app, "Email").disabled
    app.checkbox[0].check().run()
    assert "Preview PDF" in downloads()
    assert exports.private_file.call_args.kwargs["preview"]
    assert not app.warning


def test_docx_profile_and_download(app):
    from ui.candidates import download_name
    app.button(key="view_1").click().run()
    filename, data, text = app.session_state["originals"][1]
    assert filename.endswith(".docx") and data.startswith(b"PK")
    assert text in [item.value for item in app.text]
    assert "Original resume" in downloads()
    assert download_name("../nested/unsafe\u202ename.docx") == "_nested_unsafe_name.docx"


def test_dashboard_retry_click(empty_app, monkeypatch):
    app = empty_app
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
    provider = app.session_state["provider"]
    llm_service._deadlines[provider] = llm_service.time.monotonic() + 38
    app.run()
    assert button(app, "Retry Failed Files").disabled
    assert any("Retry available in" in item.value for item in app.warning)
    assert parse.call_count == 1
    llm_service._deadlines.clear()
    app.run()
    assert not button(app, "Retry Failed Files").disabled
    button(app, "Retry Failed Files").click().run()
    app.run()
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


def test_mixed_upload_through_dashboard_and_downloads(empty_app, tmp_path, monkeypatch, caplog):
    app = empty_app
    """Only the Groq SDK response is replaced. Exercise the real parsers and reports."""
    import csv
    import json
    from io import StringIO

    import streamlit as st
    from PIL import Image
    from examples import demo_batch as demo

    responses = demo.create_samples(tmp_path)
    Image.new("RGB", (120, 100), "white").save(tmp_path / "scan.pdf")
    (tmp_path / "invalid.pdf").write_bytes(b"not a PDF")
    uploads = [(p.name, p.read_bytes(), "application/pdf" if p.suffix == ".pdf" else
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
               for p in sorted(tmp_path.iterdir()) if p.suffix in (".docx", ".pdf")]
    requests = []

    def reply(**kwargs):
        text = kwargs["messages"][1]["content"]
        if text == demo.JOB_TEXT:
            requests.append("job")
            output = demo.sample_job().model_dump_json()
        elif text in responses:
            requests.append("resume")
            output = responses[text]
        else:
            requests.append("match")
            output = demo.mock_matching("", text)
        choice = Mock()
        choice.message.content = output
        return Mock(choices=[choice])

    client = Mock()
    client.chat.completions.create.side_effect = reply
    monkeypatch.setenv("GROQ_API_KEY", "fictional-secret-marker")
    monkeypatch.setattr(llm_service, "groq_client", lambda: client)
    app.button(key="nav_Settings").click().run()
    app.selectbox(key="provider_picker").select("groq").run()
    app.button(key="nav_NewAnalysis").click().run()
    from ui import exports
    download = Mock(wraps=exports.download)
    monkeypatch.setattr(exports, "download", download)
    monkeypatch.setattr(st, "download_button", Mock(side_effect=AssertionError("No public media")))
    app.file_uploader(key="jd_upload").set_value(("job.txt", demo.JOB_TEXT.encode(), "text/plain"))
    app.file_uploader(key="uploads").set_value(uploads)
    app.checkbox(key="consent_groq").check().run()
    assert not requests
    button(app, "Analyze Resumes").click().run()
    assert app.session_state["page"] == "Dashboard"
    batch = app.session_state["batch"]
    assert batch["batch_summary"] == dict(total_files=8, processed=5, invalid=1,
                                           duplicates=1, manual_review=1, failed=0)
    assert batch["review_required"][0]["file"] == "scan.pdf"
    assert batch["batch_results"][0]["score"] == 100
    assert not app.session_state["shortlist"]
    app.button(key="nav_Candidates").click().run()
    app.button(key="view_1").click().run()
    app.button(key="save_1").click().run()
    app.button(key="nav_Shortlisted").click().run()
    app.button(key="nav_Analytics").click().run()
    app.button(key="theme").click().run()
    assert len(app.get("plotly_chart")) == 6
    assert requests == ["job"] + ["resume", "match"] * 5
    files = {call.args[2]: call.args[1] for call in download.call_args_list}
    assert json.loads(files["results.json"]) == batch["batch_results"]
    assert json.loads(files["candidate.json"]) == batch["batch_results"][1]
    assert json.loads(files["skipped.json"]) == batch["skipped_resumes"]
    assert files["1.docx"] == (tmp_path / "1.docx").read_bytes()
    for filename, count in [("results.csv", 5), ("shortlist.csv", 1)]:
        rows = list(csv.DictReader(StringIO(files[filename].decode("utf-8-sig"))))
        assert len(rows) == count
        if count == 1:
            assert rows[0]["Name"] == "Blair Example"
    for marker in ("fictional-secret-marker", "Blair Example", "ari@example.invalid"):
        assert marker not in caplog.text


def test_reuse_unchanged_work_and_invalidate_changed_job(monkeypatch):
    from types import SimpleNamespace
    from parsers import resume_parser

    docs, responses = workspace.demo_documents()
    files = [(name, data) for name, data, text in docs.values() if isinstance(text, str)]
    extract = Mock(wraps=resume_parser.extract_text)
    monkeypatch.setattr(resume_parser, "extract_text", extract)
    job = Mock(side_effect=lambda text: workspace.sample_job().model_copy(update={"role": text}))
    parse = Mock(side_effect=lambda text: workspace.Resume.model_validate_json(responses[text]))
    real_match = workspace.match_job_resume
    match = Mock(side_effect=lambda j, r: real_match(j, r, generate=workspace.mock_matching))
    monkeypatch.setattr(workspace, "parse_job_description", job)
    monkeypatch.setattr(workspace, "parse_resume", parse)
    monkeypatch.setattr(workspace, "match_job_resume", match)
    first = workspace.screen(files[:2])
    state = SimpleNamespace(**workspace.evaluate(first, description="Role A"))
    reordered = workspace.screen([files[1], files[0], files[2], files[0]], first)
    second = workspace.evaluate(reordered, description="Role A", previous=state)
    assert (extract.call_count, job.call_count, parse.call_count, match.call_count) == (3, 1, 3, 3)
    assert second["batch"]["batch_summary"]["duplicates"] == 1
    assert second["batch"]["batch_results"][0]["candidate_details"]["name"] == "Blair Example"
    updated = workspace.evaluate(reordered, description="Role B", previous=SimpleNamespace(**second))
    assert updated["role"] == "Role B"
    assert (job.call_count, parse.call_count, match.call_count) == (2, 3, 6)
    assert updated["batch"]["batch_summary"]["processed"] == 3
    workspace.evaluate(first, description="Role A")  # Fresh session has no cache.
    assert (job.call_count, parse.call_count, match.call_count) == (3, 5, 8)


def test_demo_temp_cleanup(monkeypatch):
    from tempfile import TemporaryDirectory
    from pathlib import Path

    folders = []

    def temporary():
        folder = TemporaryDirectory()
        folders.append(Path(folder.name))
        return folder

    monkeypatch.setattr(workspace, "TemporaryDirectory", temporary)
    workspace.demo_documents()
    assert folders and all(not path.exists() for path in folders)


def test_analysis_messages():
    from ui.analysis import outcome
    assert "failed" in outcome(dict(processed=0, failed=2))
    assert "Partial success" in outcome(dict(processed=1, failed=1))
    assert "Analysis complete" in outcome(dict(processed=2, failed=0, total_files=2))


def test_scoring_retry_skips_both_ai_stages(monkeypatch):
    from types import SimpleNamespace
    from services import batch_processor
    docs, responses = workspace.demo_documents()
    doc = docs["upload-1.pdf"]
    parse = Mock(return_value=workspace.Resume.model_validate_json(responses[doc[2]]))
    real = workspace.match_job_resume
    match = Mock(side_effect=lambda j, r: real(j, r, generate=workspace.mock_matching))
    monkeypatch.setattr(workspace, "parse_job_description", lambda _: workspace.sample_job())
    monkeypatch.setattr(workspace, "parse_resume", parse)
    monkeypatch.setattr(workspace, "match_job_resume", match)
    with monkeypatch.context() as patch:
        patch.setattr(batch_processor, "generate_summary", Mock(side_effect=ValueError()))
        state = SimpleNamespace(**workspace.evaluate({"upload-1.pdf": doc}, description="Job"), revision=0)
    assert state.batch["failed_resumes"][0]["stage"] == "Scoring"
    workspace.retry_failed(state)
    assert state.batch["batch_summary"]["processed"] == 1
    parse.assert_called_once()
    match.assert_called_once()


def test_interrupted_replacement_preserves_saved_shortlist(empty_app, monkeypatch):
    from services import jobs
    page = empty_app
    docs, responses = workspace.demo_documents()
    doc = docs["upload-1.pdf"]
    parse = Mock(return_value=workspace.Resume.model_validate_json(responses[doc[2]]))
    monkeypatch.setattr(workspace, "parse_resume", parse)
    monkeypatch.setattr(workspace, "parse_job_description", lambda _: workspace.sample_job())
    real = workspace.match_job_resume
    match = Mock(side_effect=lambda j, r: real(j, r, generate=workspace.mock_matching))
    monkeypatch.setattr(workspace, "match_job_resume", match)
    page.button(key="nav_NewAnalysis").click().run()
    page.text_area(key="jd").set_value("Job")
    page.file_uploader(key="uploads").set_value([("example.pdf", doc[1], "application/pdf")])
    page.checkbox[0].check().run()
    button(page, "Analyze Resumes").click().run()
    page.button(key="save_0").click().run()
    original = page.session_state["job_id"]
    button(page, "View Job Description").click().run()
    button(page, "Edit Job Description").click().run()
    page.text_area(key="jd").set_value("Updated job").run()
    for box in page.checkbox:
        box.check()
    page.run()
    match.side_effect = llm_service.ProviderError("Temporary failure")
    button(page, "Reanalyze Resumes").click().run()
    page.run()
    assert page.session_state["job_id"] != original
    assert jobs.load(original)["shortlist"] == {0}
    assert page.session_state["batch"]["batch_summary"]["failed"] == 1
    assert match.call_count == 2
    parse.assert_called_once()


def test_dashboard_heading_and_fullscreen_survive_theme_change(app):
    app.session_state["job_title"] = app.session_state["role"]
    app.run()
    for light in (False, True):
        if light:
            app.button(key="theme").click().run()
        markup = [item.proto.body for item in app.get("html")]
        assert sum("requestFullscreen()" in body for body in markup) == 1
        assert sum(app.session_state["role"] in body for body in markup) == 1
        assert any("<h1>Dashboard</h1>" in body for body in markup)
        assert app.session_state["light"] == light
