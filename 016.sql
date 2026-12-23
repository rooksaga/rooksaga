-- development-additive
-- What a group is for. Only a group for access has a role, and its members come from the access provider.
ALTER TABLE directory_revision
    ADD COLUMN purposes text[] NOT NULL DEFAULT '{}',
    ADD COLUMN level smallint CHECK (level BETWEEN 1 AND 3),
    ADD COLUMN role text CHECK (role IN ('reader','reviewer','administrator')),
    ADD COLUMN external text NOT NULL DEFAULT '';
-- The role an account got at its latest sign-in, and why. A row is added only when this changes.
CREATE TABLE account_role (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    account text NOT NULL,
    name text NOT NULL,
    role text NOT NULL,
    -- The role from the sign-in app's own group fields, or null.
    base text,
    groups uuid[] NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX account_role_latest ON account_role(tenant,account,id DESC);
