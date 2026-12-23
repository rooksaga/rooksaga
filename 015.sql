-- development-additive
-- Access of agents. Only a hash of a token is kept. Revoking adds a row, nothing is changed or deleted.
CREATE TABLE agent_token (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    key_hash text NOT NULL UNIQUE,
    agent uuid NOT NULL,
    device text NOT NULL,
    expires_at timestamptz NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE agent_token_end (
    token bigint PRIMARY KEY REFERENCES agent_token(id),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
-- Agents are in groups, and only a group has a role. The latest row counts, per group and per agent.
CREATE TABLE agent_group (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    grp uuid NOT NULL,
    name text NOT NULL,
    profile text NOT NULL CHECK (profile IN ('consult','maintain','operate')),
    -- Name of the matching group at the access provider, or empty.
    external text NOT NULL,
    active boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX agent_group_latest ON agent_group(tenant,grp,id DESC);
-- An agent is in one group at most. Without a group it has no access.
CREATE TABLE agent_member (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    agent uuid NOT NULL,
    grp uuid,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX agent_member_latest ON agent_member(tenant,agent,id DESC);
-- Accounts at the access provider that belong to an agent. The latest row per account counts.
-- Without an agent the account waits for a decision, or was disconnected.
CREATE TABLE agent_account (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    account text NOT NULL,
    name text NOT NULL,
    agent uuid,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX agent_account_latest ON agent_account(tenant,account,id DESC);
-- Who asked what, never the question's text or the answer.
CREATE TABLE agent_call (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    caller text NOT NULL,
    name text NOT NULL,
    way text NOT NULL,
    profile text NOT NULL,
    tool text NOT NULL,
    target text NOT NULL,
    outcome text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX agent_call_recent ON agent_call(tenant,caller,recorded_at DESC);
