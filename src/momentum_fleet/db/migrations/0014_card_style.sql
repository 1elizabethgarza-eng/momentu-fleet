-- Goals card style (owner request 2026-12-07): NULL = squares (default), 'numbers' = numbers only (no daily squares,
-- weekday row or legend). Each member switches it with a button on their own card.
ALTER TABLE members ADD COLUMN card_style TEXT;
