-- development-additive
-- What somebody is asked to look after: who answers for it, who helps when it fails, who keeps its articles correct, or a whole library.
ALTER TABLE handover ADD COLUMN duty text NOT NULL DEFAULT 'owner' CHECK (duty IN ('owner','support','steward','library'));
-- Who gets the articles of a library for which nobody else is found.
ALTER TABLE library_revision ADD COLUMN steward uuid;
