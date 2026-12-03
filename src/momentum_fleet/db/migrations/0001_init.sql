-- Momentum Fleet initial schema.
-- Conventions: instants are UTC ISO-8601 TEXT ("2027-01-04T18:00:00+00:00"); local dates are TEXT "YYYY-MM-DD";
-- ISO weeks are TEXT "YYYY-Www"; Discord snowflakes are INTEGER; Decimal amounts are canonical TEXT;
-- weekday sets are TEXT like "0,1,2,3,4" (0 = Monday).

-- ------------------------------------------------------------------ guild configuration

CREATE TABLE guild_config (
    guild_id                INTEGER PRIMARY KEY,
    announcement_weekday    TEXT    NOT NULL DEFAULT 'sunday',
    announcement_time       TEXT    NOT NULL DEFAULT '08:00',
    announcement_timezone   TEXT    NOT NULL DEFAULT 'America/Chicago',
    board_timezone          TEXT    NOT NULL DEFAULT 'America/Chicago',
    leaderboard_delay_min   INTEGER NOT NULL DEFAULT 5,
    max_goals               INTEGER NOT NULL DEFAULT 50,
    late_correction_weeks   INTEGER NOT NULL DEFAULT 0,
    reflection_prompts      INTEGER NOT NULL DEFAULT 0,
    alert_channel_id        INTEGER NOT NULL DEFAULT 0,
    dry_run                 INTEGER NOT NULL DEFAULT 1,
    updated_at              TEXT    NOT NULL
);

-- Logical channel role (main_board, read_rules, ...) -> Discord channel ID. Names never matter.
CREATE TABLE channel_map (
    guild_id    INTEGER NOT NULL REFERENCES guild_config(guild_id) ON DELETE CASCADE,
    channel_key TEXT    NOT NULL,
    channel_id  INTEGER NOT NULL,
    PRIMARY KEY (guild_id, channel_key)
);

CREATE TABLE admins (
    guild_id   INTEGER NOT NULL REFERENCES guild_config(guild_id) ON DELETE CASCADE,
    kind       TEXT    NOT NULL CHECK (kind IN ('role', 'user')),
    discord_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, kind, discord_id)
);

-- ------------------------------------------------------------------ members

