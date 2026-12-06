-- Member introductions (owner request 2026-12-06). A new member's first Get Started step: write a short intro
-- and pick a channel name; the bot creates their personal channel, pins the intro card there, posts a copy in
-- the introductions channel and a welcome on main-board. Message ids let the member edit both cards later.

CREATE TABLE member_intro (
    guild_id           INTEGER NOT NULL,
    user_id            INTEGER NOT NULL,
    channel_name       TEXT    NOT NULL DEFAULT '',   -- what the member asked for (the created name may differ)
    about              TEXT    NOT NULL DEFAULT '',
    working_on         TEXT    NOT NULL DEFAULT '',
    card_channel_id    INTEGER,                       -- pinned card in the member's own channel
    card_message_id    INTEGER,
    intro_channel_id   INTEGER,                       -- copy in the introductions channel
    intro_message_id   INTEGER,
    welcome_message_id INTEGER,                       -- welcome post on main-board (posted once)
    created_at         TEXT    NOT NULL,
    updated_at         TEXT    NOT NULL,
    PRIMARY KEY (guild_id, user_id),
    FOREIGN KEY (guild_id, user_id) REFERENCES members(guild_id, user_id) ON DELETE CASCADE
);
