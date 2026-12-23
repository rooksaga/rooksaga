-- development-additive
-- Which sign-in account belongs to which user record. Rows are only added, the latest one per account counts.
CREATE TABLE account_link (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    account text NOT NULL,
    name text NOT NULL,
    state text NOT NULL CHECK (state IN ('waiting','linked','unlinked')),
    person uuid,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((state='linked') = (person IS NOT NULL))
);
CREATE INDEX account_link_latest ON account_link(tenant,account,id DESC);
