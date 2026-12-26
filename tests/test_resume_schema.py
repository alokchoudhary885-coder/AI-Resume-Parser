"""Offline checks for fictional resumes and nested validation."""

import json

import pytest
from pydantic import ValidationError

from examples.demo_resume import build_demo_resume
from schemas.resume_schema import Education, Experience, Project, Resume


def test_experienced_candidate():
    resume = build_demo_resume()
    assert resume.experience_status == "Experienced"
    assert resume.total_experience_years == 1.5
    assert resume.experiences[0].duration == 18
    assert isinstance(resume.education[0], Education)


def test_explicit_fresher():
    resume = Resume(experience_status="Fresher", total_experience_years=0)
    assert resume.experience_status == "Fresher"
    assert resume.total_experience_years == 0
    assert resume.experiences == []


def test_missing_information():
    resume = Resume()
    assert resume.total_experience_years is None
    assert resume.experience_status == "Unknown"
    assert resume.name is resume.email is resume.phone is resume.address is None
    assert resume.experiences == resume.education == resume.projects == []
    assert resume.skills == resume.certifications == []
    assert Resume(total_experience_years=0).experience_status == "Unknown"


def test_independent_lists():
    first = Experience()
    first.skills_used.append("SQL")
    assert Experience().skills_used == []


def test_multiple_experiences():
    resume = Resume.model_validate({"experiences": [{"role": "Analyst"}, {"role": "Lead"}]})
    assert all(isinstance(item, Experience) for item in resume.experiences)
    assert [item.role for item in resume.experiences] == ["Analyst", "Lead"]


def test_multiple_projects():
    resume = Resume(projects=[Project(project_name="A"), Project(project_name="B")])
    assert [item.project_name for item in resume.projects] == ["A", "B"]


def test_phone_preserves_leading_zeros():
    assert Resume(phone="001234").phone == "001234"


@pytest.mark.parametrize("data, location", [
    ({"total_experience_years": -0.5}, ("total_experience_years",)),
    ({"total_experience_years": float("inf")}, ("total_experience_years",)),
    ({"experience_status": "Junior"}, ("experience_status",)),
    ({"phone": 1234}, ("phone",)),
    ({"unexpected": True}, ("unexpected",)),
    ({"experiences": [{"duration": -1}]}, ("experiences", 0, "duration")),
    ({"experiences": [{"bonus": 1}]}, ("experiences", 0, "bonus")),
    ({"education": [{"graduation_year": "2023"}]}, ("education", 0, "graduation_year")),
    ({"projects": [{"technologies_used": [5]}]}, ("projects", 0, "technologies_used", 0)),
])
def test_invalid_fields(data, location):
    with pytest.raises(ValidationError) as error:
        Resume.model_validate(data)
    assert error.value.errors()[0]["loc"] == location


def test_json_round_trip():
    resume = build_demo_resume()
    raw = resume.model_dump_json(indent=4)
    assert json.loads(raw)["experiences"][0]["skills_used"] == ["Python", "SQL"]
    assert Resume.model_validate_json(raw) == resume
