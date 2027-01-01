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
    role = db.execute(sa.text("""
        SELECT rolcanlogin, has_database_privilege(r.oid, current_database(), 'CONNECT'),
               rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls,
               EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid),
               has_database_privilege(r.oid, current_database(), 'CREATE')
                   OR has_schema_privilege(r.oid, 'public', 'CREATE')
        FROM pg_roles r WHERE rolname = 'hirelens_app'
    """)).one_or_none()
    if role is None:
        raise SetupError("Missing restricted login. Create a dedicated hirelens_app role "
                         "in Database Roles as described in DEPLOYMENT.md.")
    login, connect, elevated, memberships, create = role
    if not login or not connect:
        raise SetupError("Check LOGIN and database CONNECT for the dedicated hirelens_app role.")
    if elevated:
        raise SetupError("The dedicated hirelens_app login must have no admin, creation, "
                         "replication or RLS bypass attributes. Review Database Roles.")
    if memberships:
        raise SetupError("Use a dedicated hirelens_app login with no role memberships.")
    if create is not False:
        raise SetupError("Review effective CREATE rights on the database and public schema. "
                         "The dedicated hirelens_app login must have neither.")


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
    if needs_schema(db):
        raise SetupError("HireLens schema missing. Run first-time setup with the migration login.")
    if not db.scalar(sa.text("SELECT to_regclass('hirelens.jobs_id_seq') IS NOT NULL")):
        raise SetupError("Jobs sequence missing. Review the existing schema and migrations.")
    if not db.scalar(sa.text("""
        SELECT current_user = 'hirelens_app' AND session_user = current_user
           AND has_schema_privilege('hirelens', 'USAGE')
           AND NOT has_schema_privilege('hirelens', 'CREATE, USAGE WITH GRANT OPTION')
           AND NOT EXISTS (SELECT FROM pg_roles WHERE rolname IN ('anon','authenticated','service_role')
                           AND has_schema_privilege(oid, 'hirelens', 'USAGE, CREATE'))
           AND has_sequence_privilege('hirelens.jobs_id_seq', 'USAGE')
           AND NOT has_sequence_privilege('hirelens.jobs_id_seq', 'SELECT, UPDATE, USAGE WITH GRANT OPTION')
    """)):
        raise SetupError("Check the restricted login, schema and sequence USAGE, grant "
                         "options and API role isolation against DEPLOYMENT.md.")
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
        if not active:
            raise SetupError("RLS inactive. Check table ownership and enable the reviewed RLS policies.")
        if grantable or any_access != full_access:
            raise SetupError("Unexpected column permissions or grant options. Review restricted grants.")
        actual.setdefault(table, set())
        if full_access:
            actual[table].add(privilege)
    if actual.keys() != GRANTS.keys():
        raise SetupError("Unexpected or missing HireLens tables. Review the schema and migrations.")
    if actual != GRANTS:
        raise SetupError("Unexpected HireLens table permissions. Compare grants with DEPLOYMENT.md.")
    _check_policies(db)
    if db.scalars(sa.select(database.revision.c.version)).all() != [len(database.UPGRADES)]:
        raise SetupError("Schema version mismatch. Review migrations before proceeding.")
