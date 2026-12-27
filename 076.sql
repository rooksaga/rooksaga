-- development-additive
-- What a backup server said last about the copies that it holds. One row for each connection. A failure keeps the answer before it.
CREATE TABLE copy_seen (
    tenant text NOT NULL,
    source text NOT NULL,
    connection text NOT NULL,
    copies jsonb NOT NULL DEFAULT '[]',
    -- When it answered last, and when it was asked last.
    read_at timestamptz,
    asked_at timestamptz NOT NULL,
    problem text NOT NULL DEFAULT '',
    PRIMARY KEY (tenant,source,connection)
);
-- Which CI a copy belongs to, said by a person. Without a copy it is the server itself. An empty CI: none of ours. The newest row counts.
CREATE TABLE copy_choice (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    source text NOT NULL,
    connection text NOT NULL,
    copy text NOT NULL,
    item text NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX copy_choice_newest ON copy_choice(tenant,source,connection,copy,id DESC);
