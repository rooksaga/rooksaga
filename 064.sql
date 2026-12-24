-- development-additive
-- An article explains something to people. Rules say to assistants how things are here, before they suggest something.
ALTER TABLE knowledge_revision ADD COLUMN type text NOT NULL DEFAULT 'article' CHECK (type IN ('article','rules'));
-- The rule that a suggestion follows: article, revision and title, as it was given to the assistant.
ALTER TABLE proposal ADD COLUMN rule jsonb CHECK (jsonb_typeof(rule)='object');
