"""SQLite storage (spec sections 7, 8 and 11).

Finished spans and state changes are buffered in memory and written in a single transaction by
:meth:`Storage.flush`. The caller decides when to flush: every commit interval, and on lock,
suspend and exit. Each flush also refreshes ``last_seen`` and checkpoints the open span, which is
what crash recovery uses on the next start.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable
from pathlib import Path

from . import launch
from .tracker import (
    OpenSpan,
    Reason,
    Span,
    State,
    StateChange,
    Via,
    next_local_midnight,
    split_at_midnight,
)

SCHEMA_VERSION = 4
SEED_VERSION = 4
"""Bump when seed_categories.sql gains apps, so existing databases pick them up."""
IMPLEMENTATION = "python"


def schema_dir() -> Path:
    """The shared ``schema/`` folder at the repository root (override with SCREENTIME_SCHEMA_DIR)."""
    override = os.environ.get("SCREENTIME_SCHEMA_DIR")
    if override:
        return Path(override)
    if launch.is_frozen():
        return launch.bundle_dir() / "schema"
    return Path(__file__).resolve().parents[2] / "schema"


class Storage:
    def __init__(self, path: str | Path, schema: Path | None = None) -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        # isolation_level=None: we open transactions explicitly, so each flush is one commit.
        self.conn = sqlite3.connect(str(path), isolation_level=None)
        # The window process writes too (category edits), so wait briefly instead of failing.
        self.conn.execute("PRAGMA busy_timeout = 2000")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = NORMAL")
        self._spans: list[Span] = []
        self._states: list[StateChange] = []
        self._paths: dict[str, str] = {}
        self._known_paths: set[str] = set()
        self._names: dict[str, str] = {}
        self._init_schema(schema or schema_dir())

    # ------------------------------------------------------------- lifecycle

    def _init_schema(self, folder: Path) -> None:
        self.conn.executescript((folder / "schema.sql").read_text(encoding="utf-8"))
        version = int(self.get_meta("schema_version") or 0)
        if version in (1, 2, 3):
            # Versions 2, 3 and 4 only added tables, which the script above has just created.
            self._set_meta("schema_version", str(SCHEMA_VERSION))
            version = SCHEMA_VERSION
        if version != SCHEMA_VERSION:
            raise RuntimeError(f"Unsupported schema version {version}; expected {SCHEMA_VERSION}")
        if int(self.get_meta("categories_seeded") or 0) < SEED_VERSION:
            # Seed once per seed version: INSERT OR IGNORE keeps the user's edits, and
            # categories the user deletes stay deleted until the defaults change again.
            seed = (folder / "seed_categories.sql").read_text(encoding="utf-8")
            self.conn.executescript(f"BEGIN; {seed} COMMIT;")
            self._set_meta("categories_seeded", str(SEED_VERSION))
        self._set_meta("implementation", IMPLEMENTATION)

    def close(self) -> None:
        self.conn.close()

    # ------------------------------------------------------------ buffering

    def add_span(self, span: Span) -> None:
        self._spans.append(span)

    def add_state(self, change: StateChange) -> None:
        self._states.append(change)

    def note_app_path(self, exe: str, path: str, name: str | None = None) -> None:
        """Remember where an exe lives (for its icon) and the name it gives itself.
        Written with the next flush."""
        if exe not in self._known_paths:
            self._known_paths.add(exe)
            self._paths[exe] = path
            if name is not None:  # "" records that the app has no usable name of its own
                self._names[exe] = name

    @property
    def pending(self) -> int:
        return len(self._spans) + len(self._states)

    def flush(self, now: int, open_span: OpenSpan | None, state: State) -> None:
        """Commit everything buffered, plus the crash-recovery checkpoint, in one transaction."""
        with self._transaction():
            self.conn.executemany(
                "INSERT INTO spans (start_utc, end_utc, exe, span_type, via) VALUES (?, ?, ?, ?, ?)",
                [(s.start_utc, s.end_utc, s.exe, s.span_type, s.via) for s in self._spans],
            )
            self.conn.executemany(
                "INSERT INTO state_log (at_utc, from_state, to_state, reason) VALUES (?, ?, ?, ?)",
                [(c.at_utc, c.from_state.value, c.to_state.value, c.reason.value) for c in self._states],
            )
            self.conn.executemany(
                "INSERT INTO app_paths (exe, path) VALUES (?, ?) "
                "ON CONFLICT(exe) DO UPDATE SET path = excluded.path",
                list(self._paths.items()),
            )
            self.conn.executemany(
                "INSERT INTO app_names (exe, auto_name) VALUES (?, ?) "
                "ON CONFLICT(exe) DO UPDATE SET auto_name = excluded.auto_name",
                list(self._names.items()),
            )
            self._set_meta("last_seen", str(now))
            self._set_meta("state", state.value)
            if open_span is None:
                self.conn.execute("DELETE FROM meta WHERE key = 'open_span'")
            else:
                self._set_meta(
                    "open_span",
                    json.dumps({"start_utc": open_span.start_utc, "exe": open_span.exe,
                                "via": open_span.via.value}),
                )
        self._spans.clear()
        self._states.clear()
        self._paths.clear()
        self._names.clear()

    # --------------------------------------------------------- crash recovery

    def recover(
        self,
        min_span_ms: int,
        next_midnight: Callable[[int], int] = next_local_midnight,
    ) -> bool:
        """Close whatever the last run left open, at ``last_seen`` (spec section 7).

        Returns True if anything was recovered. After a clean shutdown the stored state is
        ``stopped`` and there is nothing to do.
        """
        state = self.get_meta("state")
        last_seen = self.get_meta("last_seen")
        if state in (None, State.STOPPED.value) or last_seen is None:
            return False
        at = int(last_seen)
        raw = self.get_meta("open_span")
        with self._transaction():
            if raw:
                data = json.loads(raw)
                if at - data["start_utc"] >= min_span_ms:
                    whole = Span(data["start_utc"], at, data["exe"], "screen", Via(data["via"]).value)
                    for piece in split_at_midnight(whole, next_midnight):
                        if piece.duration_ms > 0:
                            self.conn.execute(
                                "INSERT INTO spans (start_utc, end_utc, exe, span_type, via) "
                                "VALUES (?, ?, ?, ?, ?)",
                                (piece.start_utc, piece.end_utc, piece.exe, piece.span_type, piece.via),
                            )
            self.conn.execute(
                "INSERT INTO state_log (at_utc, from_state, to_state, reason) VALUES (?, ?, ?, ?)",
                (at, state, State.STOPPED.value, Reason.SHUTDOWN.value),
            )
            self.conn.execute("DELETE FROM meta WHERE key = 'open_span'")
            self._set_meta("state", State.STOPPED.value)
        return True

    # ----------------------------------------------------------------- meta

    def get_meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self._set_meta(key, value)

    def _set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def _transaction(self) -> _Transaction:
        return _Transaction(self.conn)


class _Transaction:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def __enter__(self) -> None:
        self.conn.execute("BEGIN")

    def __exit__(self, exc_type, exc, tb) -> None:
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
