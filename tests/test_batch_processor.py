"""Sequential batch checks with generated documents and offline Gemini responses."""

import json
from unittest.mock import Mock

import pytest
from docx import Document
from google.genai import errors

from examples import demo_batch as demo
from parsers import resume_parser
from schemas.job_schema import JobDescription
from services import batch_processor as batch
from services import llm_service, matching_service


@pytest.fixture
def job():
    return JobDescription(
        role="Developer", required_skills=["Python"], minimum_experience=0,
        responsibilities=[],
    )


@pytest.fixture
def samples(tmp_path, monkeypatch):
    responses = demo.create_samples(tmp_path)
    parse = Mock(side_effect=lambda prompt, text, **kwargs: responses[text])
    match = Mock(side_effect=demo.mock_matching)
    monkeypatch.setattr(resume_parser, "generate_response", parse)
    monkeypatch.setattr(matching_service, "generate_response", match)
    return parse, match


def test_offline_demo_and_reports(tmp_path, monkeypatch):
    client = Mock()
    monkeypatch.setattr(llm_service, "get_client", client)
    parse_job = Mock(wraps=demo.parse_job_description)
    monkeypatch.setattr(demo, "parse_job_description", parse_job)
    reports = demo.run_demo()
    client.assert_not_called()
    parse_job.assert_called_once_with(demo.JOB_TEXT)
    assert reports["batch_summary"] == {
        "total_files": 7, "processed": 5, "duplicates": 1, "invalid": 1,
        "manual_review": 0, "failed": 0,
    }
    for index, result in enumerate(reports["batch_results"]):
        name, skills, degree, years = demo.PROFILES[index]
        assert list(result) == ["score", "rating", "matched", "missing", "candidate_details"]
        person = result["candidate_details"]
        assert person["name"] == f"{name} Example"
        assert person["email"] == f"{name.lower()}@example.invalid"
        assert person["education"] == [degree] and person["experience"] == years
        assert set(result["matched"]["skills"]) == set(skills) & {"Python", "SQL", "Git"}
        detail = reports["batch_evidence"][index]
        assert detail["file"].startswith(str(index) + ".")
        assert detail["matching"]["human_review_required"] is True
        assert "supporting_evidence" not in json.dumps(result)
    batch.save_batch(reports, tmp_path)
    for key, data in reports.items():
        assert json.loads((tmp_path / f"{key}.json").read_text(encoding="utf-8")) == data


def test_empty_folder(job, tmp_path, monkeypatch):
    process = Mock()
    monkeypatch.setattr(batch, "process_resume_file", process)
    reports = batch.process_resumes(job, tmp_path.iterdir())
    process.assert_not_called()
    assert set(reports["batch_summary"].values()) == {0}
    assert reports["batch_results"] == reports["batch_evidence"] == []


def test_mixed_batch_limits_calls_and_extraction(job, samples, tmp_path, monkeypatch):
    parse, match = samples
    extract = Mock(wraps=resume_parser.extract_text)
    monkeypatch.setattr(resume_parser, "extract_text", extract)
    doc = Document()
    doc.add_paragraph("Skills: SQL")
    doc.save(tmp_path / "short.docx")
    (tmp_path / "empty.pdf").touch()
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.4\nbroken")
    files = sorted(tmp_path.iterdir())
    reports = batch.process_resumes(job, files)
    assert reports["batch_summary"] == {
        "total_files": 10, "processed": 5, "duplicates": 1, "invalid": 3,
        "manual_review": 1, "failed": 0,
    }
    assert reports["review_required"][0]["file"] == "short.docx"
    assert len(reports["skipped_resumes"]) == 4
    assert parse.call_count == match.call_count == 5
    assert extract.call_count == 7  # Five resumes, short DOCX and broken PDF.
    assert all(path.exists() for path in files)
    assert batch.process_resumes(job, [files[0]])["batch_summary"]["processed"] == 1


@pytest.mark.parametrize("code", [429, 504])
def test_http_failure_respects_cooldown(job, tmp_path, monkeypatch, code):
    responses = demo.create_samples(tmp_path)
    files = sorted(tmp_path.iterdir())[:3]
    client = Mock()
    monkeypatch.setattr(llm_service, "get_client", lambda: client)
    monkeypatch.setattr(matching_service, "generate_response", demo.mock_matching)
    error = errors.ClientError if code == 429 else errors.ServerError
    parsed = list(responses.values())
    call = client.models.generate_content
    call.side_effect = [
        Mock(text=parsed[0]), error(code, {"error": {"message": "private-marker"}}),
        Mock(text=parsed[2]),
    ]
    reports = batch.process_resumes(job, files)
    if code == 429:
        assert call.call_count == 2
        assert reports["batch_summary"]["failed"] == 2
        assert "429" in reports["failed_resumes"][0]["reason"]
        assert "paused" in reports["failed_resumes"][1]["reason"]
        assert "private-marker" not in json.dumps(reports)
        return
    assert call.call_count == 3
    assert reports["batch_summary"]["failed"] == 1
    assert reports["batch_summary"]["processed"] == 2
    assert reports["failed_resumes"][0]["file"] == "1.docx"
    assert str(code) in reports["failed_resumes"][0]["reason"]
    assert "private-marker" not in json.dumps(reports)
    assert [entry["file"] for entry in reports["batch_evidence"]] == ["0.pdf", "2.pdf"]


@pytest.mark.parametrize("stage", ["parse", "match"])
def test_invalid_response_isolated(job, samples, tmp_path, stage):
    parse, match = samples
    call = parse if stage == "parse" else match
    original = call.side_effect

    def fail_second(*args, **kwargs):
        if call.call_count == 2:
            return '{"private-marker":true}'
        return original(*args, **kwargs)

    call.side_effect = fail_second
    reports = batch.process_resumes(job, sorted(tmp_path.iterdir())[:3])
    assert reports["batch_summary"]["failed"] == 1
    assert len(reports["batch_results"]) == 2
    assert reports["failed_resumes"][0]["file"] == "1.docx"
    assert "private-marker" not in json.dumps(reports)
    assert parse.call_count == 3
    assert match.call_count == (2 if stage == "parse" else 3)


def test_job_must_be_validated():
    with pytest.raises(TypeError, match="JobDescription"):
        batch.process_resumes({}, [])


def test_live_flag_uses_one_job_and_only_fictional_files(job, monkeypatch, capsys):
    parse_job = Mock(return_value=job)
    process = Mock(return_value={"batch_summary": {"total_files": 7}})
    save = Mock()
    monkeypatch.setattr("sys.argv", ["demo_batch", "--live"])
    monkeypatch.setattr(demo, "parse_job_description", parse_job)
    monkeypatch.setattr(demo, "process_resumes", process)
    monkeypatch.setattr(demo, "save_batch", save)
    demo.main()
    parse_job.assert_called_once_with(demo.JOB_TEXT)
    process.assert_called_once()
    received_job, files = process.call_args.args
    assert received_job is job
    assert [path.name for path in files] == [
        "0.pdf", "1.docx", "2.pdf", "3.docx", "4.pdf", "copy.pdf", "screenshot.png",
    ]
    save.assert_called_once_with(process.return_value)
    assert json.loads(capsys.readouterr().out) == {"total_files": 7}