CREATE TABLE members (
    guild_id            INTEGER NOT NULL,
    user_id             INTEGER NOT NULL,
    personal_channel_id INTEGER,
    created_at          TEXT    NOT NULL,
    updated_at          TEXT    NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE UNIQUE INDEX ux_members_channel ON members(guild_id, personal_channel_id)
    WHERE personal_channel_id IS NOT NULL;

-- Time zone / mode changes take effect from a given ISO week (never retroactively).
CREATE TABLE member_prefs_history (
    id             INTEGER PRIMARY KEY,
    guild_id       INTEGER NOT NULL,
    user_id        INTEGER NOT NULL,
    effective_week TEXT    NOT NULL,
    timezone       TEXT    NOT NULL,
    mode           TEXT    NOT NULL CHECK (mode IN ('proof', 'honor')),
    created_at     TEXT    NOT NULL,
    UNIQUE (guild_id, user_id, effective_week),
    FOREIGN KEY (guild_id, user_id) REFERENCES members(guild_id, user_id) ON DELETE CASCADE
);

-- ------------------------------------------------------------------ weeks, enrollment, goals

CREATE TABLE week_theme (
    guild_id   INTEGER NOT NULL,
    iso_week   TEXT    NOT NULL,
    theme_json TEXT    NOT NULL,      -- frozen snapshot of the theme used that week
    created_at TEXT    NOT NULL,
    PRIMARY KEY (guild_id, iso_week)
);

CREATE TABLE enrollment (
    id                 INTEGER PRIMARY KEY,
    guild_id           INTEGER NOT NULL,
    user_id            INTEGER NOT NULL,
    iso_week           TEXT    NOT NULL,
    timezone           TEXT    NOT NULL,   -- frozen at confirmation
    mode               TEXT    NOT NULL CHECK (mode IN ('proof', 'honor')),
    active_days        TEXT    NOT NULL,
    status             TEXT    NOT NULL CHECK (status IN ('enrolled', 'lost', 'withdrawn')),
    confirmed_at       TEXT    NOT NULL,
    first_allowed_date TEXT    NOT NULL,
    lost_at            TEXT,
    version            INTEGER NOT NULL DEFAULT 1,
    updated_at         TEXT    NOT NULL,
    UNIQUE (guild_id, user_id, iso_week),
    FOREIGN KEY (guild_id, user_id) REFERENCES members(guild_id, user_id)
);
CREATE INDEX ix_enrollment_week ON enrollment(guild_id, iso_week, status);

-- Unconfirmed wizard state (survives restarts and expired ephemeral messages). Purged after 30 days.
CREATE TABLE drafts (
    id           INTEGER PRIMARY KEY,
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    kind         TEXT    NOT NULL,   -- weekly_setup | checkin | pause ...
    scope_key    TEXT    NOT NULL,   -- e.g. ISO week or local date
    payload_json TEXT    NOT NULL,
    updated_at   TEXT    NOT NULL,
    UNIQUE (guild_id, user_id, kind, scope_key)
);
CREATE INDEX ix_drafts_updated ON drafts(updated_at);

CREATE TABLE goal_group (
    id            INTEGER PRIMARY KEY,
    enrollment_id INTEGER NOT NULL REFERENCES enrollment(id) ON DELETE CASCADE,
    name          TEXT    NOT NULL,
    sort          INTEGER NOT NULL DEFAULT 0,
    UNIQUE (enrollment_id, name)
);

CREATE TABLE goal_snapshot (
    id            INTEGER PRIMARY KEY,
    enrollment_id INTEGER NOT NULL REFERENCES enrollment(id) ON DELETE CASCADE,
    group_id      INTEGER REFERENCES goal_group(id) ON DELETE SET NULL,
    lineage_key   TEXT    NOT NULL,
    title         TEXT    NOT NULL,
    description   TEXT    NOT NULL DEFAULT '',
    emoji         TEXT    NOT NULL DEFAULT '',
    type          TEXT    NOT NULL CHECK (type IN ('habit', 'flexible', 'one_time', 'numeric')),
    target        TEXT    NOT NULL,
    unit          TEXT    NOT NULL DEFAULT '',
    eligible_days TEXT    NOT NULL,
    due_day       INTEGER,
    strict_due    INTEGER NOT NULL DEFAULT 0,
    allow_multi   INTEGER NOT NULL DEFAULT 0,
    sort          INTEGER NOT NULL DEFAULT 0,
    UNIQUE (enrollment_id, lineage_key)
);
CREATE INDEX ix_goal_lineage ON goal_snapshot(lineage_key);

-- ------------------------------------------------------------------ daily check-ins

CREATE TABLE daily_report (
    id                       INTEGER PRIMARY KEY,
    enrollment_id            INTEGER NOT NULL REFERENCES enrollment(id) ON DELETE CASCADE,
    local_date               TEXT    NOT NULL,
    required                 INTEGER NOT NULL,       -- 1 required active day, 0 voluntary rest-day report
    first_valid_submitted_at TEXT    NOT NULL,
    on_time                  INTEGER NOT NULL,       -- of the FIRST valid submission; corrections never change it
    receipt_message_id       INTEGER,
    version                  INTEGER NOT NULL DEFAULT 1,
    updated_at               TEXT    NOT NULL,
    UNIQUE (enrollment_id, local_date)
);

CREATE TABLE goal_entry (
    id         INTEGER PRIMARY KEY,
    goal_id    INTEGER NOT NULL REFERENCES goal_snapshot(id) ON DELETE CASCADE,
    local_date TEXT    NOT NULL,
    status     TEXT    NOT NULL CHECK (status IN ('done', 'missed', 'skip')),
    amount     TEXT    NOT NULL DEFAULT '0',
    revision   INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT    NOT NULL,
    UNIQUE (goal_id, local_date)
);

CREATE TABLE evidence (
    id            INTEGER PRIMARY KEY,
    guild_id      INTEGER NOT NULL,
    user_id       INTEGER NOT NULL,
    attachment_id INTEGER NOT NULL UNIQUE,
    message_id    INTEGER NOT NULL,
    channel_id    INTEGER NOT NULL,
    goal_id       INTEGER NOT NULL REFERENCES goal_snapshot(id) ON DELETE CASCADE,
    local_date    TEXT    NOT NULL,
    unavailable   INTEGER NOT NULL DEFAULT 0,  -- source message deleted later
    created_at    TEXT    NOT NULL
);
CREATE INDEX ix_evidence_goal_date ON evidence(goal_id, local_date);

-- ------------------------------------------------------------------ messages and side effects

-- Bot-owned messages edited in place: tracker, receipt, status board, leaderboard, panels.
CREATE TABLE message_ref (
    id         INTEGER PRIMARY KEY,
    guild_id   INTEGER NOT NULL,
    kind       TEXT    NOT NULL,
    scope_key  TEXT    NOT NULL,
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    pinned     INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT    NOT NULL,
    UNIQUE (guild_id, kind, scope_key)
);

-- Transactional outbox: every Discord side effect is recorded first, then delivered exactly once.
CREATE TABLE outbox (
    id                INTEGER PRIMARY KEY,
    dedupe_key        TEXT    NOT NULL UNIQUE,
    kind              TEXT    NOT NULL,
    guild_id          INTEGER NOT NULL,
    payload_json      TEXT    NOT NULL,
    status            TEXT    NOT NULL DEFAULT 'pending'
                      CHECK (status IN ('pending', 'sent', 'failed', 'cancelled', 'expired', 'needs_review')),
    attempts          INTEGER NOT NULL DEFAULT 0,
    next_attempt_utc  TEXT    NOT NULL,
    not_after_utc     TEXT,                 -- never deliver after this instant (e.g. same local day only)
    last_error        TEXT,
    result_message_id INTEGER,
    created_at        TEXT    NOT NULL,
    updated_at        TEXT    NOT NULL
);
CREATE INDEX ix_outbox_due ON outbox(status, next_attempt_utc);

-- ------------------------------------------------------------------ accountability

CREATE TABLE strike_event (
    id            INTEGER PRIMARY KEY,
    enrollment_id INTEGER NOT NULL REFERENCES enrollment(id) ON DELETE CASCADE,
    local_date    TEXT    NOT NULL,
    stage         INTEGER NOT NULL CHECK (stage BETWEEN 1 AND 3),
    dry_run       INTEGER NOT NULL,
    created_at    TEXT    NOT NULL,
    UNIQUE (enrollment_id, local_date, stage)
);

CREATE TABLE pause (
    id          INTEGER PRIMARY KEY,
    guild_id    INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    start_date  TEXT    NOT NULL,
    return_date TEXT    NOT NULL,
    status      TEXT    NOT NULL CHECK (status IN ('scheduled', 'ended', 'cancelled')),
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL,
    CHECK (return_date > start_date),
    FOREIGN KEY (guild_id, user_id) REFERENCES members(guild_id, user_id)
);
CREATE INDEX ix_pause_member ON pause(guild_id, user_id, status);

CREATE TABLE exception_request (
    id            INTEGER PRIMARY KEY,
    pause_id      INTEGER NOT NULL REFERENCES pause(id) ON DELETE CASCADE,
    enrollment_id INTEGER NOT NULL REFERENCES enrollment(id) ON DELETE CASCADE,
    approved_from TEXT,                       -- first exempt local date (prospective only)
    status        TEXT    NOT NULL CHECK (status IN ('pending', 'approved', 'denied')),
    decided_by    INTEGER,
    decided_at    TEXT,
    created_at    TEXT    NOT NULL,
    UNIQUE (pause_id, enrollment_id)
);

-- 'cutoff' is frozen at the member's finalization; 'latest' follows later corrections.
CREATE TABLE weekly_score_snapshot (
    enrollment_id INTEGER NOT NULL REFERENCES enrollment(id) ON DELETE CASCADE,
    kind          TEXT    NOT NULL CHECK (kind IN ('cutoff', 'latest')),
    payload_json  TEXT    NOT NULL,
    computed_at   TEXT    NOT NULL,
    PRIMARY KEY (enrollment_id, kind)
);

-- ------------------------------------------------------------------ operations

CREATE TABLE heartbeat (
    id           INTEGER PRIMARY KEY CHECK (id = 1),
    started_at   TEXT NOT NULL,
    last_tick_at TEXT NOT NULL
);

CREATE TABLE audit_log (
    id          INTEGER PRIMARY KEY,
    guild_id    INTEGER NOT NULL,
    actor_id    INTEGER NOT NULL,
    action      TEXT    NOT NULL,
    target      TEXT    NOT NULL DEFAULT '',
    reason      TEXT    NOT NULL DEFAULT '',
    before_json TEXT,
    after_json  TEXT,
    created_at  TEXT    NOT NULL
);
CREATE INDEX ix_audit_guild_time ON audit_log(guild_id, created_at);
