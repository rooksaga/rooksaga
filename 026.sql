-- development-additive
-- An agent may read a source to test it. Such a run never says that something is missing.
ALTER TABLE discovery_run DROP CONSTRAINT discovery_run_trigger_check,
    ADD CONSTRAINT discovery_run_trigger_check CHECK (trigger IN ('person','schedule','agent'));
-- Why somebody stopped an app or one of its connections.
ALTER TABLE integration_event ADD COLUMN connection text NOT NULL DEFAULT '', ADD COLUMN reason text NOT NULL DEFAULT '';
-- What a decision on feedback relies on, such as the article that answers it.
ALTER TABLE feedback_stage ADD COLUMN because text NOT NULL DEFAULT '';
