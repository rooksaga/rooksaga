-- development-additive
-- A question that fits no article or item is asked about the library somebody was looking in.
ALTER TABLE feedback DROP CONSTRAINT feedback_target_kind_check;
ALTER TABLE feedback ADD CONSTRAINT feedback_target_kind_check CHECK (target_kind IN ('item','relation','article','class','place','library'));
