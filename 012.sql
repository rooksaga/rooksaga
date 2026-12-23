-- development-additive
-- What a source reported and nobody has decided yet. A new row only when something about a finding changes.
CREATE TABLE discovery_finding (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    provider text NOT NULL,
    connection text NOT NULL DEFAULT '',
    ref text NOT NULL,
    run_id bigint NOT NULL REFERENCES discovery_run(id),
    action text NOT NULL CHECK (action IN ('create','refresh','review','done')),
    reason text NOT NULL,
    body jsonb NOT NULL CHECK (jsonb_typeof(body)='object'),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX discovery_finding_latest ON discovery_finding(tenant,provider,connection,ref,id DESC);
