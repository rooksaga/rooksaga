-- development-additive
-- How something is copied, and where to. The latest revision of a record counts.
CREATE TABLE backup_revision (
    tenant text NOT NULL,
    record uuid NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    body jsonb NOT NULL CHECK (jsonb_typeof(body)='object'),
    reason text NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant,record,revision)
);
-- Somebody tried to bring a copy back. A plan alone proves nothing.
CREATE TABLE backup_proof (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    record uuid NOT NULL,
    item text NOT NULL,
    tested_on date NOT NULL,
    worked boolean NOT NULL,
    minutes integer CHECK (minutes >= 0),
    note text NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX backup_proof_record ON backup_proof(tenant,record,id DESC);
