-- development-additive
-- What a tool said last about its backup jobs. One row for each connection. A failure keeps the answer before it.
CREATE TABLE copy_job_seen (
    tenant text NOT NULL,
    source text NOT NULL,
    connection text NOT NULL,
    jobs jsonb NOT NULL DEFAULT '[]',
    read_at timestamptz,
    asked_at timestamptz NOT NULL,
    problem text NOT NULL DEFAULT '',
    PRIMARY KEY (tenant,source,connection)
);
