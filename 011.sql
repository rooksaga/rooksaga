-- development-additive
-- Who allowed a source to be read on a schedule, and when it was paused or stopped. Rows are only added.
CREATE TABLE discovery_schedule (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    provider text NOT NULL,
    connection text NOT NULL DEFAULT '',
    state text NOT NULL CHECK (state IN ('on','paused','stopped')),
    minutes integer NOT NULL CHECK (minutes BETWEEN 60 AND 1440),
    basis text NOT NULL,
    run_id bigint REFERENCES discovery_run(id),
    actor text NOT NULL,
    reason text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (state <> 'on' OR run_id IS NOT NULL)
);
CREATE INDEX discovery_schedule_latest ON discovery_schedule(tenant,provider,connection,id DESC);
-- What started a run, under which settings, and how many records each outcome had.
ALTER TABLE discovery_run
  ADD COLUMN trigger text NOT NULL DEFAULT 'person' CHECK (trigger IN ('person','schedule')),
  ADD COLUMN basis text NOT NULL DEFAULT '',
  ADD COLUMN plan jsonb NOT NULL DEFAULT '{}'::jsonb;
