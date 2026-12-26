"""Run from the project root with python -m examples.demo_resume."""

from pathlib import Path

from schemas.resume_schema import Education, Experience, Project, Resume


def build_demo_resume() -> Resume:
    """Construct a validated example using only fictional details."""
    return Resume(
        name="Alex Example",
        email="alex@example.invalid",
        phone="+1 202-555-0142",
        address="Example City",
        total_experience_years=1.5,
        experience_status="Experienced",
        skills=["Python", "SQL"],
        experiences=[
            Experience(
                company="Example Data Lab",
                role="Data Engineer",
                start_date="January 2024",
                end_date="June 2025",
                duration=18,
                description="Built reporting tools.",
                responsibilities=["Validate incoming data."],
                skills_used=["Python", "SQL"],
            )
        ],
        education=[
            Education(
                degree="BSc",
                institution="Example University",
                specialization="Computer Science",
                graduation_year=2023,
            )
        ],
        projects=[
            Project(
                project_name="Dataset Checker",
                description="Flags missing values in sample datasets.",
                technologies_used=["Python"],
            )
        ],
        certifications=[],
    )


def main() -> None:
    """Write the complete nested object as a single JSON document."""
    output = Path(__file__).resolve().parents[1] / "outputs" / "resume.json"
    formatted = build_demo_resume().model_dump_json(indent=4)
    output.parent.mkdir(exist_ok=True)
    output.write_text(formatted, encoding="utf-8")
    print(formatted)


if __name__ == "__main__":
    main()
