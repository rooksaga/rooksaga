-- development-additive
-- What people sign in to, as an access provider lists it: names and web addresses only. A row is added when something changed.
CREATE TABLE signin_reading (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    source text NOT NULL,
    connection text NOT NULL,
    -- The web address at which people sign in.
    door text NOT NULL,
    apps jsonb NOT NULL,
    problem text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX signin_reading_source ON signin_reading(tenant,source,connection,id DESC);
