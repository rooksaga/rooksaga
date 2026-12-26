-- development-additive
-- An administrator can choose the account of a person before the first sign-in. The first sign-in adds a row without this mark.
ALTER TABLE account_link ADD COLUMN chosen boolean NOT NULL DEFAULT false;
-- Accounts that an access provider lists: key, display name and whether the account is on. Only the last answer is kept.
CREATE TABLE known_account (
    tenant text NOT NULL,
    source text NOT NULL,
    connection text NOT NULL,
    -- The web address at which people sign in.
    door text NOT NULL,
    people jsonb NOT NULL,
    problem text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant,source,connection)
);
