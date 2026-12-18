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

-- One row per category shown in the window: its colour and its place in the list.
-- `categories.category` refers to `name` by value, so renaming updates both tables together.
-- `is_other` marks the fallback for apps with no category; it cannot be deleted.
CREATE TABLE IF NOT EXISTS category_defs (
    name      TEXT    PRIMARY KEY CHECK (length(name) > 0),
    color     TEXT    NOT NULL UNIQUE CHECK (color GLOB '#[0-9A-F][0-9A-F][0-9A-F][0-9A-F][0-9A-F][0-9A-F]'),
    sort      INTEGER NOT NULL,
    is_other  INTEGER NOT NULL DEFAULT 0 CHECK (is_other IN (0, 1))
);

-- Where each app's exe lives, so the window can show its icon.
CREATE TABLE IF NOT EXISTS app_paths (
    exe   TEXT PRIMARY KEY CHECK (exe = lower(exe)),
    path  TEXT NOT NULL
);

-- App names. `auto_name` is read from the app itself (file description, product name, or Store
-- package name); `custom_name` is what the user typed in the window. The name shown is
-- custom_name, else categories.display_name (unless it is just the exe), else auto_name, else exe.
CREATE TABLE IF NOT EXISTS app_names (
    exe          TEXT PRIMARY KEY CHECK (exe = lower(exe)),
    auto_name    TEXT,
    custom_name  TEXT
);

-- Custom app icons set in the window. `icon` is the finished icon, a 64 px square PNG drawn in
-- place of the exe's own icon. `source` is the image the user gave, shrunk to 256 px on its long
-- side (PNG), with the crop square (`x,y,side` in source px), style and rounding, so the icon
-- panel can reopen with the same choices.
CREATE TABLE IF NOT EXISTS app_icons (
    exe      TEXT PRIMARY KEY CHECK (exe = lower(exe)),
    icon     BLOB NOT NULL,
    source   BLOB,
    crop     TEXT,
    style    TEXT NOT NULL DEFAULT 'smooth' CHECK (style IN ('smooth', 'pixel')),
    rounded  INTEGER NOT NULL DEFAULT 0
);

-- Not tracked (CJ, Dec 18 2026): Windows pieces and apps whose focus time goes to the app used
-- before them (for up to a minute) instead of being tracked. kind 'group' is a built-in group of
-- Windows pieces (Search, Start...), listed in python/screentime/notrack.py; a group is on unless its
-- row says ignored = 0. kind 'exe' is an app the user chose "Do Not Track" for; it is removed again by
-- deleting its row.
CREATE TABLE IF NOT EXISTS not_tracked (
    key      TEXT PRIMARY KEY CHECK (key = lower(key) AND length(key) > 0),
    kind     TEXT NOT NULL CHECK (kind IN ('group', 'exe')),
    ignored  INTEGER NOT NULL DEFAULT 1 CHECK (ignored IN (0, 1))
);

-- Key/value store. Known keys:
--   schema_version   integer, currently 5
--   not_tracked_cleanup  '1' once past days were cleaned of not-tracked pieces (backup made first)
--   implementation   'python' or 'cpp'
--   last_seen        ms UTC, refreshed periodically for crash recovery
--   open_span        JSON of the span currently open, so it survives a crash
--   paused           '1' while tracking is paused from the tray or the window
--   ui_theme         'dark' or 'light'
--   ui_pos           'x,y' of the window's last position
CREATE TABLE IF NOT EXISTS meta (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);

INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', '5');
