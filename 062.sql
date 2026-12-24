-- development-additive
-- An assistant pointed out that two CIs may be the same. Only a hint: a person looks at both and decides.
CREATE TABLE same_hint (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    one text NOT NULL,
    other text NOT NULL,
    reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 300),
    program text NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (one<other)
);
CREATE UNIQUE INDEX same_hint_pair ON same_hint(tenant,one,other);
