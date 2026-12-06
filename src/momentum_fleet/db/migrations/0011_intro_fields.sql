-- Intro cards as labelled lines (owner request 2026-12-06): name (required), "city, country, age" (optional),
-- main goal, what they hope to get from the group (pick list, comma-separated keys) and an optional open box.
-- Existing intros carry over: name = the chosen channel name, main goal = "what I'm working on",
-- the open box = "about me". The old about / working_on columns stay (kept in sync) for older backups.
ALTER TABLE member_intro ADD COLUMN name      TEXT NOT NULL DEFAULT '';
ALTER TABLE member_intro ADD COLUMN location  TEXT NOT NULL DEFAULT '';
ALTER TABLE member_intro ADD COLUMN main_goal TEXT NOT NULL DEFAULT '';
ALTER TABLE member_intro ADD COLUMN hopes     TEXT NOT NULL DEFAULT '';
ALTER TABLE member_intro ADD COLUMN extra     TEXT NOT NULL DEFAULT '';
UPDATE member_intro SET name = channel_name, main_goal = working_on, extra = about;
