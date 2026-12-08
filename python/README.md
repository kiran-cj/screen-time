# Python MVP

The first implementation of the tracker, in plain Python with as few dependencies as possible.
Every dependency added later gets its own line in `bench/`, so its cost is visible.

## Modules

| Module | Responsibility | Talks to Windows? |
|---|---|---|
| `tracker.py` | The state machine: turns events into spans and state-log entries | No |
| `storage.py` | SQLite access, batched commits, crash recovery | No |
| `config.py` | Settings and their defaults (spec section 12) | No |
| `report.py` | Daily totals by app and category, run on demand | No |
| `platform_win.py` | Hidden window, event hooks, lock/power/shutdown messages, last input time | Yes |
| `tray.py` | Tray icon: pause, open report, quit | Yes |
| `__main__.py` | Wires the pieces together | - |

Only `platform_win.py` and `tray.py` touch the Windows API. Everything else is plain logic and is
tested by feeding it simulated events, so the tests run on any OS.

## Development

```
cd python
python -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
pytest
```
