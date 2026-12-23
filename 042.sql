-- development-additive
-- What a role of an automation tool installs, said once by a person. Empty means nothing worth recording.
CREATE TABLE role_software (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    role text NOT NULL,
    software text NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX role_software_latest ON role_software(tenant,role,id DESC);
-- What a person decided about one role on one machine. The latest row counts.
CREATE TABLE role_choice (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    role text NOT NULL,
    host text NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('here','not','stays')),
    item text NOT NULL DEFAULT '',
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((outcome='not') = (item=''))
);
CREATE INDEX role_choice_latest ON role_choice(tenant,role,host,id DESC);
