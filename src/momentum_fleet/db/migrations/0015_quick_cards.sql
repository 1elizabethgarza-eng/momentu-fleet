-- Quick-goals cards (owner request 2026-12-08): one card per member per local day in quick-goals, holding up to 20
-- goals as JSON ([{"id": 1, "what": "...", "due": 1796750281 or null, "done": false}, ...]). Finished cards stay;
-- unfinished ones are deleted after 3 days (deleted_at set).
CREATE TABLE quick_card (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    local_date TEXT NOT NULL,
    name TEXT NOT NULL,
    goals_json TEXT NOT NULL DEFAULT '[]',
    channel_id INTEGER,
    message_id INTEGER,
    finished_at TEXT,
    deleted_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (guild_id, user_id, local_date)
);
CREATE INDEX quick_card_user ON quick_card (guild_id, user_id, local_date);
