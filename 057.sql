-- development-additive
-- A person says that an unusual connection is right like this, or wants to look at it again. The newest row counts.
CREATE TABLE advice_answer (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    -- A short sign for the rule and the CIs it speaks about. If one of them changes, it is a new question.
    mark text NOT NULL,
    fine boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX advice_answer_mark ON advice_answer(tenant,mark,id DESC);
