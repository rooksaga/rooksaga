-- development-additive
-- What agents propose for the inventory. A proposal changes nothing. A person decides once, and nothing is deleted.
CREATE TABLE proposal (
    id uuid PRIMARY KEY,
    tenant text NOT NULL,
    agent uuid NOT NULL,
    caller text NOT NULL,
    change jsonb NOT NULL CHECK (jsonb_typeof(change)='object'),
    -- Revisions of the records it was made for. If one changed since, it can no longer be accepted.
    base jsonb NOT NULL CHECK (jsonb_typeof(base)='object'),
    reason text NOT NULL,
    evidence text NOT NULL,
    delegation uuid NOT NULL,
    delegation_revision bigint NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX proposal_recent ON proposal(tenant,recorded_at DESC);
CREATE TABLE proposal_end (
    proposal uuid PRIMARY KEY REFERENCES proposal(id),
    outcome text NOT NULL CHECK (outcome IN ('accepted','rejected')),
    reason text NOT NULL,
    -- The inventory revision that accepting made.
    change bigint,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX proposal_end_change ON proposal_end(change);
