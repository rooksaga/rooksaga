-- development-additive
-- Who gives first help and who repairs when nobody was chosen more closely. The latest row is the whole list, read from the top.
-- Without a row, the last line is the group from task_fallback.
CREATE TABLE help_rules (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    rules jsonb NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX help_rules_latest ON help_rules(tenant,id DESC);
