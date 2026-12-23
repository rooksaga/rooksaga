-- development-additive
-- A public list of makers and models. No body: it was read and had not changed. The newest one with a body counts.
CREATE TABLE device_list (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    body jsonb,
    problem text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX device_list_newest ON device_list(tenant,id DESC);
-- How a model is called that somebody wrote in another way. Empty: none of the list. NULL: the answer was taken back.
CREATE TABLE model_choice (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    maker text NOT NULL,
    said text NOT NULL,
    name text,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX model_choice_said ON model_choice(tenant,maker,said,id DESC);
