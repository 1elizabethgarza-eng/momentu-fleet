-- Where private notices go (owner request 2026-12-06): reminders, late-check-in notices and other bot DMs.
-- NULL = direct message (default; if DMs are closed the notice goes to the member's goals channel instead),
-- 'channel' = always the member's goals channel.
ALTER TABLE members ADD COLUMN reminder_where TEXT;
