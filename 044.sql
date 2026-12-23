-- development-additive
-- One question can cover several things. It stays open until each of them has an answer.
-- about: what it was asked from, such as an item or a connection, with the revision of that time. scope: the items it needs an answer for.
ALTER TABLE question ADD COLUMN about jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(about)='array'), ADD COLUMN scope text[] NOT NULL DEFAULT '{}';
ALTER TABLE question_event DROP CONSTRAINT question_event_action_check;
ALTER TABLE question_event ADD CONSTRAINT question_event_action_check
    CHECK (action IN ('answered','suggested','saved','unknown','useless','withdrawn','draft','paused','passed','reopened','settled'));
-- covers: what of the scope this turn is about. base: the revisions it was said for. via: the assistant that wrote it down, if one did.
-- party: whom it was passed to. request: the same request twice counts once. A draft is seen by its writer only.
ALTER TABLE question_event ADD COLUMN covers text[] NOT NULL DEFAULT '{}', ADD COLUMN base jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(base)='object'),
    ADD COLUMN via text NOT NULL DEFAULT '', ADD COLUMN party uuid, ADD COLUMN until date, ADD COLUMN request uuid;
CREATE UNIQUE INDEX question_event_request ON question_event(question,request) WHERE request IS NOT NULL;
