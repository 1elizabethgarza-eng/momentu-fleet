-- Strict mode (owner request 2026-12-04): a member can opt in per week; one missed required check-in
-- ends that week's challenge instead of three in a row.
ALTER TABLE enrollment ADD COLUMN strict INTEGER NOT NULL DEFAULT 0 CHECK (strict IN (0, 1));
