-- development-additive
-- One row per model call. Never prompts, answers, keys or provider payloads.
-- A later correction of a call is a new row with the same request_id and a higher revision.
CREATE TABLE model_usage (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    request_id uuid NOT NULL,
    revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
    occurred_at timestamptz NOT NULL DEFAULT now(),
    actor text NOT NULL,
    feature text NOT NULL,
    integration text,
    provider text NOT NULL,
    model text NOT NULL,
    provider_request_id text,
    status text NOT NULL CHECK (status IN ('succeeded','failed','timed_out','budget_refused')),
    input_tokens bigint CHECK (input_tokens >= 0),
    output_tokens bigint CHECK (output_tokens >= 0),
    currency text CHECK (currency ~ '^[A-Z]{3}$'),
    charge numeric CHECK (charge >= 0 AND charge < 1000000000),
    charge_state text NOT NULL CHECK (charge_state IN ('confirmed','estimated','unknown')),
    price_version text,
    UNIQUE (tenant, request_id, revision),
    CHECK ((charge_state = 'unknown') = (charge IS NULL)),
    CHECK ((charge IS NULL) = (currency IS NULL)),
    CHECK ((charge_state = 'estimated') = (price_version IS NOT NULL))
);
-- The same provider request is only counted once.
CREATE UNIQUE INDEX model_usage_event ON model_usage(tenant, provider, provider_request_id) WHERE revision = 1;
CREATE INDEX model_usage_time ON model_usage(tenant, occurred_at);
