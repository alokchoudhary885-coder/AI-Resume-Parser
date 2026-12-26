"""Define the structure of a validated job description."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

# Reuse this rule for individual list items as well as the role.
NonBlankText = Annotated[str, Field(min_length=1)]


class JobDescription(BaseModel):
    """A job posting with explicit requirements and responsibilities."""

    # Trim spaces before checking length and catch misspelled field names.
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid", strict=True)

    role: NonBlankText = Field(description="Job title advertised by the employer.")
    required_skills: list[NonBlankText] = Field(
        min_length=1, description="Skills the candidate must have."
    )
    preferred_skills: list[NonBlankText] = Field(
        default_factory=list, description="Additional skills that are nice to have."
    )
    minimum_experience: int = Field(
        ge=0, description="Minimum relevant experience in whole years, including zero."
    )
    educational_requirements: list[NonBlankText] = Field(
        default_factory=list, description="Stated education or equivalent qualifications."
    )
    responsibilities: list[NonBlankText] = Field(
        min_length=1, description="Main tasks the employee will perform."
    )
