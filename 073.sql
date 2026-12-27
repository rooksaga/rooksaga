-- development-additive
-- Whom the applications of a sign-in let in, as an access provider lists it. Groups by name, people only as a number. Only the last answer is kept.
CREATE TABLE signin_group (
    tenant text NOT NULL,
    source text NOT NULL,
    connection text NOT NULL,
    -- The web address at which people sign in.
    door text NOT NULL,
    apps jsonb NOT NULL,
    problem text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant,source,connection)
);
-- Who may use a service, as a person wrote it down. The latest row of a service counts. Without groups and without everybody it was taken back.
CREATE TABLE may_use (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    item text NOT NULL,
    everyone boolean NOT NULL,
    parties uuid[] NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (NOT everyone OR parties = '{}')
);
CREATE INDEX may_use_latest ON may_use(tenant,item,id DESC);
