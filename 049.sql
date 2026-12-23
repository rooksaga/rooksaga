-- development-additive
-- "This is no component": a place in a host, such as a slot or a port, that a person does not want to be asked about. The newest row counts.
CREATE TABLE part_choice (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    place text NOT NULL,
    left_out boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX part_choice_place ON part_choice(tenant,place,id DESC);
