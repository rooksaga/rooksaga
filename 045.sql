-- development-additive
-- What connected tools say about a machine and what stays the same for a while: addresses, ports, names, roles.
-- A new row only when something appears, changes or is no longer seen. How a machine is right now is never kept here.
-- fact_reading: one row each time the tools were read. sources: title of the tool to the number of its records, or null if it did not answer.
CREATE TABLE fact_reading (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    sources jsonb NOT NULL CHECK (jsonb_typeof(sources)='object'),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX fact_reading_latest ON fact_reading(tenant,id DESC);
-- how: the reason why this record belongs to this machine. seen: reported now. unseen: known, but the tool does not see it at the moment.
CREATE TABLE ci_fact (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    item text NOT NULL,
    attribute text NOT NULL,
    value jsonb NOT NULL,
    source text NOT NULL,
    how text NOT NULL,
    state text NOT NULL CHECK (state IN ('seen','unseen','gone')),
    reading bigint NOT NULL REFERENCES fact_reading(id),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ci_fact_latest ON ci_fact(tenant,item,attribute,source,value,id DESC);
