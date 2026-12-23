-- development-additive
-- Who may read a library besides the team: 'everyone' with guest access, or groups for an audience. Empty means team only.
ALTER TABLE library_revision ADD COLUMN audience text[] NOT NULL DEFAULT '{}', ADD COLUMN contact text NOT NULL DEFAULT '';
-- An article can be kept from the audience of its library. The latest row counts.
ALTER TABLE library_article ADD COLUMN team_only boolean NOT NULL DEFAULT false;
-- Guests are people or agents that read chosen libraries and nothing else.
ALTER TABLE directory_revision DROP CONSTRAINT directory_revision_role_check,
    ADD CONSTRAINT directory_revision_role_check CHECK (role IN ('guest','reader','reviewer','administrator'));
ALTER TABLE agent_group ADD COLUMN audience text[] NOT NULL DEFAULT '{}', DROP CONSTRAINT agent_group_profile_check,
    ADD CONSTRAINT agent_group_profile_check CHECK (profile IN ('guest','consult','maintain','operate'));
