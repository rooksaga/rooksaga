-- development-additive
-- An organization's own version of a lesson that comes with OpenMuninn. The original is never copied or changed.
CREATE TABLE lesson_revision (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    lesson text NOT NULL,
    revision integer NOT NULL CHECK (revision>0),
    -- Off means that the original is used again.
    active boolean NOT NULL,
    title text NOT NULL DEFAULT '',
    intro text NOT NULL DEFAULT '',
    sections jsonb NOT NULL DEFAULT '[]',
    -- Which original the person saw. If an update changes it, the editors compare both.
    original text NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant,lesson,revision)
);
