-- Cyber Universal Downloader (CUD)
-- Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
-- Copyright: (c) 2026 www.tca.ac.tz
-- License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

-- Cyber Universal Downloader SQLite schema (version 1)
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS downloads (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    url              TEXT    NOT NULL,          -- credentials are stripped before storing
    platform         TEXT    NOT NULL,
    engine           TEXT    NOT NULL,
    kind             TEXT    NOT NULL,
    status           TEXT    NOT NULL,          -- queued|running|paused|completed|failed|canceled
    title            TEXT    NOT NULL DEFAULT '',
    dest_dir         TEXT    NOT NULL,
    output_path      TEXT    NOT NULL DEFAULT '',
    tmp_dir          TEXT    NOT NULL DEFAULT '',   -- per-job temp dir; enables resume
    options_json     TEXT    NOT NULL DEFAULT '{}',
    progress         REAL    NOT NULL DEFAULT 0,    -- 0.0 .. 1.0
    downloaded_bytes INTEGER NOT NULL DEFAULT 0,
    total_bytes      INTEGER NOT NULL DEFAULT 0,
    speed            REAL    NOT NULL DEFAULT 0,    -- bytes/second
    eta              INTEGER,                       -- seconds
    retries          INTEGER NOT NULL DEFAULT 0,
    error            TEXT    NOT NULL DEFAULT '',
    activity         TEXT    NOT NULL DEFAULT '',           -- live status text, e.g. "12 pages, 40 files"
    owner_pid        INTEGER,                       -- process currently running the job
    pending_command  TEXT,                          -- pause|cancel requested by another process
    created_at       REAL    NOT NULL,
    updated_at       REAL    NOT NULL,
    finished_at      REAL
);
CREATE INDEX IF NOT EXISTS idx_downloads_status   ON downloads(status);
CREATE INDEX IF NOT EXISTS idx_downloads_platform ON downloads(platform);
CREATE INDEX IF NOT EXISTS idx_downloads_created  ON downloads(created_at);

CREATE TABLE IF NOT EXISTS resume_metadata (
    download_id INTEGER NOT NULL REFERENCES downloads(id) ON DELETE CASCADE,
    key         TEXT    NOT NULL,
    value       TEXT    NOT NULL,
    PRIMARY KEY (download_id, key)
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL                              -- JSON encoded; never holds passwords
);

INSERT INTO schema_version (version)
    SELECT 1 WHERE NOT EXISTS (SELECT 1 FROM schema_version);
