"""Session-local documents and adapters for the shared batch processor."""

import re
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.demo_batch import JOB_TEXT, create_samples, mock_matching, sample_job
from parsers.job_parser import parse_job_description
from parsers.resume_parser import parse_resume, prepare_resume_file
from schemas.resume_schema import Resume
from services import access, jobs
from services.batch_processor import _process, process_resumes
from services.matching_service import match_job_resume


def screen(files, previous=None):
    access.require_hr()
    files = list(files)
    access.check_batch(len(files))
    for _, data in files:
        access.check_size(data)
    return _screen(files, previous)


def _screen(files, previous=None):
    """Reuse only validated, byte-identical uploads. Rebuild duplicate order each time."""
    cached = {(Path(name).suffix.lower(), data): text for name, data, text in (previous or {}).values()
              if isinstance(text, str)}
    seen, documents = set(), {}
    for index, (name, data) in enumerate(files, 1):
        suffix = Path(name).suffix.lower()
        key = f"upload-{index}{suffix if suffix in ('.pdf', '.docx') else '.bin'}"
        name = re.sub(r"[^\w .()-]", "_", Path(name.replace("\\", "/")).name).strip(" .") or "upload"
        value = prepare_resume_file(name, seen, data=data, cached_text=cached.get((suffix, data)))
        documents[key] = (name, data, value)
    return documents


def demo_documents():
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        responses = create_samples(folder)
        docs = _screen((p.name, p.read_bytes()) for p in sorted(folder.iterdir()))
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


def evaluate(docs, *, responses=None, description="", progress=None, retry=None, previous=None, checkpoint=None):
    """Demo responses are scoped to this call. No global SDK mocks or shared results."""
    demo = responses is not None
    if not demo or retry is not None:
        inputs = retry[1] if retry is not None else docs
        access.check_batch(len(inputs), description)
        for _, data, _ in inputs.values():
            access.check_size(data)
        access.charge(analysis=True)
    checkpoint = {} if checkpoint is None else checkpoint
    parsed = checkpoint.setdefault("parsed", {})
    matches = checkpoint.setdefault("matches", {})
    completed = {}
    if previous and not demo and not retry:
        # Provider changes clear the workspace. Only reuse exact text in this session.
        for key, (_, _, text) in docs.items():
            if isinstance(text, str) and text in previous.parsed_text:
                parsed[key] = previous.parsed_text[text]
        if description == previous.analyzed_text:
            prior = {text: (summary, evidence["matching"])
                     for (_, _, text), summary, evidence in zip(
                         previous.originals, previous.batch["batch_results"], previous.batch["batch_evidence"])}
            completed = {key: prior[docs[key][2]] for key in parsed if docs[key][2] in prior}
    if retry:
        job, docs, parsed, matches = retry
    elif "job" in checkpoint:
        job = checkpoint["job"]
    elif previous and not demo and description == previous.analyzed_text:
        job = previous.job
    else:
        job = sample_job() if demo else parse_job_description(description)

    checkpoint["job"] = job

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
    run = _process if demo else process_resumes
    batch = run(job, docs, parse_file=parse_file, match=match, progress=progress,
                completed=completed, matches=matches)
    originals, terms = [], []
    for record in batch["batch_evidence"]:
        terms.append(review_fields(parsed[record["file"]]))
        name, data, text = docs[record["file"]]
        record["file"] = name
        originals.append((name, data, text))
    failed = {row["file"]: docs[row["file"]] for row in batch["failed_resumes"]}
    pending = None
    if failed and not demo:
        unfinished = {k: parsed[k] for k in failed if k in parsed}
        pending = (job, failed, unfinished,
                   {k: matches[k] for k in failed if k in matches})
    for record in batch["failed_resumes"]:
        record["file"] = docs[record["file"]][0]
    return dict(batch=batch, originals=originals, role=job.role, shortlist=set(), pending=pending,
                job=job, analyzed_text=JOB_TEXT if demo else description, terms=terms,
                analyzed_docs={} if demo else docs,
                parsed_text={} if demo else {docs[k][2]: value for k, value in parsed.items()})


def retry_failed(state):
    """Append recovered files so shortlisted indices and original documents stay aligned."""
    access.require_hr()
    result = evaluate({}, retry=state.pending)
    batch, recovered = state.batch.copy(), result["batch"]
    for key in ("batch_results", "batch_evidence"):
        batch[key] = batch[key] + recovered[key]
    batch["failed_resumes"] = recovered["failed_resumes"]
    batch["batch_summary"] = dict(batch["batch_summary"], processed=len(batch["batch_results"]),
                                  failed=len(batch["failed_resumes"]))
    terms = state.terms + result["terms"]
    if getattr(state, "job_id", None):
        saved = dict(batch=batch, terms=terms, job=state.job, analyzed_text=state.analyzed_text,
                     shortlist=state.shortlist)
        _, state.job_version = jobs.save_analysis(
            saved, state.analysis_source, state.job_id, state.job_version, confirm=True)
    state.batch = batch
    state.originals.extend(result["originals"])
    state.terms = terms
    state.parsed_text.update(result["parsed_text"])
    state.pending = result["pending"]
    state.revision += 1
