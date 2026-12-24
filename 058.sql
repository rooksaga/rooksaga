-- development-additive
-- What a person answered on a card under My tasks, so that it can be taken back. A row that takes another one back names it.
CREATE TABLE task_answer (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    card text NOT NULL,
    mark text NOT NULL,
    answer text NOT NULL CHECK (answer IN ('accept','no','undone')),
    said text NOT NULL,
    body jsonb NOT NULL CHECK (jsonb_typeof(body)='object'),
    undoes bigint UNIQUE REFERENCES task_answer(id),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((answer='undone') = (undoes IS NOT NULL))
);
CREATE INDEX task_answer_card ON task_answer(tenant,card,id DESC);
