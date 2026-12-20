-- ⚡ Crew pings (owner request 2026-12-20): everyone gets the role and is pinged when a crew mate starts or finishes
-- their quick goals; 1 = they turned it off with 🔕, so the bot doesn't give the role back.
ALTER TABLE members ADD COLUMN crew_pings_off INTEGER NOT NULL DEFAULT 0;
