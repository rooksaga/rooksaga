-- development-additive
-- An editor keeps the records without being an administrator. Nobody has this role until a group for access gives it.
ALTER TABLE directory_revision DROP CONSTRAINT directory_revision_role_check,
    ADD CONSTRAINT directory_revision_role_check CHECK (role IN ('guest','reader','reviewer','editor','administrator'));
