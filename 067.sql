-- development-additive
-- Whether a responsibility also gives the right to decide about exactly that. Without a row it does.
CREATE TABLE duty_choice (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    decides boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX duty_choice_latest ON duty_choice(tenant,id DESC);
