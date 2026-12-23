-- development-additive
-- The part of a message that says how something is. It proves that somebody said so, not that it is true.
-- The latest row of a message counts, and one without words takes it back.
CREATE TABLE feedback_statement (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    feedback uuid NOT NULL REFERENCES feedback(id),
    item text NOT NULL DEFAULT '',
    words text NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((words='') = (item=''))
);
CREATE INDEX feedback_statement_latest ON feedback_statement(feedback,id DESC);
