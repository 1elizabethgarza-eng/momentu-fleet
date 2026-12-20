-- Optional interests on the intro (owner request 2026-12-20): up to 5 keys from domain.intros.INTERESTS, which are the
-- tags of the introductions forum, and a free line of things they love.
ALTER TABLE member_intro ADD COLUMN interests TEXT NOT NULL DEFAULT '';
ALTER TABLE member_intro ADD COLUMN loves     TEXT NOT NULL DEFAULT '';
