"""Run inside the application container in CI."""
import psycopg

with psycopg.connect() as conn:
    assert conn.execute("SELECT current_user").fetchone()[0] == "muninn_runtime"
    for statement in (
        "CREATE TABLE blocked(id int)",
        "CREATE TEMP TABLE blocked(id int)",
        "ALTER TABLE decision ADD COLUMN blocked int",
        "UPDATE decision SET reviewer='other' WHERE false",
        "DELETE FROM knowledge_revision WHERE false",
        "DELETE FROM directory_revision WHERE false",
        "DELETE FROM graph_revision WHERE false",
        "UPDATE knowledge_image SET content=content WHERE false",
        "DELETE FROM sighting WHERE false",
        "UPDATE login_session SET role='administrator' WHERE false",
        "UPDATE model_usage SET charge=0 WHERE false",
        "DELETE FROM model_usage WHERE false",
        "UPDATE person_setting SET actor='x' WHERE false",
        "UPDATE proposal SET reason='x' WHERE false", "DELETE FROM proposal_end WHERE false",
        "UPDATE feedback SET text='x' WHERE false", "DELETE FROM feedback_stage WHERE false",
        "UPDATE owned_revision SET actor='x' WHERE false", "DELETE FROM asset_use WHERE false",
        "UPDATE library_revision SET name='x' WHERE false", "DELETE FROM library_article WHERE false",
        "UPDATE role_software SET actor='x' WHERE false", "DELETE FROM role_choice WHERE false",
        "UPDATE personal_access SET state='suggest' WHERE false", "DELETE FROM personal_access WHERE false",
        "UPDATE personal_key SET expires_at=now() WHERE false", "DELETE FROM personal_key_end WHERE false",
        "UPDATE component_list SET actor='x' WHERE false", "DELETE FROM component_list WHERE false",
        "UPDATE starter_decision SET outcome='added' WHERE false", "DELETE FROM starter_decision WHERE false",
        "UPDATE autopilot_setting SET state='on' WHERE false", "DELETE FROM autopilot_change WHERE false",
        "UPDATE question SET text='x' WHERE false", "DELETE FROM question_event WHERE false",
        "UPDATE backup_revision SET actor='x' WHERE false", "DELETE FROM backup_proof WHERE false",
        "UPDATE lookup_event SET actor='x' WHERE false", "DELETE FROM maker_site WHERE false",
        "UPDATE seat SET active=false WHERE false", "DELETE FROM contract_reading WHERE false",
        "UPDATE handover SET note='x' WHERE false", "DELETE FROM link_refusal WHERE false", "UPDATE part_choice SET left_out=false WHERE false", "UPDATE article_mark SET name='x' WHERE false", "DELETE FROM name_choice WHERE false", "DELETE FROM software_answer WHERE false", "UPDATE article_move SET address='x' WHERE false", "DELETE FROM feedback_statement WHERE false", "DELETE FROM kept_apart WHERE false", "UPDATE software_match SET product='x' WHERE false", "UPDATE lesson_revision SET title='x' WHERE false", "DELETE FROM handover_event WHERE false",
        "UPDATE account_role SET role='administrator' WHERE false",
        "UPDATE directory_revision SET role='administrator' WHERE false",
        "DELETE FROM agent_call WHERE false", "DELETE FROM inventory_revision WHERE false", "DELETE FROM ci_fact WHERE false", "DELETE FROM discovery_run WHERE false", "UPDATE keep_choice SET logs=30 WHERE false", "DELETE FROM keep_choice WHERE false", "INSERT INTO keep_run(tenant,gone) SELECT 'x','{}' WHERE false", "ALTER FUNCTION forget_history() RENAME TO blocked", "ALTER FUNCTION old_history(text,integer,integer) RENAME TO blocked", "UPDATE agent_call SET took_ms=1 WHERE false", "ALTER FUNCTION forget_agent_calls() RENAME TO blocked", "ALTER FUNCTION forget_guest_words() RENAME TO blocked", "UPDATE feedback_statement SET words='' WHERE false",
        "UPDATE agent_token SET device='x' WHERE false",
        "UPDATE agent_group SET profile='operate' WHERE false",
        "DELETE FROM agent_member WHERE false",
        "UPDATE agent_account SET agent=NULL WHERE false",
        "DELETE FROM agent_token_end WHERE false",
        "UPDATE task_event SET action='take' WHERE false",
        "UPDATE account_link SET state='waiting' WHERE false",
        "UPDATE discovery_finding SET action='done' WHERE false",
        "UPDATE discovery_schedule SET state='on' WHERE false",
        "UPDATE discovery_run SET outcome='complete' WHERE false",
        "SELECT * FROM schema_versions",
    ):
        try:
            with conn.transaction():
                conn.execute(statement)
        except psycopg.errors.InsufficientPrivilege:
            continue
        raise AssertionError(f"Unexpected privilege: {statement}")
