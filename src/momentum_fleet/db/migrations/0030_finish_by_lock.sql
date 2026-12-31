-- 🔴 Finish by stays once it's picked (owner 2026-12-30). When it was picked, Unix seconds: a typo can be fixed for a
-- few minutes. Empty = picked before this update: already locked.
ALTER TABLE quick_card ADD COLUMN finish_set_at INTEGER;
