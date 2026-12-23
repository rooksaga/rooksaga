-- development-additive
-- Collections of articles. An article is in one library, the first one without a row. The latest row counts.
CREATE TABLE library_revision (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    library uuid NOT NULL,
    revision integer NOT NULL CHECK (revision>0),
    name text NOT NULL,
    description text NOT NULL,
    active boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant,library,revision)
);
CREATE TABLE library_article (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    article uuid NOT NULL,
    library uuid NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX library_article_latest ON library_article(tenant,article,id DESC);
