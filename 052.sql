-- development-additive
-- Where a public name led when it was last asked about. The newest row of a name counts, and a failure keeps the answer before it.
CREATE TABLE name_answer (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    name text NOT NULL,
    body jsonb NOT NULL,
    problem text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX name_answer_name ON name_answer(tenant,name,id DESC);
