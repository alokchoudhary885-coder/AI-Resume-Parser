"""Validate a manually prepared example and save it as JSON."""

from pathlib import Path

from schemas.job_schema import JobDescription


def main() -> None:
    # These values mirror data/job_description.txt. Extraction comes later.
    # Pydantic validates the fields when we create the object.
    job = JobDescription(
        role="AI Engineer",
        required_skills=["Python", "SQL", "FastAPI", "Retrieval-augmented generation (RAG)"],
        preferred_skills=["Docker", "Google Cloud"],
        minimum_experience=2,
        educational_requirements=[
            "Bachelor's degree in computer science or equivalent practical experience."
        ],
        responsibilities=[
            "Build a retrieval pipeline for product documentation.",
            "Serve the assistant through a FastAPI endpoint.",
            "Measure answer accuracy and latency on real support questions.",
        ],
    )

    # Anchor the path to this script so running from another folder also works.
    output_path = Path(__file__).resolve().parent / "outputs" / "job.json"
    output_path.parent.mkdir(exist_ok=True)
    output_path.write_text(job.model_dump_json(indent=4), encoding="utf-8")
    print(f"Saved validated job description to {output_path}")


if __name__ == "__main__":
    main()
