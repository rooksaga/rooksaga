-- development-additive
-- A monitoring tool raised an alert while something was meant to rest. Only that is kept, once, not the alert and not the state. The newest row counts.
CREATE TABLE alert_gap (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    provider text NOT NULL,
    connection text NOT NULL,
    item text NOT NULL,
    state text NOT NULL CHECK (state IN ('open','fits','declined')),
    along text[] NOT NULL DEFAULT '{}',
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX alert_gap_item ON alert_gap(tenant,provider,connection,item,id DESC);
