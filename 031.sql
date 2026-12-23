-- development-additive
-- "Not me": somebody passes on a task or the care for something. It belongs to the other one only after a yes.
CREATE TABLE handover (
    id uuid PRIMARY KEY,
    tenant text NOT NULL,
    task text NOT NULL DEFAULT '',
    version text NOT NULL DEFAULT '',
    items text[] NOT NULL DEFAULT '{}',
    -- Without a party the person only said that it is not theirs.
    party uuid,
    person uuid,
    note text NOT NULL DEFAULT '',
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (task<>'' OR cardinality(items)>0 AND party IS NOT NULL)
);
CREATE INDEX handover_tenant ON handover(tenant,recorded_at);
CREATE TABLE handover_event (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    handover uuid NOT NULL REFERENCES handover(id),
    answer text NOT NULL CHECK (answer IN ('yes','no','withdrawn')),
    note text NOT NULL DEFAULT '',
    person uuid,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX handover_once ON handover_event(handover);
