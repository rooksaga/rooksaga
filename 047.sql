-- development-additive
-- A maintenance window: planned, with a time, a reason and the things it is about. Each change adds a row, the newest one counts.
-- record: the same for all rows of one window, so that something else can refer to it later.
-- Whether it is planned, running or over follows from the clock and is never written.
CREATE TABLE outage_window (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    record uuid NOT NULL,
    revision integer NOT NULL CHECK (revision>0),
    starts timestamptz NOT NULL,
    ends timestamptz NOT NULL,
    why text NOT NULL CHECK (why<>''),
    party text NOT NULL DEFAULT '',
    items text[] NOT NULL CHECK (cardinality(items)>0),
    called_off boolean NOT NULL DEFAULT false,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (ends>starts),
    UNIQUE (tenant,record,revision)
);
