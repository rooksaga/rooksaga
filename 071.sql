-- development-additive
-- What somebody reported, in their words. A row is never changed. Where it stands follows from its steps.
CREATE TABLE incident (
    id uuid PRIMARY KEY,
    tenant text NOT NULL,
    said text NOT NULL,
    -- Empty: the person does not know which service it is.
    service text NOT NULL,
    -- False: an assistant named the service, and no person confirmed it yet.
    sure boolean NOT NULL,
    -- The time that the person said. What a tool measured stands in the step "seen".
    since timestamptz NOT NULL,
    reporter text NOT NULL,
    via text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX incident_latest ON incident(tenant,recorded_at DESC);
CREATE TABLE incident_step (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    incident uuid NOT NULL REFERENCES incident(id),
    kind text NOT NULL,
    said text NOT NULL DEFAULT '',
    more jsonb NOT NULL DEFAULT '{}',
    actor text NOT NULL,
    via text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX incident_step_of ON incident_step(incident,id);
