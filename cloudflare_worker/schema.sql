-- Cloudflare D1 Schema for AI_Coach
-- Holds daily telemetry snapshots, dynamic race calendar (incl. Telegram/GPX entries),
-- subjective runner notes/blackout dates, and runtime setting overrides.

CREATE TABLE IF NOT EXISTS daily_metrics (
    date TEXT PRIMARY KEY,
    vo2max REAL,
    fitness_age REAL,
    rhr INTEGER,
    hrv INTEGER,
    hrv_status TEXT,
    sleep_score INTEGER,
    sleep_hours REAL,
    spo2_avg REAL,
    body_battery_wake INTEGER,
    stress_avg INTEGER,
    acwr REAL,
    run_km_7d REAL,
    run_km_28d_avg REAL,
    primary_title TEXT,
    primary_dist_km REAL,
    day_run_km REAL,
    primary_ep REAL,
    primary_eph REAL,
    ai_summary TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS races (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    race_date TEXT NOT NULL,
    title TEXT NOT NULL,
    distance_km REAL,
    elevation_gain_m REAL,
    target_time TEXT,
    source TEXT NOT NULL DEFAULT 'manual',
    deleted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(race_date, title)
);

CREATE INDEX IF NOT EXISTS idx_races_date ON races(race_date);

CREATE TABLE IF NOT EXISTS runner_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_date TEXT NOT NULL,
    until_date TEXT,
    note_type TEXT NOT NULL DEFAULT 'note',
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_notes_dates ON runner_notes(note_date, until_date);

CREATE TABLE IF NOT EXISTS runner_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
