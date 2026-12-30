"""Local, account-scoped job storage. Never persist Streamlit session state."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3

from schemas.job_schema import JobDescription
from services import access

DATABASE = Path(__file__).resolve().parents[1] / "private" / "hirelens.sqlite3"


class JobError(Exception):
    """A safe message for the dashboard."""


@contextmanager
def _database():
    access.require_hr()
    owner = access.identity()
    if not owner:
        raise access.AccessDenied("Sign in with an approved HR account.")
    try:
        DATABASE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(DATABASE)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA secure_delete = ON")
            db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    analysis TEXT,
                    shortlist TEXT NOT NULL DEFAULT '[]',
                    version INTEGER NOT NULL DEFAULT 1
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS jobs_owner ON jobs(owner, id)")
            yield db, owner
    except (sqlite3.Error, OSError) as error:
        raise JobError("Local database unavailable. Check permissions and disk space.") from error


def _check(found):
    if not found:
        raise JobError("Job unavailable or changed in another session. Reopen it in Manage Jobs.")


def _validate(title, description):
    if not title.strip() or not description.strip():
        raise JobError("Enter both a job title and a description.")
    if len(description) > access.limit("MAX_JD_CHARS"):
        raise JobError("Job description is too long.")


def list_jobs(*, with_scores=False):
    extra = "" if not with_scores else """,
        (SELECT json_group_array(json_extract(value, '$.score'))
         FROM json_each(jobs.analysis, '$.batch.batch_results')) AS scores"""

    with _database() as (db, owner):
        return db.execute(f"""
            SELECT id, title, description, version, analysis IS NOT NULL AS analyzed,
                   coalesce(json_array_length(analysis, '$.batch.batch_results'), 0) AS candidates,
                   json_array_length(shortlist) AS shortlisted{extra}
            FROM jobs WHERE owner = ? ORDER BY id DESC
        """, (owner,)).fetchall()


def check_version(job_id, version):
    """Stop a stale tab before showing obsolete results or starting more AI calls."""
    with _database() as (db, owner):
        _check(db.execute("SELECT 1 FROM jobs WHERE owner = ? AND id = ? AND version = ?",
                          (owner, job_id, version)).fetchone())


def load(job_id):
    with _database() as (db, owner):
        row = db.execute("SELECT * FROM jobs WHERE owner = ? AND id = ?", (owner, job_id)).fetchone()
        _check(row)
        data = dict(job_id=row["id"], job_version=row["version"], job_title=row["title"],
                    description=row["description"], role=row["title"])
        if row["analysis"]:
            saved = json.loads(row["analysis"])
            data.update(batch=saved["batch"], terms=saved["terms"],
                        job=JobDescription.model_validate(saved["job"]),
                        analyzed_text=row["description"], shortlist=set(json.loads(row["shortlist"])),
                        analysis_source=tuple(saved["source"]), analyzed_docs={}, parsed_text={})
        return data


def create(title, description, *, analysis=None):
    with _database() as (db, owner):
        _validate(title, description)
        return db.execute("""
            INSERT INTO jobs(owner, title, description, analysis) VALUES (?, ?, ?, ?)
        """, (owner, title.strip(), description, analysis)).lastrowid


def edit(job_id, version, title, description, *, confirm=False):
    with _database() as (db, owner):
        _validate(title, description)
        row = db.execute("""
            SELECT description, analysis IS NOT NULL AS analyzed FROM jobs
            WHERE owner = ? AND id = ? AND version = ?
        """, (owner, job_id, version)).fetchone()
        _check(row)
        changed = description != row["description"]
        if changed and row["analyzed"] and not confirm:
            raise JobError("Confirm clearing the previous analysis and shortlist.")
        _check(db.execute("""
            UPDATE jobs SET title = ?, description = ?, version = version + 1,
                analysis = CASE WHEN ? THEN NULL ELSE analysis END,
                shortlist = CASE WHEN ? THEN '[]' ELSE shortlist END
            WHERE owner = ? AND id = ? AND version = ?
        """, (title.strip(), description, changed, changed, owner, job_id, version)).rowcount)


def delete(job_id, version, *, confirm=False):
    with _database() as (db, owner):
        if not confirm:
            raise JobError("Confirm deletion first.")
        _check(db.execute("DELETE FROM jobs WHERE owner = ? AND id = ? AND version = ?",
                          (owner, job_id, version)).rowcount)


def save_analysis(result, source, job_id=None, version=None, *, confirm=False):
    # Whitelist derived fields. Upload bytes, extracted text and retry caches stay in memory.
    analysis = json.dumps(dict(batch=result["batch"], terms=result["terms"],
                               job=result["job"].model_dump(), source=source))
    description = result["analyzed_text"]
    if job_id is None:
        return create(result["role"], description, analysis=analysis), 1
    with _database() as (db, owner):
        _check(db.execute("""
            UPDATE jobs SET description = ?, analysis = ?, shortlist = ?, version = version + 1
            WHERE owner = ? AND id = ? AND version = ? AND (analysis IS NULL OR ?)
        """, (description, analysis, json.dumps(sorted(result["shortlist"])),
              owner, job_id, version, confirm)).rowcount)
    return job_id, version + 1


def save_shortlist(job_id, version, indices):
    with _database() as (db, owner):
        _check(db.execute("""
            UPDATE jobs SET shortlist = ?, version = version + 1
            WHERE owner = ? AND id = ? AND version = ? AND analysis IS NOT NULL
        """, (json.dumps(sorted(indices)), owner, job_id, version)).rowcount)
    return version + 1
