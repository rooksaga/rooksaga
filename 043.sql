-- development-additive
-- A suggestion comes from an agent with a record of its own, or from the assistant of one person. Never from both.
ALTER TABLE proposal ALTER COLUMN agent DROP NOT NULL, ALTER COLUMN delegation DROP NOT NULL, ALTER COLUMN delegation_revision DROP NOT NULL,
    ADD COLUMN person text,
    ADD CONSTRAINT proposal_from_one CHECK ((agent IS NULL) <> (person IS NULL)),
    ADD CONSTRAINT proposal_agent_delegated CHECK (agent IS NULL OR delegation IS NOT NULL AND delegation_revision IS NOT NULL);
-- What a group of machine agents may do beyond its role. Nothing at first.
ALTER TABLE agent_group ADD COLUMN rights text[] NOT NULL DEFAULT '{}' CHECK (rights <@ ARRAY['logs']);
-- What the assistant of a person calls itself. Empty for machine agents.
ALTER TABLE agent_call ADD COLUMN program text NOT NULL DEFAULT '';
-- What a person leaves their own assistants. The latest row per account, way and program counts.
-- An empty way and program mean all of them. since is when the connection began, or was renewed.
CREATE TABLE personal_access (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    account text NOT NULL,
    way text NOT NULL CHECK (way IN ('','provider','key')),
    program text NOT NULL,
    state text NOT NULL CHECK (state IN ('suggest','read','off')),
    since timestamptz NOT NULL DEFAULT now(),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX personal_access_latest ON personal_access(tenant,account,way,program,id DESC);
-- Keys that people create for their own assistants. Only a hash is kept. A key gives what its person has at that moment.
CREATE TABLE personal_key (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    key_hash text NOT NULL UNIQUE,
    account text NOT NULL,
    name text NOT NULL,
    program text NOT NULL,
    expires_at timestamptz NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX personal_key_account ON personal_key(tenant,account,id DESC);
CREATE TABLE personal_key_end (
    key bigint PRIMARY KEY REFERENCES personal_key(id),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
