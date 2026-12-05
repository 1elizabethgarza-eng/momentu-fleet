-- Accountability buddies (owner request 2026-12-05, docs/ACCOUNTABILITY_BUDDY_PLAN.md).
-- Every Monday after registration closes, this week's members are paired (a group of three when the
-- count is odd). Strict members are paired together first.

ALTER TABLE guild_config ADD COLUMN buddies_enabled INTEGER NOT NULL DEFAULT 1 CHECK (buddies_enabled IN (0, 1));

-- Per-member buddy settings. The big why carries over week to week until the member changes it.
CREATE TABLE buddy_profile (
    guild_id    INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    opted_out   INTEGER NOT NULL DEFAULT 0 CHECK (opted_out IN (0, 1)),
    delivery    TEXT    NOT NULL DEFAULT 'channel' CHECK (delivery IN ('channel', 'dm')),
    dm_blocked  INTEGER NOT NULL DEFAULT 0 CHECK (dm_blocked IN (0, 1)),   -- last DM attempt failed
    big_why     TEXT    NOT NULL DEFAULT '',
    updated_at  TEXT    NOT NULL,
    PRIMARY KEY (guild_id, user_id),
    FOREIGN KEY (guild_id, user_id) REFERENCES members(guild_id, user_id) ON DELETE CASCADE
);

-- One row per (guild, week) once pairing has run, so it runs exactly once even across restarts.
CREATE TABLE buddy_week (
    guild_id  INTEGER NOT NULL,
    iso_week  TEXT    NOT NULL,
    paired_at TEXT    NOT NULL,
    PRIMARY KEY (guild_id, iso_week)
);

CREATE TABLE buddy_group (
    id         INTEGER PRIMARY KEY,
    guild_id   INTEGER NOT NULL,
    iso_week   TEXT    NOT NULL,
    strict     INTEGER NOT NULL DEFAULT 0 CHECK (strict IN (0, 1)),
    created_at TEXT    NOT NULL
);
CREATE INDEX ix_buddy_group_week ON buddy_group(guild_id, iso_week);

-- A member's place this week. Moving a member changes group_id; leaving sets status = 'removed'.
CREATE TABLE buddy_member (
    guild_id   INTEGER NOT NULL,
    iso_week   TEXT    NOT NULL,
    user_id    INTEGER NOT NULL,
    group_id   INTEGER NOT NULL REFERENCES buddy_group(id) ON DELETE CASCADE,
    first_group_id INTEGER NOT NULL,            -- the Monday group (kept for "no same partner 3 weeks" history)
    status     TEXT    NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'removed')),
    reason     TEXT    NOT NULL DEFAULT '',     -- why removed or moved: strict_miss, withdrawn, admin, ...
    moved      INTEGER NOT NULL DEFAULT 0,      -- 1 if placed by a mid-week change (not Monday pairing)
    updated_at TEXT    NOT NULL,
    PRIMARY KEY (guild_id, iso_week, user_id)
);
CREATE INDEX ix_buddy_member_group ON buddy_member(group_id);

-- "Don't pair these two again" (set by an admin after a report). user_a < user_b.
CREATE TABLE buddy_block (
    guild_id   INTEGER NOT NULL,
    user_a     INTEGER NOT NULL,
    user_b     INTEGER NOT NULL,
    created_by INTEGER NOT NULL,
    created_at TEXT    NOT NULL,
    PRIMARY KEY (guild_id, user_a, user_b),
    CHECK (user_a < user_b)
);

-- Private "Report / ask for a swap". Only admins see these; the buddy is never told.
CREATE TABLE buddy_report (
    id          INTEGER PRIMARY KEY,
    guild_id    INTEGER NOT NULL,
    iso_week    TEXT    NOT NULL,
    reporter_id INTEGER NOT NULL,
    buddy_ids   TEXT    NOT NULL,               -- comma-separated user ids at the time of the report
    note        TEXT    NOT NULL DEFAULT '',
    status      TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'handled')),
    handled_by  INTEGER,
    created_at  TEXT    NOT NULL
);
CREATE INDEX ix_buddy_report_status ON buddy_report(guild_id, status);
