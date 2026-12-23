-- development-additive
-- Which application answered under a name, and in which version. The newest row of a name counts, and a failure keeps the answer before it.
CREATE TABLE app_answer (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    name text NOT NULL,
    -- Empty: something answered that is no known application.
    software text NOT NULL,
    version text NOT NULL,
    problem text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX app_answer_name ON app_answer(tenant,name,id DESC);
-- An application on a machine that a person does not want as a CI. The newest row counts.
CREATE TABLE app_choice (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    machine text NOT NULL,
    software text NOT NULL,
    left_out boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX app_choice_machine ON app_choice(tenant,machine,software,id DESC);
