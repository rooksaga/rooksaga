-- Keep administrative history separate from collected evidence.
CREATE TABLE integration_event (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant TEXT NOT NULL,
    app_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    installed BOOLEAN NOT NULL,
    enabled BOOLEAN NOT NULL CHECK (NOT enabled OR installed),
    settings JSONB NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX integration_latest ON integration_event (tenant, app_id, id DESC);
