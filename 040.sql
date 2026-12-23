-- development-additive
-- Two machines with almost the same name, one of them switched off. A person said that both are needed, so nobody asks again.
CREATE TABLE kept_apart (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    old text NOT NULL,
    new text NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (old<>new)
);
CREATE INDEX kept_apart_pair ON kept_apart(tenant,old,new);
