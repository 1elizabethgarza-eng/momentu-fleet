-- Phase 3: exemptions (approved pause exceptions, outage grace), outage records, render state for debounced edits.

CREATE TABLE exempt_date (
    enrollment_id INTEGER NOT NULL REFERENCES enrollment(id) ON DELETE CASCADE,
    local_date    TEXT    NOT NULL,
    reason        TEXT    NOT NULL CHECK (reason IN ('pause', 'outage', 'admin')),
    created_at    TEXT    NOT NULL,
    PRIMARY KEY (enrollment_id, local_date)
);

-- A gap in the heartbeat longer than the threshold. Deadlines inside it are held until an admin reviews them.
CREATE TABLE outage (
    id          INTEGER PRIMARY KEY,
    started_at  TEXT    NOT NULL,
    ended_at    TEXT    NOT NULL,
    reviewed    INTEGER NOT NULL DEFAULT 0,
    decision    TEXT,                      -- 'normal' | 'grace'
    reviewed_by INTEGER,
    reviewed_at TEXT
);

-- Last rendered content hash of an edit-in-place message (status board, leaderboard) for debounced edits.
CREATE TABLE render_state (
    guild_id     INTEGER NOT NULL,
    kind         TEXT    NOT NULL,
    scope_key    TEXT    NOT NULL,
    content_hash TEXT    NOT NULL,
    rendered_at  TEXT    NOT NULL,
    PRIMARY KEY (guild_id, kind, scope_key)
);
