-- development-additive
-- Who has one of the paid places of a contract. The latest row per line and person or item counts.
CREATE TABLE seat (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    contract uuid NOT NULL,
    line text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('party','item')),
    ref text NOT NULL,
    active boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX seat_latest ON seat(tenant,contract,line,kind,ref,id DESC);
-- What somebody read at the provider: places in use, or what is left of a prepaid balance in cents.
CREATE TABLE contract_reading (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    contract uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('used','balance')),
    line text NOT NULL DEFAULT '',
    value bigint NOT NULL CHECK (value >= 0),
    read_on date NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX contract_reading_latest ON contract_reading(tenant,contract,kind,line,read_on DESC,id DESC);
