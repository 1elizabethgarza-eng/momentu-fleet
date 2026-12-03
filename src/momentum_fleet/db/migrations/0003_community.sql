-- Phase 4: member data requests (addendum §10). Deletion/anonymization always needs an admin decision.

CREATE TABLE data_request (
    id          INTEGER PRIMARY KEY,
    guild_id    INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    status      TEXT    NOT NULL CHECK (status IN ('pending', 'anonymized', 'deleted', 'denied')),
    decided_by  INTEGER,
    decided_at  TEXT,
    created_at  TEXT    NOT NULL
);
CREATE INDEX ix_data_request_status ON data_request(guild_id, status);
