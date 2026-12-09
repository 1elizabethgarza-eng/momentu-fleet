-- Monthly goals (owner request 2026-12-09, docs/MONTHLY_GOALS_PLAN.md): a monthly total on chosen days that the
-- bot splits into each week's card. The weekly goal shares the monthly goal's lineage_key, so the month's progress
-- is the sum of that lineage's daily amounts.
CREATE TABLE monthly_goal (
    id          INTEGER PRIMARY KEY,
    guild_id    INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    lineage_key TEXT    NOT NULL UNIQUE,
    title       TEXT    NOT NULL,
    emoji       TEXT    NOT NULL DEFAULT '',
    unit        TEXT    NOT NULL DEFAULT '',
    days        TEXT    NOT NULL,            -- chosen weekdays, '0,2,3' (Mon = 0)
    category    TEXT    NOT NULL DEFAULT '',
    sort        INTEGER NOT NULL DEFAULT 0,
    start_week  TEXT    NOT NULL,            -- first weekly card it joins (never the week already running)
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL,
    removed_at  TEXT
);
CREATE INDEX ix_monthly_goal_member ON monthly_goal(guild_id, user_id);

-- The target for a month; it carries on to later months until a newer row (Keep / Raise / Lower, or an edit).
CREATE TABLE monthly_target (
    goal_id INTEGER NOT NULL REFERENCES monthly_goal(id) ON DELETE CASCADE,
    month   TEXT    NOT NULL,                -- 'YYYY-MM'
    target  TEXT    NOT NULL,
    PRIMARY KEY (goal_id, month)
);

-- 📊 Bars on the intro card's "This month" section (1) or plain numbers (0).
ALTER TABLE members ADD COLUMN month_bars INTEGER NOT NULL DEFAULT 1;
