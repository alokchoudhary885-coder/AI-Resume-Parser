"""Nested Pydantic models for a resume, including incomplete records."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ResumeRecord(BaseModel):
    """Share validation rules across the resume and every nested record."""

    model_config = ConfigDict(
        extra="forbid", strict=True, str_strip_whitespace=True,
        str_min_length=1, allow_inf_nan=False,
    )


class Experience(ResumeRecord):
    """One job. Keep partial dates as written instead of inventing a day."""

    company: str | None = Field(None, description="Employer name.")
    role: str | None = Field(None, description="Job title at this employer.")
    start_date: str | None = Field(None, description="Start date as stated.")
    end_date: str | None = Field(None, description="End date or Present if stated.")
    duration: int | None = Field(None, ge=0, description="Duration in whole months.")
    description: str | None = Field(None, description="Summary of the position.")
    responsibilities: list[str] = Field(
        default_factory=list, description="Tasks performed in this role."
    )
    skills_used: list[str] = Field(
        default_factory=list, description="Skills applied in this role."
    )


class Education(ResumeRecord):
    """One educational qualification."""

    degree: str | None = Field(None, description="Degree or qualification title.")
    institution: str | None = Field(None, description="School or university name.")
    specialization: str | None = Field(None, description="Major or field of study.")
    graduation_year: int | None = Field(
        None, ge=1000, le=9999, description="Four-digit graduation year."
    )


class Project(ResumeRecord):
    """One project and its technology stack."""

    project_name: str | None = Field(None, description="Project title.")
    description: str | None = Field(None, description="Project purpose and work done.")
    technologies_used: list[str] = Field(
        default_factory=list, description="Technologies used to build the project."
    )


class Resume(ResumeRecord):
    """A candidate's contact details, qualifications and work history."""

    name: str | None = Field(None, description="Candidate name.")
    email: str | None = Field(None, description="Contact email address.")
    # A string preserves the country prefix and leading zeros.
    phone: str | None = Field(None, description="Phone number as written.")
    address: str | None = Field(None, description="Address or location as stated.")
    total_experience_years: float | None = Field(
        None, ge=0, description="Reported total experience in years, including fractions."
    )
    # An empty work history does not establish fresher status.
    experience_status: Literal["Fresher", "Experienced", "Unknown"] = Field(
        "Unknown", description="Experience category when explicitly known."
    )
    skills: list[str] = Field(default_factory=list, description="Candidate skills.")
    experiences: list[Experience] = Field(
        default_factory=list, description="Individual employment records."
    )
    education: list[Education] = Field(
        default_factory=list, description="Educational qualifications."
    )
    projects: list[Project] = Field(default_factory=list, description="Project portfolio.")
    certifications: list[str] = Field(
        default_factory=list, description="Professional certifications."
    )
