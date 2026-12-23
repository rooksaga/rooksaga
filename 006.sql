-- development-additive
ALTER TABLE knowledge_revision
  ADD COLUMN steward text NOT NULL DEFAULT '',
  ADD COLUMN cadence integer CHECK (cadence BETWEEN 1 AND 3650),
  ADD COLUMN expires date,
  ADD COLUMN approved_by text;

CREATE TABLE directory_revision (
    tenant text NOT NULL,
    id uuid NOT NULL,
    revision integer NOT NULL,
    kind text NOT NULL CHECK (kind IN ('user','group')),
    name text NOT NULL,
    members uuid[] NOT NULL,
    active boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant,id,revision)
);
ALTER TABLE knowledge_revision ADD COLUMN scope uuid;
CREATE TABLE knowledge_scope (
    tenant text NOT NULL,
    id uuid NOT NULL,
    service text NOT NULL,
    offering text NOT NULL,
    revision integer NOT NULL,
    steward uuid,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant,id,revision)
);
