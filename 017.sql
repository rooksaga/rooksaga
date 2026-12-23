-- development-additive
-- How a person wants to see things. The latest row counts. It changes nothing that is stored elsewhere.
CREATE TABLE person_setting (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    person uuid NOT NULL,
    choices jsonb NOT NULL CHECK (jsonb_typeof(choices)='object'),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX person_setting_latest ON person_setting(tenant,person,id DESC);
