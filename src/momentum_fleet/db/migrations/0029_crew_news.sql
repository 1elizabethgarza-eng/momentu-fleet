-- 📻 Crew News (owner request 2026-12-30): a short spoken show with Monday's results.
-- 1 = the member asked to be left out: their name and words are never in it.
ALTER TABLE members ADD COLUMN crew_news_off INTEGER NOT NULL DEFAULT 0;
-- Letters sent to the voice service per calendar month, so the bot stops itself long before it could cost money.
CREATE TABLE voice_usage (
    month TEXT PRIMARY KEY,          -- 2027-01
    chars INTEGER NOT NULL DEFAULT 0
);
