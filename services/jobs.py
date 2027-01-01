"""Account-scoped HireLens jobs. Original documents stay in the active session."""
from contextlib import contextmanager
import json
from pathlib import Path
import time

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql, sqlite

from schemas.job_schema import JobDescription
from services import access, database
from services.database import accounts, history, jobs

DATABASE = Path(__file__).resolve().parents[1] / "private" / "hirelens.sqlite3"


class JobError(Exception):
    """A safe message for the dashboard."""


@contextmanager
def _database():
    owner = access.require_hr()
    if not owner:
        raise access.AccessDenied("Sign in with an approved HR account.")
    try:
        with database.engine_for(DATABASE).begin() as db:
            if db.dialect.name == "postgresql":
                # Transaction-local so a pooled connection never retains this identity.
                db.execute(sa.text("SELECT set_config('hirelens.owner', :owner, true)"),
                           {"owner": owner})
            yield db, owner
    except (sa.exc.SQLAlchemyError, OSError, database.StorageError, ValueError, KeyError, TypeError):
        raise JobError("Database unavailable. Check configuration, permissions and migrations.") from None


def _check(found):
    if not found:
        raise JobError("Job unavailable or changed in another session. Reopen it in Manage Jobs.")


def _validate(title, description):
    if not title.strip() or not description.strip():
        raise JobError("Enter both a job title and a description.")
    if len(description) > access.limit("MAX_JD_CHARS"):
        raise JobError("Job description is too long.")


def _owned(owner, job_id, version):
    _check(type(version) is int and version > 0)
    return (jobs.c.owner == owner) & (jobs.c.id == job_id) & (jobs.c.version == version)


def list_jobs(*, with_scores=False):
    with _database() as (db, owner):
        c = jobs.c
        if db.dialect.name == "postgresql":
            results = sa.cast(c.analysis, postgresql.JSONB)["batch"]["batch_results"]
            count = sa.func.jsonb_array_length(results)
            shortlisted = sa.func.jsonb_array_length(sa.cast(c.shortlist, postgresql.JSONB))
            scores = sa.func.coalesce(sa.cast(sa.func.jsonb_path_query_array(
                results, sa.cast("$[*].score", postgresql.JSONPATH)), sa.Text), "[]")
        else:
            count = sa.func.json_array_length(c.analysis, "$.batch.batch_results")
            shortlisted = sa.func.json_array_length(c.shortlist)
            scores = sa.literal_column("""(SELECT json_group_array(json_extract(value, '$.score'))
                FROM json_each(jobs.analysis, '$.batch.batch_results'))""")
        query = sa.select(c.id, c.title, c.description, c.version, c.analysis.is_not(None).label("analyzed"),
                          sa.func.coalesce(count, 0).label("candidates"), shortlisted.label("shortlisted"))
        if with_scores:
            query = query.add_columns(scores.label("scores"))
        return db.execute(query.where(c.owner == owner).order_by(c.id.desc())).mappings().all()


def check_storage():
    """Fail before sending a new batch to the AI provider if the store is unavailable."""
    with _database() as (db, owner):
        db.execute(sa.select(jobs.c.id).where(jobs.c.owner == owner).limit(1))


def check_version(job_id, version):
    """Stop a stale tab before showing obsolete results or starting more AI calls."""
    with _database() as (db, owner):
        _check(db.scalar(sa.select(jobs.c.id).where(_owned(owner, job_id, version))))


def load(job_id):
    with _database() as (db, owner):
        row = db.execute(sa.select(jobs).where(jobs.c.owner == owner, jobs.c.id == job_id)).mappings().first()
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
        dialect = postgresql if db.dialect.name == "postgresql" else sqlite
        db.execute(dialect.insert(accounts).values(owner=owner).on_conflict_do_nothing())
        return db.execute(jobs.insert().values(owner=owner, title=title.strip(),
                                              description=description, analysis=analysis)).inserted_primary_key[0]


def _current(db, condition):
    row = db.execute(sa.select(jobs).where(condition).with_for_update()).mappings().first()
    _check(row)
    return row


def _archive(db, row):
    if row["analysis"] is not None:
        values = {key: row[key] for key in ("owner", "version", "title", "description", "analysis", "shortlist")}
        db.execute(history.insert().values(**values, job_id=row["id"], archived_at=int(time.time())))


def edit(job_id, version, title, description, *, confirm=False):
    with _database() as (db, owner):
        _validate(title, description)
        condition = _owned(owner, job_id, version)
        row = _current(db, condition)
        values = dict(title=title.strip(), description=description, version=version + 1)
        if description != row["description"] and row["analysis"] is not None:
            if not confirm:
                raise JobError("Confirm clearing the previous analysis and shortlist.")
            _archive(db, row)
            values.update(analysis=None, shortlist="[]")
        _check(db.execute(jobs.update().where(condition).values(**values)).rowcount)


def delete(job_id, version, *, confirm=False):
    with _database() as (db, owner):
        if not confirm:
            raise JobError("Confirm deletion first.")
        _check(db.execute(jobs.delete().where(_owned(owner, job_id, version))).rowcount)


def save_analysis(result, source, job_id=None, version=None, *, confirm=False):
    # Whitelist derived fields. Upload bytes, extracted text and retry caches stay in memory.
    analysis = json.dumps(dict(batch=result["batch"], terms=result["terms"],
                               job=result["job"].model_dump(), source=source))
    description = result["analyzed_text"]
    if job_id is None:
        return create(result["role"], description, analysis=analysis), 1
    with _database() as (db, owner):
        condition = _owned(owner, job_id, version)
        row = _current(db, condition)
        _check(row["analysis"] is None or confirm)
        _archive(db, row)
        _check(db.execute(jobs.update().where(condition).values(
            description=description, analysis=analysis, shortlist=json.dumps(sorted(result["shortlist"])),
            version=version + 1)).rowcount)
    return job_id, version + 1


def save_shortlist(job_id, version, indices):
    with _database() as (db, owner):
        condition = _owned(owner, job_id, version)
        row = _current(db, condition)
        _check(row["analysis"] is not None)
        count = len(json.loads(row["analysis"])["batch"]["batch_results"])
        _check(all(type(i) is int and 0 <= i < count for i in indices))
        _check(db.execute(jobs.update().where(condition).values(
            shortlist=json.dumps(sorted(indices)), version=version + 1)).rowcount)
    return version + 1


def archive_list():
    with _database() as (db, owner):
        return db.execute(sa.select(history.c.job_id, history.c.version, history.c.title,
                                    history.c.archived_at).where(history.c.owner == owner)
                          .order_by(history.c.archived_at.desc())).mappings().all()


def archive_report(job_id, version):
    with _database() as (db, owner):
        row = db.execute(sa.select(history).where(history.c.owner == owner,
                         history.c.job_id == job_id, history.c.version == version)).mappings().first()
        _check(row)
        return json.dumps(dict(title=row["title"], description=row["description"],
                               shortlist=json.loads(row["shortlist"]), **json.loads(row["analysis"])))


def retention_days():
    try:
        days = int(access.setting("HISTORY_RETENTION_DAYS", "90"))
        if 1 <= days <= 36500:
            return days
    except ValueError:
        pass
    raise JobError("Configure HISTORY_RETENTION_DAYS between 1 and 36500.")


def purge_history(*, confirm=False):
    with _database() as (db, owner):
        if not confirm:
            raise JobError("Confirm deletion first.")
        cutoff = int(time.time()) - retention_days() * 86400
        return db.execute(history.delete().where(history.c.owner == owner,
                                                history.c.archived_at < cutoff)).rowcount
