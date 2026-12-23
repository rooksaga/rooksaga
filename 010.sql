-- development-additive
-- One row for each time a source was read. It keeps what was missing, never the records themselves.
CREATE TABLE discovery_run (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    provider text NOT NULL,
    connection text NOT NULL DEFAULT '',
    actor text NOT NULL,
    started_at timestamptz NOT NULL,
    finished_at timestamptz NOT NULL DEFAULT now(),
    outcome text NOT NULL CHECK (outcome IN ('complete','partial','failed')),
    problem text NOT NULL DEFAULT '',
    counts jsonb NOT NULL,
    missing jsonb NOT NULL,
    CHECK (outcome='complete' OR missing='[]'::jsonb)
);
CREATE INDEX discovery_run_latest ON discovery_run(tenant,provider,connection,id DESC);
