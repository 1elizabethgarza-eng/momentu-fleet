-- Member's own color for the done squares on their goals card (owner request 2026-12-09). NULL = the week's color,
-- which always stays on the card's side bar.
ALTER TABLE members ADD COLUMN card_color TEXT;
