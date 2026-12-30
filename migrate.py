"""One-shot migrator for a dedicated Rooksaga PostgreSQL database."""
from hashlib import sha256
import os
from pathlib import Path
import re
import sys

import psycopg
from psycopg import sql

import clock
import copies


class Stopped(RuntimeError):
    """A step of the database that did not work. It says the name of the file and nothing from the data."""


class Newer(RuntimeError):
    """The database was converted by a later version, in a way that this one cannot read."""


def adds(path):
    return path.read_text().partition("\n")[0] == "-- development-additive"


def state(conn):
    """The steps that this build knows, and how many of them the database has. All of them, if a later version only added something."""
    scripts = sorted(Path(__file__).parent.glob("[0-9][0-9][0-9].sql"))
    if not scripts or any(int(p.stem) != n for n,p in enumerate(scripts,1)):
        raise RuntimeError("Migrations are missing, or their numbers are not consecutive")
    installed = conn.execute("SELECT version,digest FROM schema_versions ORDER BY version").fetchall() if conn.execute("SELECT to_regclass('public.schema_versions')").fetchone()[0] else []
    for number, (path,was) in enumerate(zip(scripts,installed),1):
        if tuple(was) != (number,sha256(path.read_bytes()).hexdigest()):
            raise RuntimeError(f"Applied migration changed: {path.name}")
    if len(installed) > len(scripts) and copies.note(conn).get("since",len(installed)) > len(scripts):
        raise Newer()
    return scripts, min(len(installed),len(scripts))


def migrate(conn, until=None):
    """All steps that are missing. `until` stops after so many, for a restore that puts older rows in first."""
    conn.execute("SELECT pg_advisory_xact_lock(42101)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS schema_versions (
            version INTEGER PRIMARY KEY,
            digest TEXT NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    scripts, done = state(conn)
    for number, path in list(enumerate(scripts,1))[done:until]:
        script = path.read_bytes()
        try:
            conn.execute(script.decode())
        except psycopg.Error as e:
            raise Stopped(path.name) from e
        conn.execute("INSERT INTO schema_versions(version,digest) VALUES (%s,%s)", (number, sha256(script).hexdigest()))


def provision(conn):
    password = clock.secret("APP_DB_PASSWORD") or ""
    if not re.fullmatch("[0-9a-f]{64}", password) or password == clock.secret("PGPASSWORD"):
        raise RuntimeError("Use a separate APP_DB_PASSWORD generated with openssl rand -hex 32")
    role = conn.execute("""
        SELECT shobj_description(oid, 'pg_authid') FROM pg_roles
        WHERE rolname='muninn_runtime'
    """).fetchone()
    marker = 'OpenMuninn managed runtime v1'
    if role is None:
        conn.execute("CREATE ROLE muninn_runtime LOGIN")
        conn.execute("COMMENT ON ROLE muninn_runtime IS 'OpenMuninn managed runtime v1'")
    elif role[0] != marker:
        raise RuntimeError("Refusing to take over an existing unmanaged role")
    verifier = conn.pgconn.encrypt_password(password.encode(), b"muninn_runtime", b"scram-sha-256")
    conn.execute(sql.SQL("ALTER ROLE muninn_runtime PASSWORD {}").format(sql.Literal(verifier.decode())))
    conn.execute("""
        REVOKE CREATE ON SCHEMA public FROM PUBLIC;
        REVOKE TEMPORARY ON DATABASE postgres FROM PUBLIC;
        GRANT USAGE ON SCHEMA public TO muninn_runtime;
        GRANT SELECT, INSERT ON same_hint, provider_reading, provider_contract, signin_reading, advice_answer, task_answer, app_answer, app_choice, container_reading, container_split, collection, sighting, decision, identity_review, integration_event, inventory_revision, knowledge_revision, knowledge_image, directory_revision, knowledge_scope, graph_revision, discovery_run, discovery_schedule, discovery_finding, fact_reading, ci_fact, report_token, report_token_end, own_report, outage_window, outage, outage_watch, alert_gap, name_answer, device_list, model_choice, account_link, task_event, task_fallback, agent_token, agent_token_end, agent_group, agent_member, agent_account, agent_call, account_role, person_setting, proposal, proposal_end, feedback, feedback_stage, owned_revision, asset_use, library_revision, library_article, component_list, starter_decision, autopilot_setting, autopilot_change, question, question_event, backup_revision, backup_proof, lookup, lookup_event, maker_site, seat, contract_reading, handover, handover_event, link_refusal, lesson_revision, article_mark, name_choice, software_answer, software_match, article_move, feedback_statement, kept_apart, part_choice, role_software, role_choice, personal_access, personal_key, personal_key_end, model_usage, keep_choice, duty_choice, help_rules, rescue_event TO muninn_runtime;
        GRANT SELECT, INSERT, UPDATE, DELETE ON known_account, signin_group, signin_member TO muninn_runtime;
        GRANT UPDATE (checked_at) ON provider_reading TO muninn_runtime;
        GRANT SELECT, INSERT, UPDATE ON copy_seen, copy_job_seen, copy_run_seen TO muninn_runtime;
        GRANT SELECT, INSERT ON copy_choice TO muninn_runtime;
        GRANT SELECT, INSERT ON incident, incident_step, may_use, redundancy TO muninn_runtime;
        GRANT SELECT, INSERT, DELETE ON login_session, personal_token TO muninn_runtime;
        GRANT SELECT, INSERT ON personal_token_used TO muninn_runtime;
        GRANT SELECT, INSERT, DELETE, UPDATE (password,changed_at) ON local_account TO muninn_runtime;
        GRANT SELECT ON keep_run TO muninn_runtime;
        GRANT EXECUTE ON FUNCTION forget_agent_calls(), forget_guest_words(), forget_history() TO muninn_runtime;
    """)


def remember(conn):
    """For the next update and for an older version. What a later version wrote about its own steps stays."""
    scripts, _ = state(conn)
    known = conn.execute("SELECT count(*) FROM schema_versions").fetchone()[0] <= len(scripts)
    since = max((n for n,p in enumerate(scripts,1) if not adds(p)),default=0) if known else copies.note(conn)["since"]
    copies.write(conn,copies.LIVE,dict(version=os.getenv("BUILD_VERSION","local"),since=since))


def update():
    """Every start runs this. Only if there is something to convert, it makes a copy first."""
    mine, copy = os.getenv("BUILD_VERSION","local"), None
    with copies.beside() as other:
        with copies.opened() as conn:
            try:
                scripts, done = state(conn)
            except Newer:
                sys.exit(f"Version {copies.note(conn).get('version')} converted this database, and version {mine} cannot read it any more. Nothing was changed. "
                         "Start that version again, or go back to a copy: docker compose run --rm migrate python copies.py")
        if 0 < done < len(scripts):
            try:
                copy = copies.make(other)
            except psycopg.errors.DiskFull:
                sys.exit("There is no space for a copy of the database, so the update did not begin. Nothing was changed. Make some space and start again.")
        try:
            with copies.opened() as conn:
                migrate(conn)
                provision(conn)
                remember(conn)
        except Exception as e:
            # All steps are one transaction, so the database is still what it was, and a copy of it is of no use.
            if copy:
                copies.drop(other,copy)
            if not isinstance(e,Stopped):
                raise
            sys.exit(f"The update stopped at the step {e}. Nothing was changed. Write the image of the version from before into .env as ROOKSAGA_IMAGE, and start again.")
        if copy:
            print(f"The database was converted with {', '.join(p.name for p in scripts[done:])}. The copy from before is {copy}.")
            copies.tidy(other)


if __name__ == "__main__":
    update()
