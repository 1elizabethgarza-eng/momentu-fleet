-- Quick-goals day-end result (owner request 2026-12-09): when a member's day ends with goals left, the bot posts
-- "🎯 Name · 3/5 quick goals · 60%" once. summary_at marks that it was posted.
ALTER TABLE quick_card ADD COLUMN summary_at TEXT;
