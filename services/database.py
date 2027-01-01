"""SQLAlchemy storage and forward-only, transactional schema upgrades."""
from functools import lru_cache
from threading import Lock

import sqlalchemy as sa
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import NullPool

from services import access

SCHEMA = "hirelens"
metadata = sa.MetaData(schema=SCHEMA)
revision = sa.Table("schema_version", metadata, sa.Column("version", sa.Integer, primary_key=True))
accounts = sa.Table("hr_accounts", metadata, sa.Column("owner", sa.Text, primary_key=True))
jobs = sa.Table(
    "jobs", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("owner", sa.Text, sa.ForeignKey(accounts.c.owner), nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("description", sa.Text, nullable=False),
    sa.Column("analysis", sa.Text),
    sa.Column("shortlist", sa.Text, nullable=False, server_default="[]"),
    sa.Column("version", sa.Integer, nullable=False, server_default="1"),
    sqlite_autoincrement=True,
)
owner_index = sa.Index("jobs_owner_id", jobs.c.owner, jobs.c.id, unique=True)
history = sa.Table(
    "analysis_history", metadata,
    sa.Column("job_id", sa.Integer, primary_key=True),
    sa.Column("version", sa.Integer, primary_key=True),
    sa.Column("owner", sa.Text, nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("description", sa.Text, nullable=False),
    sa.Column("analysis", sa.Text, nullable=False),
    sa.Column("shortlist", sa.Text, nullable=False),
    sa.Column("archived_at", sa.BigInteger, nullable=False),
    sa.ForeignKeyConstraint(["owner", "job_id"], [jobs.c.owner, jobs.c.id], ondelete="CASCADE"),
)
sa.Index("history_age", history.c.owner, history.c.archived_at)
_lock = Lock()


class StorageError(Exception):
    """Never expose connection strings, database diagnostics or row contents."""


def postgres_url(raw, *, production):
    try:
        url = make_url(raw)
        local = url.host in ("localhost", "127.0.0.1", "::1") and not production
        if (url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"}
                or not url.host or not url.database or not url.username
                or set(url.query) - {"sslmode", "sslrootcert"}
                or any(not isinstance(v, str) for v in url.query.values())):
            raise ValueError
        if not local:
            if not url.password or url.query.get("sslmode", "verify-full") != "verify-full":
                raise ValueError
            url = url.update_query_dict({"sslmode": "verify-full",
                                         "sslrootcert": url.query.get("sslrootcert", "system")})
        return url.set(drivername="postgresql+psycopg")
    except (ValueError, TypeError, sa.exc.ArgumentError):
        raise StorageError("Check PostgreSQL DATABASE_URL and TLS settings.") from None


def database_url(path):
    raw = access.setting("DATABASE_URL")
    production = access.production()
    if raw or production:
        return postgres_url(raw, production=production)
    return URL.create("sqlite", database=str(path))


def _upgrade_jobs(db):
    accounts.create(db)
    jobs.create(db, checkfirst=True)  # Existing desktop SQLite table keeps all IDs and rows.
    db.execute(accounts.insert().from_select(["owner"], sa.select(jobs.c.owner).distinct()))
    owner_index.create(db, checkfirst=True)


def _upgrade_history(db):
    history.create(db)


UPGRADES = (_upgrade_jobs, _upgrade_history)


def upgrade(db, *, require_new_schema=False):
    """Run under a single writer lock, including legacy SQLite adoption."""
    if db.dialect.name == "postgresql":
        db.execute(sa.text("SELECT pg_advisory_xact_lock(48163742)"))
        db.execute(sa.schema.CreateSchema(SCHEMA, if_not_exists=not require_new_schema))
    elif require_new_schema:
        raise StorageError("First-time schema setup requires PostgreSQL.")
    else:
        db.exec_driver_sql("BEGIN IMMEDIATE")
    revision.create(db, checkfirst=True)
    current = db.execute(sa.select(revision.c.version)).scalar_one_or_none() or 0
    if not 0 <= current <= len(UPGRADES):
        raise StorageError("Unsupported database version.")
    for number, migrate in enumerate(UPGRADES, 1):
        if number > current:
            migrate(db)
            if current:
                db.execute(revision.update().values(version=number))
            else:
                db.execute(revision.insert().values(version=number))
            current = number


def new_engine(url):
    options = dict(hide_parameters=True, echo=False)
    if url.get_backend_name() == "sqlite":
        engine = sa.create_engine(url, **options, poolclass=NullPool,
                                  execution_options={"schema_translate_map": {SCHEMA: None}})

        @sa.event.listens_for(engine, "connect")
        def configure(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA secure_delete=ON")
        return engine
    return sa.create_engine(url, **options, pool_pre_ping=True, pool_size=3, max_overflow=1,
                            pool_timeout=10, pool_recycle=900,
                            connect_args={"connect_timeout": 10, "prepare_threshold": None})


@lru_cache(maxsize=4)
def _ready(url):
    engine = new_engine(url)
    try:
        with engine.begin() as db:
            if db.dialect.name == "sqlite":
                upgrade(db)
            elif db.execute(sa.select(revision.c.version)).scalar_one() != len(UPGRADES):
                raise StorageError("Run the database upgrade before starting HireLens.")
    except Exception:
        engine.dispose()
        raise
    return engine


def engine_for(path):
    url = database_url(path)
    if url.drivername == "sqlite":
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _lock:
        return _ready(url)
