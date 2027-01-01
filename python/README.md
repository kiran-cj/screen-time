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
| `tray.py` | Tray icon: opens the window, today's report, pause, quit | Yes |
| `shortcut.py` | The "Screen Time" Start menu entry ScreenTime.exe makes for itself | Yes |
| `uidata.py` | The window's numbers: per-hour and per-day totals, averages, category edits | No |
| `ui_logic.py` | Themes, easing, text effects, the sweep gesture, text fields, labels | No |
| `view.py` | The window's contents: layout, painting, mouse and keyboard, animation | No |
| `gfx.py` | The drawing interface, and a Pillow version of it for tests and screenshots | No |
| `gfx_win.py` | The same drawing interface on GDI+ (shapes) and GDI (ClearType text) | Yes |
| `window.py` | The Screen Time window: a fixed-layout Win32 window hosting the view | Yes |
| `winsize.py` | How big the window is drawn: Auto from the screen, or your size per monitor | No |
| `updates.py` | Checks GitHub for a newer ScreenTime.exe, downloads it and swaps it in | No |
| `launch.py` | How the app starts copies of itself, from source or as ScreenTime.exe | No |
| `demo.py` | A made-up database and offscreen renders | No |
| `__main__.py` | Wires the pieces together | - |

Only `platform_win.py`, `tray.py`, `window.py`, `gfx_win.py` and `icon_win.py` touch the Windows
API, through `ctypes` from the standard library, so the MVP has no runtime dependencies. Everything else is plain logic and is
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
`screentime.log`. Double-click the tray icon to open the Screen Time window. Right-click it for
the window, today's report, pause, "Start with Windows" and quit (which closes the window too).

ScreenTime.exe adds a "Screen Time" entry to the Start menu the first time it runs (and again if
the exe moves), so Windows search finds it by that name; opening it while the tracker is already
running just opens the window.

## The window

A small, fixed-size window in its own process (`python -m screentime window`), so the tracker
stays small; closing it leaves the tracker running, and if the tracker ends (Quit, or End task
in Task Manager) the window closes too.

- **Day / Week**: today's total, how it compares with your daily average (or last week), a bar
  per hour (or day) with idle time as a darker cap, time by category, and the most used apps
  (apps with under 2 minutes in that day or week are left out).
  ◀ ▶ go back as far as the data goes. Averages appear once there are 7 days of history.
- **Hover a bar**: it fills with category colours and the categories show that hour (or day).
- **Click a category** to show only its apps; drag categories to reorder them.
- **Right-click an app** to rename it (just type, then Enter; an empty name goes back to the
  automatic one) or move it to another category or a new one; **right-click a category** to
  rename it, recolour it, or delete it (its apps go to Other).
- **App names** come from the built-in list, else from the app itself (its file description or
  product name, or a Store app's package name), else the exe name. A name you type wins
  everywhere, including the report.
- **Settings**: dark or light theme, window size, Start with Windows, Pause tracking, and where
  the data is.
- **Window size**: the layout is 380 x 496 at 100% and is redrawn sharp at any size, so a bigger
  window just looks bigger. **Auto** (the default) picks the largest 25% step at which the window
  is at most about half the screen's height and 40% of its width, never below Windows' display
  scaling and never bigger than fits; it re-checks when you drop the window on another monitor.
  **−** and **+** in Settings, Ctrl + scroll, or Ctrl + = and Ctrl + - set your own size for that
  monitor; click **Auto** (or press Ctrl + 0) to go back.
- **Updates** (in Settings): Check for updates, a What's new page (there until the new version
  is installed; opening it never downloads anything), and Install, which downloads the
  new ScreenTime.exe, swaps it in and restarts. "Update automatically" (off by default) checks at
  08:00 UTC each day, or at the next start or wake if the PC was off, downloads straight away and
  restarts once you've been idle for 3 minutes. A check is one anonymous request to GitHub's
  public releases API; nothing about you or your data is sent. Run from source, the app only
  checks and links to the release page.
- While open it asks the tracker to write what it has buffered and refreshes every minute. After
  3 minutes without input it stops refreshing (yellow square in the footer) until you're back.

There is one more thing to find on the chart.

"Start with Windows" adds a `ScreenTime` entry to the per-user Run key (it shows in Task
Manager's Startup apps). Windows runs that entry from `C:\Windows\System32`, so the command
points at the package folder directly rather than relying on the working directory. Each time
the tracker starts it rewrites an outdated entry, and if it crashes at sign-in the error goes
to `screentime.log`.

## Developer settings and the debug log

Settings has a hidden Developer settings page for finding tracking bugs (an app tracked as the
wrong one, or not at all). Open Settings and type `devmode` (the first characters typed there,
capitals or not); a "Developer settings" row decodes in under Update automatically and stays until
the window closes. A wrong character ends the check until Settings is opened again, and nothing on
screen shows it. The password is `DEV_PASSWORD` in `view.py`.

"Write debug log" makes the tracker write `screentime-debug.log` beside the database, starting at
once and again after restarts until it is switched off. One line per event, local time:

- `FG`: each app switch with exe, process id, window class and visible/toolwindow/menu flags; when
  Windows won't name the exe, why, and the name a process snapshot gives. Then what is tracked
  before and after.
- `CHECK`: every 30 s check: idle seconds, what is tracked, the window really in front, and
  `MISMATCH` when they differ (a missed or unreadable switch).
- `STATE`, `SPAN` (each saved block of time), `CARRY` (a Not tracked piece took focus),
  `SESSION` (lock, unlock, sign-out), `POWER` (sleep, wake), `PAUSE`, `START`/`STOP`, `UPDATE`, `ERROR`.

Never logged: window titles, keys typed, document names. At 20 MB the log moves to
`screentime-debug.log.1` (replacing the older one) and a new one starts. The page's Open log and
Clear work once a log exists; Show in folder always works.

## Building ScreenTime.exe

```
cd python
pip install pyinstaller
python packaging\build_exe.py     # writes dist\ScreenTime.exe
```

A single-file, windowed exe with Python, the package, the schema and the checker icon inside.
PyInstaller is only a build tool; the app still has no runtime dependencies. Inside the exe, the
window, the report and Start with Windows run the exe itself instead of `python -m screentime`.

## Development

```
cd python
python -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
pytest
```
