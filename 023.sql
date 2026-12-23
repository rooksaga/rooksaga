-- development-additive
-- What a person decided about a typical service from the starter set. The latest row for a service counts.
CREATE TABLE starter_decision (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    service text NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('added','exists','declined')),
    item text NOT NULL,
    signs jsonb NOT NULL CHECK (jsonb_typeof(signs)='array'),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX starter_decision_latest ON starter_decision(tenant,service,id DESC);
