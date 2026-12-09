-- Strict mode plan card (owner request 2026-12-09): after a check-in under 100%, an orange card in the member's
-- channel asks how they'll hit 100% tomorrow. Their next check-in waits until the plan is written. The card is
-- deleted (cleared_at) when they publish the next day's check-in.
CREATE TABLE daily_plan (
    enrollment_id INTEGER NOT NULL,
    local_date TEXT NOT NULL,
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    plan_text TEXT,
    written_at TEXT,
    cleared_at TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (enrollment_id, local_date)
);
