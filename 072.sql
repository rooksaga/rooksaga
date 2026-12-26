-- development-additive
-- What a provider says about an account that somebody pays for. A row is added when something changed. The same answer only moves checked_at.
CREATE TABLE provider_reading (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    source text NOT NULL,
    connection text NOT NULL,
    -- A checksum, so that numbers of another account under the same short name are never mixed up.
    account text NOT NULL,
    part text NOT NULL CHECK (part IN ('plan','domains')),
    body jsonb NOT NULL,
    problem text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now(),
    checked_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX provider_reading_latest ON provider_reading(tenant,source,connection,account,part,id DESC);
-- Which contract pays for the account, said by a person. The latest row counts, and none means that it was taken back.
CREATE TABLE provider_contract (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    source text NOT NULL,
    connection text NOT NULL,
    account text NOT NULL,
    contract uuid,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX provider_contract_latest ON provider_contract(tenant,source,connection,account,id DESC);
