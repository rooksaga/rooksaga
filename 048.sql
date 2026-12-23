-- development-additive
-- An outage whose end nobody knows yet runs until somebody ends it. Until then "ends" is the day to look again.
ALTER TABLE outage_window ADD COLUMN open_end boolean NOT NULL DEFAULT false;
