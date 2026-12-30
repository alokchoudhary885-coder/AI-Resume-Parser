"""Run the batch workflow on temporary fictional documents. Offline by default."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from docx import Document
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from parsers.job_parser import parse_job_description
from schemas.job_schema import JobDescription
from schemas.resume_schema import Resume
from services.batch_processor import process_resumes, save_batch
from services.llm_service import ProviderError

JOB_TEXT = ("Backend developer. Required skills: Python and SQL. Git is preferred. "
            "Education: BCA or B.Tech. No prior experience required.")
PROFILES = [
    ("Ari", ["Python", "SQL", "Git"], "BCA", 0),
    ("Blair", ["Python", "Django"], "B.Tech", 1),
    ("Casey", ["Java", "SQL"], "MCA", 2),
    ("Drew", ["Git", "JavaScript"], "BSc", 0),
    ("Ellis", ["Python", "SQL"], "B.Tech", 3),
]


def create_samples(folder: Path):
    """Keep the expected parser response keyed by each document's actual text."""
    responses = {}
    for index, (name, skills, degree, years) in enumerate(PROFILES):
        resume = Resume(
            name=f"{name} Example", email=f"{name.lower()}@example.invalid",
            phone=f"+1 202-555-010{index}", address="Example City",
            skills=skills, education=[{"degree": degree}], total_experience_years=years,
            experience_status="Experienced" if years else "Fresher",
        )
        lines = [resume.name, resume.email, resume.phone, resume.address, "Skills: " + ", ".join(skills),
                 f"Education: {degree}", f"Experience: {years} years ({resume.experience_status})"]
        responses["\n".join(lines)] = resume.model_dump_json()
        if index % 2 == 0:
            pdf = Canvas(str(folder / f"{index}.pdf"))
            for row, line in enumerate(lines):
                pdf.drawString(50, 750 - 20 * row, line)
            pdf.save()
        else:
            doc = Document()
            for line in lines:
                doc.add_paragraph(line)
            doc.save(folder / f"{index}.docx")
    (folder / "copy.pdf").write_bytes((folder / "0.pdf").read_bytes())
    Image.new("RGB", (20, 20)).save(folder / "screenshot.png")
    return responses


def _comparisons(requirements, sources):
    """Mock exact citations for the fictional job only."""
    groups = {"matched": [], "missing": []}
    for term in requirements:
        found = term in sources
        groups["matched" if found else "missing"].append({
            "requirement": term, "match_status": "Matched" if found else "Not Found",
            "supporting_evidence": term if found else None,
            "evidence_source": sources.get(term),
            "explanation": "Listed in the sample." if found else "No citation available.",
        })
    return groups


def mock_matching(prompt, contents, **kwargs):
    data = json.loads(contents)
    job, resume = data["job"], data["resume"]
    skills = {skill: f"skills[{i}]" for i, skill in enumerate(resume["skills"])}
    degrees = {entry["degree"]: f"education[{i}].degree" for i, entry in enumerate(resume["education"])}
    return json.dumps({
        "required_skills": _comparisons(job["required_skills"], skills),
        "preferred_skills": _comparisons(job["preferred_skills"], skills),
        "educational_requirements": _comparisons(job["educational_requirements"], degrees),
        "responsibilities": {},
        "experience": {
            "minimum_required_years": 0,
            "comparison": {
                "requirement": data["experience_requirement"], "match_status": "Unclear",
                "supporting_evidence": None, "evidence_source": None,
                "explanation": "No prior work required.",
            },
        },
        "human_review_required": True,
    })


def run_demo(live: bool = False):
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        responses = create_samples(folder)
        return _run_samples(sorted(folder.iterdir()), responses, live)


def sample_job():
    return JobDescription(
        role="Backend developer", required_skills=["Python", "SQL"], preferred_skills=["Git"],
        educational_requirements=["BCA", "B.Tech"], minimum_experience=0, responsibilities=[],
    )


def _run_samples(files, responses, live):
    if live:
        return process_resumes(parse_job_description(JOB_TEXT), files)
    job = sample_job()
    with (
        patch("parsers.job_parser.generate_response", return_value=job.model_dump_json()),
        patch("parsers.resume_parser.generate_response",
              side_effect=lambda prompt, text, **kwargs: responses[text]),
        patch("services.matching_service.generate_response", side_effect=mock_matching),
    ):
        return process_resumes(parse_job_description(JOB_TEXT), files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use AI for fictional inputs only")
    args = parser.parse_args()
    try:
        batch = run_demo(args.live)
    except ProviderError as error:
        parser.error(str(error))
    except ValueError:
        parser.error("Could not validate the demo job or sample data.")
    save_batch(batch)
    print(json.dumps(batch["batch_summary"], indent=2))


if __name__ == "__main__":
    from services.access import run_cli

    run_cli(main)
