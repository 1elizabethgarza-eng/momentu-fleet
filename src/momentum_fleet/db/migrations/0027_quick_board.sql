-- Shared quick-goals card (owner request 2026-12-20): up to 6 members on one card, one progress bar each. Each
-- member's goals stay in quick_card. sprint_json: {"minutes", "end", "by", "in": [user ids], "running", "wait": [ids]}.
CREATE TABLE quick_board (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    local_date TEXT NOT NULL,
    channel_id INTEGER NOT NULL,
    message_id INTEGER,
    line TEXT NOT NULL DEFAULT '',          -- "Liz joined", shown above the card for a few minutes
    posted_at TEXT,
    sprint_json TEXT NOT NULL DEFAULT '',
    render_state TEXT NOT NULL DEFAULT '',  -- what the message shows now, so unchanged cards aren't edited
    closed_at TEXT,
    summary TEXT NOT NULL DEFAULT '',       -- the one line left when everyone is done
    buttons INTEGER NOT NULL DEFAULT 0,     -- 1 = the closed line still carries the Add a goal buttons
    created_at TEXT NOT NULL
);
ALTER TABLE quick_card ADD COLUMN board_id INTEGER;
ALTER TABLE quick_card ADD COLUMN active_at TEXT;                       -- last time they touched it (quiet = faded)
ALTER TABLE quick_card ADD COLUMN dropped INTEGER NOT NULL DEFAULT 0;   -- their day ended unfinished: off the card
ALTER TABLE quick_card ADD COLUMN carried INTEGER NOT NULL DEFAULT 0;   -- yesterday's goals were brought back
ALTER TABLE quick_card ADD COLUMN pinged INTEGER NOT NULL DEFAULT 0;    -- the crew was pinged for them today
CREATE INDEX quick_card_board ON quick_card (board_id);
