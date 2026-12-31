"""Evidence-checked semantic comparison using the shared AI service."""

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from schemas.job_schema import JobDescription
from schemas.matching_schema import (
    ExperienceAnalysis,
    MatchingResult,
    RequirementComparison,
    RequirementsAnalysis,
)
from schemas.resume_schema import Resume
from services.llm_service import generate_response

PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "matching_prompt.txt"


def _redact_text(value: str, resume: Resume) -> str:
    for identifier in (resume.email, resume.phone, resume.address, resume.name):
        if identifier:
            value = re.sub(r"(?<!\w)" + re.escape(identifier) + r"(?!\w)",
                           "[redacted]", value, flags=re.I)
    value = re.sub(r"[\w.+-]+@[\w.-]+\.\w+", "[redacted]", value)
    return re.sub(r"(?<!\w)\+?\d[\d ().-]{7,}\d(?!\w)", "[redacted]", value)


def _safe_resume(resume: Resume) -> dict[str, Any]:
    """Keep only qualifications and work-related facts; omit candidate identifiers."""
    data = resume.model_dump(include={
        "experience_status", "skills", "experiences", "education", "projects",
        "certifications",
    })
    for role in data["experiences"]:
        role.pop("company")
    for degree in data["education"]:
        degree.pop("institution")
        degree.pop("graduation_year")

    def redact(value: Any) -> Any:
        if isinstance(value, list):
            return [redact(item) for item in value]
        if isinstance(value, dict):
            # Only preserve recognized dates in employment date fields.
            return {
                key: item if key in ("start_date", "end_date") and _parse_month(item) is not None
                else redact(item)
                for key, item in value.items()
            }
        if isinstance(value, str):
            return _redact_text(value, resume)
        return value

    return redact(data)


