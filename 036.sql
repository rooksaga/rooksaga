-- development-additive
-- Where an article came from, and which version of it at the source was taken over. The latest row counts.
CREATE TABLE article_move (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    source text NOT NULL,
    external text NOT NULL,
    article uuid NOT NULL,
    revision integer NOT NULL,
    seen text NOT NULL,
    address text NOT NULL DEFAULT '',
    language text NOT NULL DEFAULT '',
    -- Translations of one text share this.
    together text NOT NULL DEFAULT '',
    old_access text NOT NULL DEFAULT '',
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX article_move_latest ON article_move(tenant,source,external,id DESC);
