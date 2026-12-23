-- development-additive
-- Autopilot for one connection. Off without a row. The latest row counts.
CREATE TABLE autopilot_setting (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    provider text NOT NULL,
    connection text NOT NULL,
    state text NOT NULL CHECK (state IN ('on','off','stopped')),
    actor text NOT NULL,
    reason text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX autopilot_setting_latest ON autopilot_setting(tenant,provider,connection,id DESC);
-- What it did, what it would have done, what was taken back, and why a run changed nothing.
CREATE TABLE autopilot_change (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    provider text NOT NULL,
    connection text NOT NULL,
    run_id bigint NOT NULL REFERENCES discovery_run(id),
    outcome text NOT NULL CHECK (outcome IN ('done','would','undone','held')),
    rule text NOT NULL,
    mark text NOT NULL,
    title text NOT NULL,
    body jsonb NOT NULL CHECK (jsonb_typeof(body)='object'),
    undoes bigint UNIQUE REFERENCES autopilot_change(id),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((outcome='undone') = (undoes IS NOT NULL))
);
CREATE INDEX autopilot_change_latest ON autopilot_change(tenant,provider,connection,id DESC);
