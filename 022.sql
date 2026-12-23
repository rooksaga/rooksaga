-- development-additive
-- What an application consists of, read from one confirmed list of an automation role. The latest row counts.
CREATE TABLE component_list (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    item text NOT NULL,
    role text NOT NULL,
    list text NOT NULL,
    entries jsonb NOT NULL,
    problem text NOT NULL,
    source text NOT NULL,
    origin text NOT NULL CHECK (origin IN ('person','model')),
    active boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX component_list_latest ON component_list(tenant,item,role,list,id DESC);
