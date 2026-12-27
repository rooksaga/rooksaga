-- development-additive
-- The last backup runs of a tool: what was copied, and what failed for which reason. One row for each connection.
CREATE TABLE copy_run_seen (
    tenant text NOT NULL,
    source text NOT NULL,
    connection text NOT NULL,
    runs jsonb NOT NULL DEFAULT '[]',
    read_at timestamptz,
    asked_at timestamptz NOT NULL,
    problem text NOT NULL DEFAULT '',
    PRIMARY KEY (tenant,source,connection)
);
