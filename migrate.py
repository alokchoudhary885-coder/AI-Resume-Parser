"""Explicit operator commands. Never run a data transfer on app startup."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import sqlalchemy as sa

from services import access, database
from services.database import accounts, history, jobs, revision, StorageError


def _rows(source, table):
    # Only fixed SQLAlchemy metadata defines names. Never interpolate CLI values.
    columns = ", ".join(table.columns.keys())
    for row in source.execute(f"SELECT {columns} FROM {table.name}"):
        item = dict(row)
        if not item["owner"].strip() or item["version"] < 1:
            raise StorageError("Invalid ownership or version.")
        saved = json.loads(item["analysis"]) if item["analysis"] is not None else None
        selected = json.loads(item["shortlist"])
        if saved is not None and set(saved) != {"job", "terms", "source", "batch"}:
            raise StorageError("Unexpected analysis fields.")
        size = len(saved["batch"]["batch_results"]) if saved is not None else 0
        if not isinstance(selected, list) or any(type(i) is not int or not 0 <= i < size for i in selected):
            raise StorageError("Invalid shortlist.")
        yield item


def _target_ready(db):
    if db.dialect.name != "postgresql":
        raise StorageError("A PostgreSQL target is required.")
    db.execute(sa.text("SET LOCAL lock_timeout = '10s'"))
    db.execute(sa.text("LOCK TABLE hirelens.hr_accounts, hirelens.jobs, "
                       "hirelens.analysis_history IN ACCESS EXCLUSIVE MODE"))
    if db.scalar(sa.select(revision.c.version)) != len(database.UPGRADES):
        raise StorageError("Upgrade the target first.")
    if any(db.scalar(sa.select(sa.literal(1)).select_from(t).limit(1)) for t in (accounts, jobs, history)):
        raise StorageError("Target must be empty.")


def transfer(path, target=None):
    """With no target, verify a consistent read-only source snapshot offline."""
    uri = path.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as source:
        source.row_factory = sqlite3.Row
        source.execute("PRAGMA trusted_schema=OFF")
        source.execute("BEGIN")
        tables = {r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "jobs" not in tables or source.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise StorageError("Expected a healthy HireLens SQLite database.")
        if "schema_version" in tables:
            version = source.execute("SELECT version FROM schema_version").fetchone()[0]
            if version != len(database.UPGRADES) or not {"hr_accounts", "analysis_history"} <= tables:
                raise StorageError("Unsupported source version.")
        owners = set()
        if "hr_accounts" in tables:
            owners.update(r[0] for r in source.execute("SELECT owner FROM hr_accounts"))
        job_owners = {row["id"]: row["owner"] for row in _rows(source, jobs)}
        owners.update(job_owners.values())
        archived = 0
        if "analysis_history" in tables:
            for row in _rows(source, history):
                if job_owners.get(row["job_id"]) != row["owner"]:
                    raise StorageError("Invalid archive ownership.")
                archived += 1
        counts = (len(owners), len(job_owners), archived)
        if target is None:
            return counts
        with target.begin() as db:
            _target_ready(db)
            for owner in sorted(owners):
                db.execute(accounts.insert().values(owner=owner))
            # Allocate fresh IDs using the PostgreSQL sequence. Remap every archive.
            ids = {}
            for row in _rows(source, jobs):
                old = row.pop("id")
                ids[old] = db.execute(jobs.insert().values(**row)).inserted_primary_key[0]
            if archived:
                for row in _rows(source, history):
                    row["job_id"] = ids[row["job_id"]]
                    db.execute(history.insert().values(**row))
            actual = tuple(db.scalar(sa.select(sa.func.count()).select_from(t))
                           for t in (accounts, jobs, history))
            if actual != counts:
                raise StorageError("Unexpected row counts.")
        return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("upgrade", help="Apply pending PostgreSQL schema upgrades.")
    copy = actions.add_parser("copy", help="Validate SQLite offline unless --apply is specified.")
    copy.add_argument("source", type=Path)
    modes = copy.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--apply", action="store_true", help="Insert into an empty upgraded PostgreSQL database.")
    args = parser.parse_args()
    engine = None
    try:
        if args.action == "upgrade" or args.apply:
            url = database.postgres_url(access.setting("DATABASE_URL"), production=access.production())
            engine = database.new_engine(url)
        if args.action == "upgrade":
            with engine.begin() as db:
                database.upgrade(db)
            print("PostgreSQL schema is current.")
        else:
            counts = transfer(args.source, engine)
            print("Copied" if args.apply else "Dry run only", "accounts, jobs, archives", counts)
    except Exception:
        raise SystemExit("Migration failed. Check the source, TLS, schema version, privileges and empty target.") from None
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    main()
