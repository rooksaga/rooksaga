-- development-additive
-- A question to the people who look after something. Asked by an agent, or from the list in model/questions.json.
CREATE TABLE question (
    id uuid PRIMARY KEY,
    tenant text NOT NULL,
    item text NOT NULL,
    item_revision bigint NOT NULL,
    keys text[] NOT NULL DEFAULT '{}',
    text text NOT NULL,
    why text NOT NULL,
    asked_by text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX question_item ON question(tenant,item);
-- What became of it. The words of the person stay as they were said. The latest row counts.
CREATE TABLE question_event (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    question uuid NOT NULL REFERENCES question(id),
    action text NOT NULL CHECK (action IN ('answered','suggested','saved','unknown','useless','withdrawn')),
    said text NOT NULL DEFAULT '',
    facts jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(facts)='object'),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX question_event_latest ON question_event(question,id DESC);
