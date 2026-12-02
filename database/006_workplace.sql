CREATE TABLE office_accounts (
    account_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin','user')),
    last_desk_id TEXT REFERENCES desk(desk_id),
    sitting_mm INTEGER NOT NULL DEFAULT 740 CHECK (sitting_mm BETWEEN 680 AND 1319),
    standing_mm INTEGER NOT NULL DEFAULT 1100 CHECK (standing_mm BETWEEN 681 AND 1320 AND standing_mm > sitting_mm),
    reminder_minutes INTEGER NOT NULL DEFAULT 45 CHECK (reminder_minutes BETWEEN 1 AND 240)
);
CREATE TABLE office_sessions (
    token_hash TEXT PRIMARY KEY,
    account_id BIGINT NOT NULL UNIQUE REFERENCES office_accounts ON DELETE CASCADE,
    issued_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE desk_claims (
    claim_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_token TEXT NOT NULL UNIQUE REFERENCES office_sessions ON DELETE CASCADE,
    desk_id TEXT NOT NULL UNIQUE REFERENCES desk,
    acknowledged_interval BIGINT,
    snooze_until TIMESTAMPTZ
);
CREATE TABLE posture_intervals (
    interval_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    desk_id TEXT NOT NULL REFERENCES desk,
    claim_id BIGINT,
    posture TEXT NOT NULL CHECK (posture IN ('sitting','standing','unknown')),
    started_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL CHECK (last_seen_at >= started_at)
);
CREATE INDEX posture_intervals_latest ON posture_intervals(desk_id, interval_id DESC);
CREATE INDEX posture_intervals_period ON posture_intervals(last_seen_at);
ALTER TABLE desk ADD COLUMN floor_x INTEGER CHECK (floor_x BETWEEN 0 AND 19),
                 ADD COLUMN floor_y INTEGER CHECK (floor_y BETWEEN 0 AND 19);
CREATE UNIQUE INDEX desk_floor_location ON desk(floor_x, floor_y);
