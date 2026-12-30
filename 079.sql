-- development-additive
-- Where some of several CIs are enough, said by a person. Each row is one state of a group, and the latest one counts.
-- An older version does not know the table and takes every member as needed, which is the safer mistake.
CREATE TABLE redundancy (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    record uuid NOT NULL,
    revision integer NOT NULL CHECK (revision>0),
    -- The CI that needs them, and those that do the same work for it.
    subject text NOT NULL,
    members text[] NOT NULL CHECK (cardinality(members)>1),
    enough integer NOT NULL CHECK (enough>0 AND enough<cardinality(members)),
    -- Whether another one takes over without a person. The article says how a person does it.
    by_itself boolean NOT NULL,
    article uuid,
    -- The day on which somebody saw it work.
    tried date,
    ended boolean NOT NULL DEFAULT false,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant,record,revision)
);
