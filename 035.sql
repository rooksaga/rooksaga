-- development-additive
-- What a public list says about software, with the time it was read. The last answer stays if the list cannot be reached.
CREATE TABLE software_answer (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    product text NOT NULL,
    body jsonb NOT NULL,
    problem text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX software_answer_product ON software_answer(tenant,product,id DESC);
-- Which entry of the list a name means here. Empty: none of them.
CREATE TABLE software_match (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    software text NOT NULL,
    product text NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX software_match_name ON software_match(tenant,software,id DESC);
