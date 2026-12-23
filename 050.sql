-- development-additive
-- A person can let one of their own assistants save what they accept in a talk.
ALTER TABLE personal_access DROP CONSTRAINT personal_access_state_check,
    ADD CONSTRAINT personal_access_state_check CHECK (state IN ('accept','suggest','read','off'));
