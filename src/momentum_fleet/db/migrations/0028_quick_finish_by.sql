-- 🔴 Finish by (owner 2026-12-28): an optional time for the day's quick goals, in Unix seconds. What's left then shows
-- in red on who-checked-in. NULL = when their day ends, 4 AM.
ALTER TABLE quick_card ADD COLUMN finish_by INTEGER;
