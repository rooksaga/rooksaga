-- development-additive
-- Accounts that live here, for an installation without an access provider. Of a password only a slow checksum is kept.
CREATE TABLE local_account (
    tenant text NOT NULL,
    account text NOT NULL,
    name text NOT NULL,
    password text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    changed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant,account)
);
