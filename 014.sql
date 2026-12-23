-- development-additive
-- What people did with a task: Later, taken, handed back, or checked. Tasks themselves are derived and never stored.
CREATE TABLE task_event (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    task text NOT NULL,
    version text NOT NULL,
    action text NOT NULL CHECK (action IN ('later','take','release','agree')),
    until date,
    person uuid NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((action='later') = (until IS NOT NULL))
);
CREATE INDEX task_event_latest ON task_event(tenant,task,id DESC);
-- The group that gets tasks nobody else gets. The latest row counts. Without a group, administrators get them.
CREATE TABLE task_fallback (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    party uuid,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX task_fallback_latest ON task_fallback(tenant,id DESC);
