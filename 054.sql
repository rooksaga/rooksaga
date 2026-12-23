-- development-additive
-- An assistant that was connected by signing in has a key that nobody sees. client is the address that got the access.
-- asks says that the access provider is asked at each renewal whether the person may still come in.
ALTER TABLE personal_key ADD COLUMN client text, ADD COLUMN asks boolean NOT NULL DEFAULT false;
-- What such an assistant holds: an access for an hour and a renewal. Only hashes. A renewal counts once.
CREATE TABLE personal_token (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    key bigint NOT NULL REFERENCES personal_key(id),
    kind text NOT NULL CHECK (kind IN ('access','renewal')),
    token_hash text NOT NULL UNIQUE,
    client_hash text NOT NULL,
    expires_at timestamptz NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX personal_token_end ON personal_token(expires_at);
CREATE TABLE personal_token_used (
    token bigint PRIMARY KEY REFERENCES personal_token(id) ON DELETE CASCADE,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
