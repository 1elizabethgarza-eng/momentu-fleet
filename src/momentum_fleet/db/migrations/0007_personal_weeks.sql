-- "Just for me" weeks (owner request 2026-12-06): a member who missed sign-up can still set goals for the rest
-- of the current week. They get a tracker and check-ins, but are left out of challenge results, boards,
-- buddies, reminders and strikes (EnrollmentRepo.for_week skips them unless asked).
ALTER TABLE enrollment ADD COLUMN personal INTEGER NOT NULL DEFAULT 0 CHECK (personal IN (0, 1));
