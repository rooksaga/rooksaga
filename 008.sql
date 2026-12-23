-- development-additive
-- Holds only a hash of the key in the browser. A copy of this table cannot sign in.
CREATE TABLE login_session (
    key_hash text PRIMARY KEY CHECK (key_hash ~ '^[0-9a-f]{64}$'),
    tenant text NOT NULL,
    subject text NOT NULL,
    display_name text NOT NULL,
    role text,
    settings text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);
CREATE INDEX login_session_person ON login_session(tenant,subject);
