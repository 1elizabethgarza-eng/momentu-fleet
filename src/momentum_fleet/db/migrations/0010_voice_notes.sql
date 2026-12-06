-- Member voice notes for the weekly podcast (owner request 2026-12-06). One note per member per week; the audio
-- file is stored next to the database (voice_notes/), never in git. 'draft' = uploaded but not yet agreed to share,
-- 'shared' = the member agreed it can be played in that week's episode, 'used' = in a published episode (locked).
-- Withdrawing deletes the row and the file. Deleted with the member's data (/mydata).

CREATE TABLE voice_note (
    id            INTEGER PRIMARY KEY,
    guild_id      INTEGER NOT NULL,
    user_id       INTEGER NOT NULL,
    iso_week      TEXT    NOT NULL,
    file_path     TEXT    NOT NULL,
    filename      TEXT    NOT NULL DEFAULT '',
    content_type  TEXT    NOT NULL DEFAULT '',
    size_bytes    INTEGER NOT NULL DEFAULT 0,
    duration_secs REAL,
    topic         TEXT    NOT NULL DEFAULT '',
    status        TEXT    NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'shared', 'used')),
    consent_at    TEXT,
    created_at    TEXT    NOT NULL,
    updated_at    TEXT    NOT NULL,
    UNIQUE (guild_id, user_id, iso_week),
    FOREIGN KEY (guild_id, user_id) REFERENCES members(guild_id, user_id) ON DELETE CASCADE
);
CREATE INDEX voice_note_week ON voice_note (guild_id, iso_week, status);
