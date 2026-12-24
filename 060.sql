-- development-additive
-- Backups of Rooksaga itself: whether they are encrypted, the public half of the recovery key, when a person proved that they have the other half, and what was made.
CREATE TABLE rescue_event (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('way','key','checked','made')),
    recipient TEXT CHECK (recipient ~ '^age1[a-z0-9]{58}$'),
    body JSONB NOT NULL DEFAULT '{}'::jsonb,
    actor TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (recipient IS NOT NULL OR action IN ('way','made'))
);
CREATE INDEX rescue_event_newest ON rescue_event(tenant,action,id DESC);
