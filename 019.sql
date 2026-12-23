-- development-additive
-- Ideas, problems, questions and thanks about a record. Feedback changes no record. Each stage is a new row.
CREATE TABLE feedback (
    id uuid PRIMARY KEY,
    tenant text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('idea','problem','question','thanks')),
    target_kind text NOT NULL CHECK (target_kind IN ('item','relation','article','class','place')),
    target text NOT NULL,
    -- What the person saw. The record may have changed since.
    target_revision bigint NOT NULL,
    text text NOT NULL,
    sender text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX feedback_recent ON feedback(tenant,recorded_at DESC);
CREATE TABLE feedback_stage (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    feedback uuid NOT NULL REFERENCES feedback(id),
    stage text NOT NULL CHECK (stage IN ('acknowledged','needs info','planned','applied','declined','duplicate')),
    said text NOT NULL,
    same_as uuid REFERENCES feedback(id),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((stage='duplicate') = (same_as IS NOT NULL))
);
CREATE INDEX feedback_stage_latest ON feedback_stage(feedback,id DESC);
