"""Offline requirement coverage using the verified Part 7 report."""

from schemas.matching_schema import MatchingResult, RequirementsAnalysis
from schemas.resume_schema import Resume
from services.matching_service import ALIASES

POINTS = {"Matched": 1, "Partial Match": 0.5, "Not Found": 0, "Unclear": 0}
WEIGHTS = {"required": 40, "preferred": 10, "experience": 25,
           "responsibilities": 15, "education": 10}
SKILL_NAMES = {name: names[0] for names in ALIASES for name in names}


def _unique_items(group: RequirementsAnalysis, seen_skills=None):
    """Keep required skills ahead of duplicates in the preferred list."""
    seen = set() if seen_skills is None else seen_skills
    items = []
    for item in group.matched + group.partial_matches + group.unclear + group.missing:
        key = " ".join(item.requirement.casefold().split())
        if seen_skills is not None:
            key = SKILL_NAMES.get(key, key)
        if key not in seen:
            seen.add(key)
            items.append(item)
    return items


def _categories(result: MatchingResult):
    seen = set()
    required = _unique_items(result.required_skills, seen)
    preferred = _unique_items(result.preferred_skills, seen)
    duties = _unique_items(result.responsibilities)
    experience = result.experience
    work = [experience.comparison] if experience.minimum_required_years else []
    # The best supported alternative satisfies the single education requirement.
    education = _unique_items(result.educational_requirements)[:1]
    return {
        "required": required, "preferred": preferred, "experience": work,
        "responsibilities": duties, "education": education,
    }


def calculate_score(result: MatchingResult) -> float:
    return _score(_categories(result))


def _score(groups) -> float:
    earned = total = 0
    for category, items in groups.items():
        if items:
            weight = WEIGHTS[category]
            points = sum(POINTS[item.match_status] for item in items)
            earned += weight * points / len(items)
            total += weight
    return round(100 * earned / total, 2) if total else 0.0


def get_rating(score: float) -> str:
    if score >= 90:
        return "Excellent"
    if score >= 75:
        return "Very Good"
    if score >= 60:
        return "Good"
    if score >= 40:
        return "Bad"
    return "Very Bad"


def _matched(items):
    if not items or items[0].match_status in ("Partial Match", "Unclear"):
        return None
    return items[0].match_status == "Matched"


def generate_summary(result: MatchingResult, resume: Resume) -> dict:
    groups = _categories(result)
    score = _score(groups)
    skills = groups["required"] + groups["preferred"]
    duties = groups["responsibilities"]
    degrees = [entry.degree for entry in resume.education if entry.degree]
    return {
        "score": score,
        "rating": get_rating(score),
        "matched": {
            "skills": [i.requirement for i in skills if i.match_status == "Matched"],
            "responsibilities": [i.requirement for i in duties if i.match_status == "Matched"],
            "experience": _matched(groups["experience"]),
            "education": _matched(groups["education"]),
        },
        "missing": {
            "skills": [i.requirement for i in skills if i.match_status == "Not Found"],
            "responsibilities": [i.requirement for i in duties if i.match_status == "Not Found"],
        },
        "candidate_details": {
            "name": resume.name,
            "phone": resume.phone,
            "email": resume.email,
            "address": resume.address,
            "experience": resume.total_experience_years,
            "status": resume.experience_status,
            "education": list(dict.fromkeys(degrees)),
        },
    }
