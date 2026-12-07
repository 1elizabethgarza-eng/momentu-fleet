-- Final-warning time (owner request 2026-12-07): on a day when one more missed check-in would remove the member from
-- the challenge, they get a short last-chance notice in their goals channel at this time instead of the daily
-- reminder. NULL = default (18:00), otherwise 'HH:00' local. It can't be turned off.
ALTER TABLE members ADD COLUMN warning_time TEXT;
