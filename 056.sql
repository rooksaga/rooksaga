-- development-additive
-- Which containers a log collector heard on which machine, by name only. One row for each look. A failure keeps what was known.
CREATE TABLE container_reading (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    source text NOT NULL,
    -- Name of the machine to the names of its containers. All of them wrote something in the day before heard_at.
    heard jsonb NOT NULL,
    heard_at timestamptz NOT NULL,
    problem text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX container_reading_source ON container_reading(tenant,source,id DESC);
-- A person says that containers with a similar name are applications of their own, or one after all. The newest row counts.
CREATE TABLE container_split (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    machine text NOT NULL,
    word text NOT NULL,
    apart boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX container_split_machine ON container_split(tenant,machine,word,id DESC);
