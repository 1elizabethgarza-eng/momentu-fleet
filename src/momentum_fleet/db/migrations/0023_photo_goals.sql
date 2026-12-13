-- Proof members pick which goals need a photo (owner request 2026-12-13). 1 = this goal needs a photo (the default:
-- every goal, as before); 0 = a Proof member unticked it in "📷 Photo goals" on the review step. Honor ignores it.
ALTER TABLE goal_snapshot ADD COLUMN photo INTEGER NOT NULL DEFAULT 1;
