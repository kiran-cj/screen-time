# Python MVP

The first implementation of the tracker, in plain Python with as few dependencies as possible.
Every dependency added later gets its own line in `bench/`, so its cost is visible.

## Modules

| Module | Responsibility | Talks to Windows? |
|---|---|---|
| `tracker.py` | The state machine: turns events into spans and state-log entries | No |
| `storage.py` | SQLite access, batched commits, crash recovery | No |
| `app.py` | Glue: routes events to the tracker and decides when to commit | No |
| `config.py` | Settings and their defaults (spec section 12) | No |
| `report.py` | Daily totals by app and category, run on demand | No |
| `platform_win.py` | Hidden window, event hooks, lock/power/shutdown messages, last input time | Yes |
| `tray.py` | Tray icon: today's report, pause, quit | Yes |
| `__main__.py` | Wires the pieces together | - |

Only `platform_win.py` and `tray.py` touch the Windows API, through `ctypes` from the standard
library, so the MVP has no runtime dependencies. Everything else is plain logic and is
tested by feeding it simulated events, so the tests run on any OS.

## Running it

Requires Windows 10 or 11 and Python 3.11+.

```
cd python
pip install -e .
pythonw -m screentime            # starts in the tray, no console window
python -m screentime report      # today's report; add --date 2026-12-08 for another day
python -m screentime autostart on
```

Data is stored in `%LOCALAPPDATA%\ScreenTime\screentime.db`, with warnings logged next to it in
`screentime.log`. Right-click the tray icon for today's report, pause, "Start with Windows" and quit; double-click it to
open the report.

"Start with Windows" adds a `ScreenTime` entry to the per-user Run key (it shows in Task
Manager's Startup apps). Windows runs that entry from `C:\Windows\System32`, so the command
points at the package folder directly rather than relying on the working directory. Each time
the tracker starts it rewrites an outdated entry, and if it crashes at sign-in the error goes
to `screentime.log`.

## Development

```
cd python
python -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
pytest
```
