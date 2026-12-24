-- development-additive
-- The automatic backup: where it goes and when, and what went wrong. The password of a share is not here, it lies with the keys of connected apps.
ALTER TABLE rescue_event DROP CONSTRAINT rescue_event_action_check,
    ADD CONSTRAINT rescue_event_action_check CHECK (action IN ('way','key','checked','made','target','failed'));
ALTER TABLE rescue_event DROP CONSTRAINT rescue_event_check,
    ADD CONSTRAINT rescue_event_check CHECK (recipient IS NOT NULL OR action IN ('way','made','target','failed'));
