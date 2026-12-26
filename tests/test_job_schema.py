"""Check valid inputs, defaults, and common data entry mistakes."""

import pytest
from pydantic import ValidationError

from schemas.job_schema import JobDescription


@pytest.fixture
def job_data():
    # Each test gets a fresh dictionary so changes stay local to that test.
    return {
        "role": "  AI Engineer  ",
        "required_skills": [" Python "],
        "minimum_experience": 0,
        "responsibilities": ["Evaluate model responses."],
    }


def test_valid_job_and_defaults(job_data):
    job = JobDescription(**job_data)
    assert job.role == "AI Engineer"
    assert job.required_skills == ["Python"]
    assert job.minimum_experience == 0
    assert job.preferred_skills == []
    assert job.educational_requirements == []
    assert JobDescription.model_validate_json(job.model_dump_json(indent=4)) == job


@pytest.mark.parametrize("field", ["role", "required_skills", "minimum_experience", "responsibilities"])
def test_missing_required_field(job_data, field):
    del job_data[field]
    with pytest.raises(ValidationError) as error:
        JobDescription(**job_data)
    assert error.value.errors()[0]["type"] == "missing"


@pytest.mark.parametrize(
    "field, value",
    [
        ("role", "   "),
        ("required_skills", "Python"),
        ("required_skills", ["Python", " "]),
        ("preferred_skills", [""]),
        ("minimum_experience", -1),
        ("minimum_experience", 1.5),
        ("minimum_experience", "2"),
        ("minimum_experience", True),
        ("educational_requirements", [" "]),
        ("responsibilities", [""]),
        ("unexpected_field", "typo"),
    ],
)
def test_invalid_field(job_data, field, value):
    job_data[field] = value
    with pytest.raises(ValidationError) as error:
        JobDescription(**job_data)
    assert error.value.errors()[0]["loc"][0] == field

@pytest.mark.parametrize("field", ["required_skills", "responsibilities"])
def test_unspecified_lists_can_be_empty(job_data, field):
    job_data[field] = []
    assert getattr(JobDescription(**job_data), field) == []
