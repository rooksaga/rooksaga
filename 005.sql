-- development-additive
CREATE TABLE knowledge_revision (
    tenant text NOT NULL,
    article uuid NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    title text NOT NULL,
    markdown text NOT NULL,
    status text NOT NULL CHECK (status IN ('draft','published','archived')),
    links jsonb NOT NULL,
    images uuid[] NOT NULL,
    review_on date,
    note text NOT NULL,
    author text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    decision_id bigint REFERENCES decision(id),
    PRIMARY KEY (tenant, article, revision)
);
CREATE INDEX knowledge_public ON knowledge_revision(tenant, article, revision DESC)
    WHERE status <> 'draft';
CREATE TABLE knowledge_image (
    tenant text NOT NULL,
    id uuid NOT NULL,
    mime text NOT NULL CHECK (mime IN ('image/png','image/jpeg','image/webp')),
    content bytea NOT NULL,
    PRIMARY KEY (tenant,id)
);
