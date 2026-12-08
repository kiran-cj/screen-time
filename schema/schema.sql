-- Screen Time Tracker: shared database schema.
-- Both implementations (python/ and cpp/) apply this file unchanged.
-- See docs/definitions.md section 11 for the meaning of each field.
--
-- Conventions:
--   * Timestamps are INTEGER milliseconds since the Unix epoch, in UTC.
--   * exe names are stored lowercase, e.g. 'code.exe'.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS spans (
    id         INTEGER PRIMARY KEY,
    start_utc  INTEGER NOT NULL,
    end_utc    INTEGER NOT NULL,
    exe        TEXT    NOT NULL CHECK (exe = lower(exe) AND length(exe) > 0),
    span_type  TEXT    NOT NULL CHECK (span_type IN ('screen', 'background_audio')),
    via        TEXT             CHECK (via IN ('input', 'media')),
    CHECK (end_utc > start_utc),
    -- `via` is required for screen spans and meaningless for background audio.
    CHECK ((span_type = 'screen' AND via IS NOT NULL)
        OR (span_type = 'background_audio' AND via IS NULL))
);

CREATE INDEX IF NOT EXISTS idx_spans_start ON spans (start_utc);

CREATE TABLE IF NOT EXISTS categories (
    exe           TEXT PRIMARY KEY CHECK (exe = lower(exe)),
    display_name  TEXT NOT NULL,
    category      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS state_log (
    id          INTEGER PRIMARY KEY,
    at_utc      INTEGER NOT NULL,
    from_state  TEXT    NOT NULL
        CHECK (from_state IN ('ACTIVE', 'IDLE', 'LOCKED', 'SUSPENDED', 'stopped')),
    to_state    TEXT    NOT NULL
        CHECK (to_state   IN ('ACTIVE', 'IDLE', 'LOCKED', 'SUSPENDED', 'stopped')),
    reason      TEXT    NOT NULL
        CHECK (reason IN ('startup', 'idle_timeout', 'watch_cap', 'input_resumed',
                          'lock', 'unlock', 'suspend', 'resume', 'shutdown')),
    CHECK (from_state <> to_state)
);

CREATE INDEX IF NOT EXISTS idx_state_log_at ON state_log (at_utc);

-- Key/value store. Known keys:
--   schema_version   integer, currently 1
--   implementation   'python' or 'cpp'
--   last_seen        ms UTC, refreshed periodically for crash recovery
--   open_span        JSON of the span currently open, so it survives a crash
CREATE TABLE IF NOT EXISTS meta (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);

INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', '1');
