-- A picture members can use only in this server (owner request 2026-12-20): shown on their goals card, check-ins,
-- intro and review instead of their Discord picture. The image is the avatar of the check-in webhook in their own
-- channel; this is its address. NULL = their Discord picture.
ALTER TABLE members ADD COLUMN picture_url TEXT;
