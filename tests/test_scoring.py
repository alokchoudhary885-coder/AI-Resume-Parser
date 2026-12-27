"""Offline scoring, output format and saved input checks."""

import json

import pytest

from examples import demo_scoring as demo
from schemas.job_schema import JobDescription
from schemas.matching_schema import MatchingResult, RequirementComparison
from schemas.resume_schema import Resume
from services.scoring import calculate_score, generate_summary, get_rating


def item(text, status="Matched"):
    cited = status in ("Matched", "Partial Match")
    return RequirementComparison(
        requirement=text, match_status=status, explanation="Test comparison",
        supporting_evidence=text if cited else None,
        evidence_source="skills[0]" if cited else None,
    )


@pytest.fixture
def report():
    return MatchingResult(
        required_skills={}, preferred_skills={}, responsibilities={},
        educational_requirements={}, human_review_required=True,
        experience={
            "minimum_required_years": None,
            "comparison": item("Relevant experience (no minimum stated)", "Unclear"),
        },
    )


@pytest.mark.parametrize("score,rating", [
    (0, "Very Bad"), (39.99, "Very Bad"), (40, "Bad"), (59.99, "Bad"),
    (60, "Good"), (74.99, "Good"), (75, "Very Good"), (89.99, "Very Good"),
    (90, "Excellent"), (100, "Excellent"),
])
def test_rating_boundaries(score, rating):
    assert get_rating(score) == rating


def test_all_weights_and_partial_credit(report):
    report.required_skills.matched = [item("Python")]
    report.preferred_skills.missing = [item("Git", "Not Found")]
    report.experience.minimum_required_years = 2
    report.experience.comparison = item("Two years", "Partial Match")
    report.responsibilities.matched = [item("Build APIs")]
    report.educational_requirements.matched = [item("BCA")]
    summary = generate_summary(report, Resume())
    assert summary["score"] == 77.5
    assert summary["rating"] == "Very Good"
    assert summary["matched"]["experience"] is None
    assert summary["matched"]["responsibilities"] == ["Build APIs"]
    assert summary["missing"]["skills"] == ["Git"]


def test_duplicates_and_alternative_degrees(report):
    report.required_skills.matched = [item("ML"), item("ml")]
    report.required_skills.missing = [item("SQL", "Not Found")]
    report.preferred_skills.matched = [item("Machine Learning")]
    report.educational_requirements.missing = [item("BCA", "Not Found")]
    report.educational_requirements.matched = [item("B.Tech")]
    summary = generate_summary(report, Resume())
    assert summary["matched"]["skills"] == ["ML"]
    assert summary["matched"]["education"] is True
    assert summary["score"] == 60


def test_fresher_and_hidden_review_items(report):
    report.experience.minimum_required_years = 0
    report.experience.comparison = item("Zero years")
    report.required_skills.partial_matches = [item("Docker", "Partial Match")]
    report.required_skills.unclear = [item("SQL", "Unclear")]
    report.required_skills.missing = [item("Git", "Not Found")]
    summary = generate_summary(report, Resume(experience_status="Fresher"))
    assert summary["score"] == 16.67
    assert summary["matched"]["experience"] is None
    assert summary["missing"]["skills"] == ["Git"]
    assert "Docker" not in json.dumps(summary) and "SQL" not in json.dumps(summary)
    assert report.required_skills.unclear


def test_missing_information_and_personal_details(report):
    assert calculate_score(report) == 0
    report.experience.minimum_required_years = 1
    report.experience.comparison = item("One year", "Not Found")
    empty = generate_summary(report, Resume())
    assert empty["matched"]["experience"] is False
    assert empty["candidate_details"]["experience"] is None
    assert empty["candidate_details"]["education"] == []
    other = generate_summary(report, Resume(name="Sample", total_experience_years=10))
    assert empty["score"] == other["score"]


def test_demo_json_and_stale_report(report, tmp_path, monkeypatch, capsys):
    job = JobDescription(role="Developer", required_skills=["Python"],
                         responsibilities=[], minimum_experience=None)
    report.required_skills.matched = [item("Python")]
    for key, model in [("JOB_FILE", job), ("RESUME_FILE", Resume(skills=["Python"])),
                       ("OUTPUT_FILE", report)]:
        path = tmp_path / (key + ".json")
        path.write_text(model.model_dump_json(), encoding="utf-8")
        monkeypatch.setattr(demo.files, key, path)
    assert demo.main() == 0
    output = capsys.readouterr().out.strip()
    assert output == (tmp_path / "final_evaluation.json").read_text(encoding="utf-8")
    data = json.loads(output)
    assert list(data) == ["score", "rating", "matched", "missing", "candidate_details"]
    assert list(data["matched"]) == ["skills", "responsibilities", "experience", "education"]
    assert list(data["missing"]) == ["skills", "responsibilities"]
    assert list(data["candidate_details"]) == [
        "name", "phone", "email", "address", "experience", "status", "education"
    ]
    assert data["score"] == 100
    job.required_skills = ["Java"]
    demo.files.JOB_FILE.write_text(job.model_dump_json(), encoding="utf-8")
    assert demo.main() == 1
    assert capsys.readouterr().out == ""
