-- development-additive
-- How long does a model still get updates? One question per maker and model, however many devices there are.
CREATE TABLE lookup (
    id uuid PRIMARY KEY,
    tenant text NOT NULL,
    maker text NOT NULL,
    model text NOT NULL,
    asked_by text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX lookup_tenant ON lookup(tenant,recorded_at DESC);
-- What was found and what a person decided. The latest row counts.
CREATE TABLE lookup_event (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lookup uuid NOT NULL REFERENCES lookup(id),
    action text NOT NULL CHECK (action IN ('found','confirmed','rejected','withdrawn')),
    body jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(body)='object'),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX lookup_event_latest ON lookup_event(lookup,id DESC);
-- Web addresses that people know as those of a maker. The latest row per maker and address counts.
CREATE TABLE maker_site (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    maker text NOT NULL,
    host text NOT NULL,
    active boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX maker_site_latest ON maker_site(tenant,maker,host,id DESC);
