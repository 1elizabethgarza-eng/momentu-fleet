-- A member's optional personal emoji (owner request 2026-12-12): shown before their name on their intro card, at the
-- top left of their check-in card (in place of the ⚓) and next to their name on the Monday leaderboard images.
-- NULL = the default ⚓. Plus admin changes to the list of emojis members can't pick (blocked = 1 adds one to the
-- built-in list, 0 allows one from it).
ALTER TABLE members ADD COLUMN personal_emoji TEXT;

CREATE TABLE blocked_emoji (
    guild_id   INTEGER NOT NULL,
    emoji      TEXT    NOT NULL,
    blocked    INTEGER NOT NULL,
    updated_at TEXT    NOT NULL,
    PRIMARY KEY (guild_id, emoji)
);
