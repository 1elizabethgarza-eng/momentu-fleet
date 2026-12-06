-- Personal reminder time (owner request 2026-12-06): the optional 8 PM "check in today" reminder can be moved or
-- turned off by each member. NULL = default (20:00), 'off' = no optional daily reminder, otherwise 'HH:MM' local.
-- Warnings, removals and deadlines are not affected.
ALTER TABLE members ADD COLUMN reminder_time TEXT;
