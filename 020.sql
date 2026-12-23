-- development-additive
-- Things we own and contracts we pay for. They are not inventory items. The latest revision counts, nothing is deleted.
CREATE TABLE owned_revision (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    record uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('asset','contract')),
    revision integer NOT NULL CHECK (revision>0),
    body jsonb NOT NULL CHECK (jsonb_typeof(body)='object'),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant,record,revision)
);
-- Which item a device is used for, from a day on. Without an item its use ended that day.
CREATE TABLE asset_use (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    asset uuid NOT NULL,
    item text,
    since date NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX asset_use_latest ON asset_use(tenant,asset,id DESC);
