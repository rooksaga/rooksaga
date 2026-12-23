-- development-additive
-- Words an author marked as missing in the inventory. One counts while the published text has it.
CREATE TABLE article_mark (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    article uuid NOT NULL,
    revision integer NOT NULL,
    name text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('service','item','place','unknown')),
    active boolean NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX article_mark_article ON article_mark(tenant,article);
-- What a person decided about a name in articles: another name of a record, or nothing to do.
CREATE TABLE name_choice (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    name text NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('same','ignore','undo')),
    kind text NOT NULL DEFAULT '',
    ref text NOT NULL DEFAULT '',
    seen text NOT NULL DEFAULT '',
    reason text NOT NULL DEFAULT '',
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (outcome<>'same' OR ref<>'')
);
CREATE INDEX name_choice_name ON name_choice(tenant,name);
