-- A decision describes one pair of source records, never a destructive merge.
CREATE TABLE IF NOT EXISTS identity_review (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant TEXT NOT NULL,
  source_a TEXT NOT NULL,
  source_b TEXT NOT NULL,
  external_id TEXT NOT NULL,
  evidence_a BIGINT NOT NULL REFERENCES sighting,
  evidence_b BIGINT NOT NULL REFERENCES sighting,
  previous_id BIGINT NOT NULL DEFAULT 0,
  outcome TEXT NOT NULL CHECK (outcome IN ('link','separate','undo')),
  reviewer TEXT NOT NULL,
  reviewed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (source_a COLLATE "C" < source_b COLLATE "C"),
  UNIQUE (tenant, source_a, source_b, external_id, previous_id)
);
