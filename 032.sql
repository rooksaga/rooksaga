-- development-additive
-- "Not relevant": a suggested record this article is not about, and the version of the text that was true for.
CREATE TABLE link_refusal (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    article uuid NOT NULL,
    revision integer NOT NULL,
    kind text NOT NULL CHECK (kind IN ('item','place')),
    ref text NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX link_refusal_article ON link_refusal(tenant,article);
