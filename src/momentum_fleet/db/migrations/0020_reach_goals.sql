-- Reach-a-number goals (owner request 2026-12-09, docs/REACH_GOALS_PLAN.md): get a measurement from a start value to a
-- target (weight down to 150 lb, a 5 km run down to 25:00, push-ups up to 50), logged on chosen days, with an optional
-- deadline. The weekly card carries a habit with the same lineage_key: logging the number on a chosen day counts as done.
CREATE TABLE reach_goal (
    id           INTEGER PRIMARY KEY,
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    lineage_key  TEXT    NOT NULL UNIQUE,
    title        TEXT    NOT NULL,
    emoji        TEXT    NOT NULL DEFAULT '',
    unit         TEXT    NOT NULL DEFAULT '',
    start_value  TEXT    NOT NULL,           -- decimal text; times are stored in seconds
    target_value TEXT    NOT NULL,
    is_time      INTEGER NOT NULL DEFAULT 0, -- 1: values are times (shown as 25:30)
    deadline     TEXT,                       -- optional 'YYYY-MM-DD'
    days         TEXT    NOT NULL,           -- the days they log it, '0' = Mon
    category     TEXT    NOT NULL DEFAULT '',
    sort         INTEGER NOT NULL DEFAULT 0,
    start_week   TEXT    NOT NULL,
    created_at   TEXT    NOT NULL,
    updated_at   TEXT    NOT NULL,
    reached_at   TEXT,
    removed_at   TEXT
);
CREATE INDEX ix_reach_goal_member ON reach_goal(guild_id, user_id);

-- One number per goal per day (the latest entry for that day wins).
CREATE TABLE reach_reading (
    goal_id    INTEGER NOT NULL REFERENCES reach_goal(id) ON DELETE CASCADE,
    local_date TEXT    NOT NULL,
    value      TEXT    NOT NULL,
    updated_at TEXT    NOT NULL,
    PRIMARY KEY (goal_id, local_date)
);
