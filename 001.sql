CREATE TABLE IF NOT EXISTS collection (
  tenant TEXT NOT NULL, source TEXT NOT NULL, batch TEXT NOT NULL,
  payload TEXT NOT NULL, received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant, source, batch)
);
CREATE TABLE IF NOT EXISTS sighting (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant TEXT NOT NULL, source TEXT NOT NULL, batch TEXT NOT NULL,
  external_id TEXT NOT NULL, observation JSONB NOT NULL,
  UNIQUE (tenant, source, batch, external_id),
  FOREIGN KEY (tenant, source, batch) REFERENCES collection
);
CREATE TABLE IF NOT EXISTS decision (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  target BIGINT NOT NULL REFERENCES sighting,
  reviewer TEXT NOT NULL, answer TEXT NOT NULL, proposal TEXT NOT NULL,
  question TEXT NOT NULL, confirmed BOOLEAN NOT NULL,
  reviewed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
