-- development-additive
-- Immutable tenant-scoped versions. A source sighting and its association
-- have independent histories so correcting a match never rewrites evidence.
CREATE TABLE inventory_revision (
    revision bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('class','place','item','relation','source','link','policy','mapping')),
    ref text NOT NULL,
    body jsonb NOT NULL CHECK (jsonb_typeof(body)='object'),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX inventory_latest ON inventory_revision(tenant,kind,ref,revision DESC);
