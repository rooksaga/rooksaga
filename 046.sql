-- development-additive
-- A computer says what it is. Each token belongs to one item and can do nothing else than report for it. Only its fingerprint is kept.
CREATE TABLE report_token (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    item text NOT NULL,
    key_hash text NOT NULL UNIQUE,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE report_token_end (
    token bigint PRIMARY KEY REFERENCES report_token(id),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
-- token: null if a person pasted the report. A report without news is written at most once a day.
CREATE TABLE own_report (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    item text NOT NULL,
    token bigint REFERENCES report_token(id),
    actor text NOT NULL,
    body jsonb NOT NULL CHECK (jsonb_typeof(body)='object'),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX own_report_latest ON own_report(tenant,item,id DESC);
