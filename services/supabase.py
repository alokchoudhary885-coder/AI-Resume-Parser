"""First installation and read-only checks for the private HireLens schema."""
import sqlalchemy as sa

from services import database


class SetupError(Exception):
    """Only fixed messages, never database diagnostics."""


GRANTS = {
    "schema_version": {"SELECT"},
    "hr_accounts": {"SELECT", "INSERT"},
    "jobs": {"SELECT", "INSERT", "UPDATE", "DELETE"},
    "analysis_history": {"SELECT", "INSERT", "DELETE"},
}
OWNER_CHECK = "owner = NULLIF(current_setting('hirelens.owner', true), '')"


def check_role(db):
    restricted = db.scalar(sa.text("""
        SELECT rolcanlogin AND NOT (rolsuper OR rolcreatedb OR rolcreaterole
                   OR rolreplication OR rolbypassrls)
           AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid)
           AND NOT has_database_privilege(r.oid, current_database(), 'CREATE')
           AND NOT has_schema_privilege(r.oid, 'public', 'CREATE')
        FROM pg_roles r WHERE rolname = 'hirelens_app'
    """))
    if not restricted:
        raise SetupError("Create a dedicated hirelens_app login in Database Roles with no "
                         "memberships, elevated privileges or schema creation rights.")


def needs_schema(db):
    return db.scalar(sa.text("SELECT to_regnamespace('hirelens') IS NULL"))


def initialize(db):
    """Only install into a new namespace. A concurrent or partial install must fail."""
    if len(database.UPGRADES) != 2:
        raise SetupError("Review new migrations before using first-time setup.")
    check_role(db)
    db.execute(sa.text("SET LOCAL lock_timeout = '10s'"))
    database.upgrade(db, require_new_schema=True)
    db.execute(sa.text("REVOKE ALL ON SCHEMA hirelens FROM PUBLIC"))
    db.execute(sa.text("GRANT USAGE ON SCHEMA hirelens TO hirelens_app"))
    db.execute(sa.text("GRANT USAGE ON SEQUENCE hirelens.jobs_id_seq TO hirelens_app"))
    # All identifiers and policy expressions below are fixed in this module.
    for table, rights in GRANTS.items():
        db.execute(sa.text(f"GRANT {', '.join(sorted(rights))} ON hirelens.{table} TO hirelens_app"))
        db.execute(sa.text(f"ALTER TABLE hirelens.{table} ENABLE ROW LEVEL SECURITY"))
        policy = ("FOR SELECT TO hirelens_app USING (true)" if table == "schema_version"
                  else f"FOR ALL TO hirelens_app USING ({OWNER_CHECK}) WITH CHECK ({OWNER_CHECK})")
        db.execute(sa.text(f"CREATE POLICY hirelens_access ON hirelens.{table} {policy}"))


def _check_policies(db):
    # Require the exact reviewed policies, including their deparsed PostgreSQL expressions.
    rows = db.execute(sa.text("""
        SELECT tablename, cmd, qual, with_check, permissive = 'PERMISSIVE'
               AND roles = ARRAY['hirelens_app']::name[] AS scoped
        FROM pg_policies WHERE schemaname = 'hirelens'
    """)).all()
    predicate = "(owner = NULLIF(current_setting('hirelens.owner'::text, true), ''::text))"
    expected = {("schema_version", "SELECT", "true", None, True)}
    expected.update((table, "ALL", predicate, predicate, True)
                    for table in GRANTS if table != "schema_version")
    if set(rows) != expected:
        raise SetupError("Unexpected RLS policies. Review the private schema before connecting.")


def verify_runtime(db):
    check_role(db)
    if not db.scalar(sa.text("""
        SELECT current_user = 'hirelens_app' AND session_user = current_user
           AND has_schema_privilege('hirelens', 'USAGE')
           AND NOT has_schema_privilege('hirelens', 'CREATE, USAGE WITH GRANT OPTION')
           AND NOT EXISTS (SELECT FROM pg_roles WHERE rolname IN ('anon','authenticated','service_role')
                           AND has_schema_privilege(oid, 'hirelens', 'USAGE, CREATE'))
           AND has_sequence_privilege('hirelens.jobs_id_seq', 'USAGE')
           AND NOT has_sequence_privilege('hirelens.jobs_id_seq', 'SELECT, UPDATE, USAGE WITH GRANT OPTION')
    """)):
        raise SetupError("Check runtime identity, private schema and sequence privileges.")
    # Include inherited and PUBLIC access, column grants and grant options.
    rows = db.execute(sa.text("""
        SELECT c.relname, row_security_active(c.oid), p,
               CASE WHEN p IN ('SELECT','INSERT','UPDATE','REFERENCES')
                    THEN has_any_column_privilege(c.oid, p) ELSE has_table_privilege(c.oid, p) END,
               has_table_privilege(c.oid, p),
               CASE WHEN p IN ('SELECT','INSERT','UPDATE','REFERENCES')
                    THEN has_any_column_privilege(c.oid, p || ' WITH GRANT OPTION')
                    ELSE has_table_privilege(c.oid, p || ' WITH GRANT OPTION') END
        FROM pg_class c CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE',
             'TRUNCATE','REFERENCES','TRIGGER'] || CASE WHEN current_setting('server_version_num')::int
             >= 170000 THEN ARRAY['MAINTAIN'] ELSE ARRAY[]::text[] END) p
        WHERE c.relnamespace = 'hirelens'::regnamespace AND c.relkind = 'r'
    """))
    actual = {}
    for table, active, privilege, any_access, full_access, grantable in rows:
        if not active or grantable or any_access != full_access:
            raise SetupError("RLS inactive or unexpected column or grant privileges.")
        actual.setdefault(table, set())
        if full_access:
            actual[table].add(privilege)
    if actual != GRANTS:
        raise SetupError("Unexpected HireLens table permissions.")
    _check_policies(db)
    if db.scalars(sa.select(database.revision.c.version)).all() != [len(database.UPGRADES)]:
        raise SetupError("Schema version mismatch. Review migrations before proceeding.")
