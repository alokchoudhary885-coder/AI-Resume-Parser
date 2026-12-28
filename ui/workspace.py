"""Session-local documents and adapters for the shared batch processor."""

from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.demo_batch import JOB_TEXT, create_samples, mock_matching, sample_job
from parsers.job_parser import parse_job_description
from parsers.resume_parser import parse_resume, prepare_resume_file
from schemas.resume_schema import Resume
from services.batch_processor import process_resumes
from services.matching_service import match_job_resume


def screen(files):
    """Use generated paths so duplicate filenames and path separators are harmless."""
    seen, documents = set(), {}
    with TemporaryDirectory() as directory:
        for index, (name, data) in enumerate(files, 1):
            suffix = Path(name).suffix.lower()
            path = Path(directory) / f"upload-{index}{suffix if suffix in ('.pdf', '.docx') else '.bin'}"
            path.write_bytes(data)
            value = prepare_resume_file(path, seen)
            if isinstance(value, dict):
                value["file"] = Path(name).name
            documents[path.name] = (Path(name).name, data, value)
    return documents


def demo_documents():
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        responses = create_samples(folder)
        docs = screen((p.name, p.read_bytes()) for p in sorted(folder.iterdir()))
    return docs, responses


def review_fields(resume):
    """Extra searchable terms stay outside the compact evaluation."""
    skills = list(resume.skills)
    for role in resume.experiences:
        skills.extend(role.skills_used)
    for project in resume.projects:
        skills.extend(project.technologies_used)
    education = [value for degree in resume.education
                 for value in (degree.degree, degree.specialization) if value]
    return dict(skills=list(dict.fromkeys(skills)), education=list(dict.fromkeys(education)))


def evaluate(docs, *, responses=None, description="", progress=None, retry=None):
    """Demo responses are scoped to this call. No global SDK mocks or shared results."""
    demo = responses is not None
    parsed = {}
    if retry:
        job, docs, parsed = retry
    else:
        job = sample_job() if demo else parse_job_description(description)

    def parse_file(key, seen):
        prepared = docs[key][2]
        if isinstance(prepared, dict):
            return prepared
        if demo:
            parsed[key] = Resume.model_validate_json(responses[prepared])
        if key not in parsed:
            parsed[key] = parse_resume(prepared)
        return parsed[key]

    match = partial(match_job_resume, generate=mock_matching) if demo else match_job_resume
    batch = process_resumes(job, docs, parse_file=parse_file, match=match, progress=progress)
    originals, terms = [], []
    for record in batch["batch_evidence"]:
        terms.append(review_fields(parsed[record["file"]]))
        name, data, text = docs[record["file"]]
        record["file"] = name
        originals.append((name, data, text))
    failed = {row["file"]: docs[row["file"]] for row in batch["failed_resumes"]}
    pending = (job, failed, {k: parsed[k] for k in failed if k in parsed}) if failed and not demo else None
    for record in batch["failed_resumes"]:
        record["file"] = docs[record["file"]][0]
    return dict(batch=batch, originals=originals, role=job.role, shortlist=set(), pending=pending,
                job=job, analyzed_text=JOB_TEXT if demo else description, terms=terms,
                analyzed_docs={} if demo else docs)


def retry_failed(state):
    """Append recovered files so shortlisted indices and original documents stay aligned."""
    result = evaluate({}, retry=state.pending)
    batch, recovered = state.batch, result["batch"]
    for key in ("batch_results", "batch_evidence"):
        batch[key].extend(recovered[key])
    batch["failed_resumes"] = recovered["failed_resumes"]
    batch["batch_summary"].update(processed=len(batch["batch_results"]),
                                  failed=len(batch["failed_resumes"]))
    state.originals.extend(result["originals"])
    state.terms.extend(result["terms"])
    state.pending = result["pending"]
    state.revision += 1
