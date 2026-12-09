-- A member's optional quote for the week (owner request 2026-12-09): asked once a week on the goals review step,
-- shown on the goals card's badge next to their picture, for everyone who visits the channel.
CREATE TABLE week_quote (
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    iso_week   TEXT    NOT NULL,
    quote      TEXT    NOT NULL,
    updated_at TEXT    NOT NULL,
    PRIMARY KEY (guild_id, user_id, iso_week)
);