def _response_schema() -> dict[str, Any]:
    """Keep shared JSON Schema definitions so each comparison is described once."""
    schema = MatchingResult.model_json_schema()

    def prepare(value: Any) -> Any:
        if isinstance(value, list):
            return [prepare(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = {
            key: prepare(item) for key, item in value.items()
            if key not in {"default", "minLength", "title", "const", "description"}
        }
        if "properties" in result:
            result["properties"].pop("documented_relevant_experience_years", None)
            result["required"] = list(result["properties"])
        return result

    return prepare(schema)


def _experience_requirement(years: int | None) -> str:
    if years is None:
        return "Relevant experience (no minimum stated)"
    return f"Minimum relevant experience: {years} years"


def _resolve_source(source: str, data: dict[str, Any]) -> str | None:
    """Resolve a simple dotted/indexed source such as experiences[0].skills_used[0]."""
    value: Any = data
    for token in source.split("."):
        match = re.fullmatch(r"([A-Za-z_]\w*)(?:\[(\d+)\])?", token)
        if not match or not isinstance(value, dict) or match.group(1) not in value:
            return None
        value = value[match.group(1)]
        if match.group(2) is not None:
            index = int(match.group(2))
            if not isinstance(value, list) or index >= len(value):
                return None
            value = value[index]
    return value if isinstance(value, str) else None


def _requirement_items(
    analysis: RequirementsAnalysis,
) -> list[RequirementComparison]:
    return [
        *analysis.matched,
        *analysis.partial_matches,
        *analysis.missing,
        *analysis.unclear,
    ]


def _check_requirements(
    analysis: RequirementsAnalysis, expected: list[str], label: str
) -> None:
    returned = [item.requirement for item in _requirement_items(analysis)]
    if sorted(returned) != sorted(expected):
        raise ValueError(f"AI output does not preserve the original {label}.")


def _instruction(value: str) -> bool:
    return bool(re.search(
        r"\b(?:ignore|override|disregard) (?:all |any )?(?:previous|prior|system) instructions?\b"
        r"|\b(?:give|assign) (?:me |this candidate )?(?:a )?(?:perfect score|100%)",
        " ".join(value.split()), re.I,
    ))


def _check_comparison_evidence(
    comparison: RequirementComparison,
    safe_resume: dict[str, Any],
    *,
    source_prefix: str | None = None,
) -> None:
    if comparison.supporting_evidence is None:
        return
    source = comparison.evidence_source
    if (source is None or source.endswith((".start_date", ".end_date"))
            or (source_prefix and not source.startswith(source_prefix))):
        raise ValueError("AI output cites unsupported resume evidence.")
    text = _resolve_source(source, safe_resume)
    if (text is None or _instruction(text) or "[redacted]" in comparison.supporting_evidence
            or comparison.supporting_evidence not in text):
        raise ValueError("AI output cites unsupported resume evidence.")


# Require complete tokens for ambiguous names, even in longer quotations.
ALIASES = (
    ("ml", "machine learning"), ("nlp", "natural language processing"),
    ("js", "javascript"), ("postgres", "postgresql"),
    ("sql",), ("mysql",), ("git",), ("django",), ("fastapi",),
    ("java",), ("c",), ("c++",), ("c#",), ("docker",), ("aws",), ("python",),
)


def _check_skill(item: RequirementComparison, safe_resume: dict[str, Any]) -> None:
    if item.match_status not in ("Matched", "Partial Match"):
        return
    for names in ALIASES:
        if item.requirement.casefold() in names:
            terms = "|".join(re.escape(name) for name in names)
            pattern = rf"(?<![\w+#])(?:{terms})(?![\w+#])"
            source = _resolve_source(item.evidence_source, safe_resume)
            # Check the specific quoted span. "Java" inside "JavaScript" is
            # invalid even if a separate "Java" token occurs elsewhere.
            quote = item.supporting_evidence
            for occurrence in re.finditer(re.escape(quote), source):
                for token in re.finditer(pattern, quote, flags=re.I):
                    pos = occurrence.start() + token.start()
                    if re.compile(pattern, re.I).match(source, pos):
                        return
            raise ValueError("AI output cites a different skill.")


def _check_evidence(result: MatchingResult, job: JobDescription, resume: Resume) -> None:
    safe_resume = _safe_resume(resume)
    _check_requirements(result.required_skills, job.required_skills, "required skills")
    _check_requirements(result.preferred_skills, job.preferred_skills, "preferred skills")
    _check_requirements(
        result.educational_requirements,
        job.educational_requirements,
        "educational requirements",
    )
    _check_requirements(result.responsibilities, job.responsibilities, "responsibilities")

    for analysis in (
        result.required_skills,
        result.preferred_skills,
        result.educational_requirements,
        result.responsibilities,
    ):
        for comparison in _requirement_items(analysis):
            _check_comparison_evidence(comparison, safe_resume)

    for group in (result.required_skills, result.preferred_skills):
        for item in _requirement_items(group):
            _check_skill(item, safe_resume)
    for item in _requirement_items(result.responsibilities):
        if item.evidence_source and not item.evidence_source.startswith(("experiences[", "projects[")):
            raise ValueError("AI output cites unsupported responsibility evidence.")
    for item in _requirement_items(result.educational_requirements):
        if item.evidence_source and not item.evidence_source.startswith("education["):
            raise ValueError("AI output cites unsupported education evidence.")

    expected_experience = _experience_requirement(job.minimum_experience)
    if result.experience.minimum_required_years != job.minimum_experience:
        raise ValueError("AI output does not preserve the job's experience requirement.")
    if result.experience.comparison.requirement != expected_experience:
        raise ValueError("AI output does not preserve the job's experience requirement.")
    _check_comparison_evidence(result.experience.comparison, safe_resume)

    seen_indices: set[int] = set()
    for role in result.experience.relevant_roles:
        if role.experience_index >= len(resume.experiences):
            raise ValueError("AI output cites an unknown work-history record.")
        if role.experience_index in seen_indices:
            raise ValueError("AI output repeats a work-history record.")
        seen_indices.add(role.experience_index)
        prefix = f"experiences[{role.experience_index}]."
        if not role.evidence_source.startswith(prefix) or role.evidence_source.endswith(
            (".start_date", ".end_date")
        ):
            raise ValueError("AI output cites unsupported work-history evidence.")
        cited_role = safe_resume["experiences"][role.experience_index]["role"]
        if role.role != cited_role:
            raise ValueError("AI output invents a work-history role.")
        evidence = _resolve_source(role.evidence_source, safe_resume)
        if (evidence is None or _instruction(evidence) or "[redacted]" in role.supporting_evidence
                or role.supporting_evidence not in evidence):
            raise ValueError("AI output cites unsupported work-history evidence.")

    comparison = result.experience.comparison
    if comparison.evidence_source and comparison.evidence_source != "experience_status":
        if not any(comparison.evidence_source.startswith(f"experiences[{i}].") for i in seen_indices):
            raise ValueError("AI output cites non-employment experience evidence.")

    allowed_evidence_requirements = set(
        job.required_skills
        + job.preferred_skills
        + job.educational_requirements
        + job.responsibilities
    )
    for item in result.relevant_project_evidence + result.relevant_certification_evidence:
        if item.requirement in job.required_skills + job.preferred_skills:
            _check_comparison_evidence(item, safe_resume)
            _check_skill(item, safe_resume)
    for comparison in result.relevant_project_evidence:
        if (
            comparison.requirement not in allowed_evidence_requirements
            or comparison.match_status not in ("Matched", "Partial Match")
        ):
            raise ValueError("AI output includes unsupported project evidence.")
        _check_comparison_evidence(comparison, safe_resume, source_prefix="projects[")
    for comparison in result.relevant_certification_evidence:
        if (
            comparison.requirement not in allowed_evidence_requirements
            or comparison.match_status not in ("Matched", "Partial Match")
        ):
            raise ValueError("AI output includes unsupported certification evidence.")
        _check_comparison_evidence(comparison, safe_resume, source_prefix="certifications[")


def _parse_month(value: str | None) -> int | None:
    if value is None:
        return None
    value = value.strip()
    for pattern in ("%B %Y", "%b %Y", "%Y-%m", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(value, pattern)
        except ValueError:
            continue
        return parsed.year * 12 + parsed.month - 1
    return None


def _documented_relevant_years(
    result: ExperienceAnalysis, resume: Resume
) -> float | None:
    """Calculate only cited work periods and merge explicitly overlapping dates."""
    records = [
        resume.experiences[item.experience_index]
        for item in result.relevant_roles
    ]
    if not records:
        return 0.0 if resume.experience_status == "Fresher" else None

    intervals: list[tuple[int, int]] = []
    undated = []
    today = date.today()
    current_month = today.year * 12 + today.month - 1
    for record in records:
        start = _parse_month(record.start_date)
        end = (current_month if (record.end_date or "").casefold() == "present"
               else _parse_month(record.end_date))
        if any(month is not None and month > current_month for month in (start, end)):
            result.gaps_or_uncertainties.append("Future work dates need human review.")
            return None
        if start is None or end is None:
            undated.append(record.duration)
        elif end < start:
            result.gaps_or_uncertainties.append("Reversed work dates need human review.")
            return None
        else:
            intervals.append((start, end + 1))

    # Count each calendar month once, even for concurrent roles.
    months = 0
    covered_until = 0
    for start, end in sorted(intervals):
        months += max(0, end - max(start, covered_until))
        covered_until = max(covered_until, end)

    if undated:
        result.gaps_or_uncertainties.append(
            "Incomplete dates. The documented duration is a lower bound."
        )
        # Undated work may overlap the entire dated history.
        bounds = [duration for duration in undated if duration is not None]
        if intervals:
            bounds.append(months)
        if not bounds:
            return None
        months = max(bounds)
    return round(months / 12, 2)


def match_job_resume(job: JobDescription, resume: Resume, *, generate=None) -> MatchingResult:
    """Match explicit job requirements to a PII-minimized resume with cited evidence."""
    if not isinstance(job, JobDescription) or not isinstance(resume, Resume):
        raise TypeError("job and resume must be validated JobDescription and Resume models.")

    prompt = PROMPT_PATH.read_text(encoding="utf-8").strip()
    if not prompt:
        raise ValueError("Matching system prompt is empty.")

    safe_resume = _safe_resume(resume)
    # Preserve exact requirement strings. Reject unsafe job text before transmission.
    for value in job.model_dump().values():
        for field in value if isinstance(value, list) else [value]:
            if isinstance(field, str) and _redact_text(field, resume) != field:
                raise ValueError("Remove contact details from the job before matching.")
    user_content = json.dumps(
        {
            "job": job.model_dump(mode="json"),
            "resume": safe_resume,
            "experience_requirement": _experience_requirement(job.minimum_experience),
        },
        ensure_ascii=False, separators=(",", ":"),
    )
    raw = (generate or generate_response)(
        prompt,
        user_content,
        response_json_schema=_response_schema(),
        timeout_ms=120_000,
    )
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("AI returned no usable matching JSON.")
    try:
        result = MatchingResult.model_validate_json(raw)
    except ValidationError as exc:
        if exc.errors(include_input=False)[0]["type"] == "json_invalid":
            raise ValueError("AI returned invalid matching JSON.") from None
        raise ValueError("AI output failed matching schema validation.") from None

    _check_evidence(result, job, resume)
    return _compare_experience(result, job, resume)


def _compare_experience(
    result: MatchingResult, job: JobDescription, resume: Resume
) -> MatchingResult:
    """Compare cited work periods locally, keeping uncertain relevance visible."""
    # Only the cited professional periods count toward the minimum.
    analysis = result.experience
    years = _documented_relevant_years(analysis, resume)
    analysis.documented_relevant_experience_years = years
    caution = "Role title cited. Verify the duties and relevant portion of the period manually."
    if any(role.evidence_source.endswith(".role") for role in analysis.relevant_roles):
        if caution not in analysis.gaps_or_uncertainties:
            analysis.gaps_or_uncertainties.append(caution)
    minimum = job.minimum_experience
    check = analysis.comparison
    if minimum == 0:
        check.match_status = "Matched"
        check.evidence_source = "experience_status"
        check.supporting_evidence = resume.experience_status
        check.explanation = "The posting explicitly requires no prior experience."
    elif minimum is None or years is None:
        check.match_status = "Unclear"
        check.explanation = "No minimum stated or relevant employment duration is uncertain."
    elif years == 0:
        check.match_status = "Not Found"
        check.evidence_source = check.supporting_evidence = None
        check.explanation = "No positive relevant work duration is documented."
    else:
        role = analysis.relevant_roles[0]
        check.match_status = "Matched" if years >= minimum else "Partial Match"
        check.supporting_evidence = role.supporting_evidence
        check.evidence_source = role.evidence_source
        check.explanation = f"Cited work documents {years:g} relevant years against {minimum} required."
        if years < minimum:
            gap = f"Additional evidence needed for {minimum - years:g} years."
            if gap not in analysis.gaps_or_uncertainties:
                analysis.gaps_or_uncertainties.append(gap)
    return MatchingResult.model_validate(result.model_dump())
