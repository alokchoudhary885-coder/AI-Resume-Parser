"""Validated result models for evidence-based job/resume matching."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MatchStatus = Literal["Matched", "Partial Match", "Not Found", "Unclear"]


class MatchingRecord(BaseModel):
    """Shared strict validation for generated matching data."""

    model_config = ConfigDict(
        extra="forbid", strict=True, str_strip_whitespace=True, str_min_length=1
    )


class RequirementComparison(MatchingRecord):
    """One job requirement compared with cited resume evidence."""

    requirement: str
    match_status: MatchStatus
    supporting_evidence: str | None
    evidence_source: str | None
    explanation: str

    @model_validator(mode="after")
    def validate_evidence_pair(self) -> "RequirementComparison":
        has_evidence = self.supporting_evidence is not None
        has_source = self.evidence_source is not None
        if has_evidence != has_source:
            raise ValueError("Evidence and its source must be provided together.")
        if self.match_status in ("Matched", "Partial Match") and not has_evidence:
            raise ValueError("Matched requirements must cite resume evidence.")
        if self.match_status == "Not Found" and has_evidence:
            raise ValueError("Not Found requirements cannot cite supporting evidence.")
        return self


class RequirementsAnalysis(MatchingRecord):
    """Requirements grouped by their independent match status."""

    matched: list[RequirementComparison] = Field(default_factory=list)
    partial_matches: list[RequirementComparison] = Field(default_factory=list)
    missing: list[RequirementComparison] = Field(default_factory=list)
    unclear: list[RequirementComparison] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_groups(self) -> "RequirementsAnalysis":
        for items, status in (
            (self.matched, "Matched"),
            (self.partial_matches, "Partial Match"),
            (self.missing, "Not Found"),
            (self.unclear, "Unclear"),
        ):
            if any(item.match_status != status for item in items):
                raise ValueError("Requirement status does not match its group.")
        return self


class ExperienceEvidence(MatchingRecord):
    """A relevant role with a direct reference to one work-history record."""

    experience_index: int = Field(ge=0)
    role: str | None
    supporting_evidence: str
    evidence_source: str
    explanation: str


class ExperienceAnalysis(MatchingRecord):
    """Relevant professional experience and minimum-experience comparison."""

    minimum_required_years: int | None = Field(ge=0)
    documented_relevant_experience_years: float | None = Field(
        default=None,
        ge=0,
        description="Computed locally from cited non-overlapping work history.",
    )
    relevant_roles: list[ExperienceEvidence] = Field(default_factory=list)
    comparison: RequirementComparison
    gaps_or_uncertainties: list[str] = Field(default_factory=list)


class MatchingResult(MatchingRecord):
    """Evidence summaries for human review; not a hiring recommendation."""

    required_skills: RequirementsAnalysis
    preferred_skills: RequirementsAnalysis
    experience: ExperienceAnalysis
    educational_requirements: RequirementsAnalysis
    responsibilities: RequirementsAnalysis
    relevant_project_evidence: list[RequirementComparison] = Field(default_factory=list)
    relevant_certification_evidence: list[RequirementComparison] = Field(
        default_factory=list
    )
    human_review_required: Literal[True]
