# Screen Time Tracker — Definitions

> **Status:** v0.2 · 8 Dec 2026
> This document is the spec. Both implementations (Python MVP and the later C/C++ port) must follow these rules and write the same database schema, so their results can be compared directly.

---

## 1. Scope

**Platform:** Windows laptop.
**Assumption:** the user has a single monitor (for MVP).

**Goal:** a very lightweight tracker.
- Driven by events, not by polling every second.
- Wakes the CPU as rarely as possible.
- Writes to disk in batches.

**MVP:** a system tray application that tracks the foreground application.

**Out of scope for the MVP:**
- Browser extensions
- UI Automation (reading URLs or content from inside apps)
- Visual attention - screen capture, eye tracking, etc.

**Deferred to V2:**
- Calls running in the background (microphone detection)
- Camera or recording detection

---

## 2. Glossary

| Term | Meaning |
|---|---|
| **Foreground app** | The process that owns the window currently in front, i.e. the one receiving keyboard input. |
| **Span** | One continuous stretch of time for one app, of one span type, with no breaks. The basic unit of data. |
| **Span type** | What a span counts towards: `screen` (screen time) or `background_audio`. |
| **Via** | Why a `screen` span counted: `input` (the user was interacting) or `media` (the watching rule applied). |
| **State** | What the PC is doing overall: `ACTIVE`, `IDLE`, `LOCKED` or `SUSPENDED` (see §5). |
| **State log** | A record of every state transition, with a timestamp and a reason. |
| **Day** | Midnight to midnight in local time. |
---

## 3. What counts as screen time

**Counts (`span_type = screen`):**
- The foreground app, while there has been keyboard or mouse input within the idle threshold (`via = input`).
- The foreground app with **no** recent input, if the watching rule applies (`via = media`, see §4).

**Does not count:**
- Any time in the `IDLE`, `LOCKED` or `SUSPENDED` states.
- Background processes: downloads, updates, syncing, indexing. **No ghost usage.**
- Browser tabs that are not visible. If one of them is playing audio, the browser process shows up under background audio instead (§6).
- Notifications that appear but are never clicked into.

**Special processes:**
- The lock screen (`LockApp.exe`) is treated as the `LOCKED` state, not as an app.
- The desktop and taskbar (`explorer.exe` with no folder window) are recorded under the display name **"Desktop"**.
- The tracker's own windows (tray menu, report) count like any other app.

---

## 4. The Watching Rule

**Problem:** someone watching a video doesn't touch the keyboard or mouse, so input-based idle detection would wrongly mark them as away.

**Rule:** once the idle threshold passes with no input, check the foreground app before going `IDLE`:

1. If the foreground app has a **media session** that is **playing**, and its playback type is **Video** or **Unknown**, the user is **watching**. Stay `ACTIVE` and keep counting screen time, with `via = media`.
2. Otherwise go to `IDLE`.

**Watching cap:** if there has been no input at all for longer than the watching cap (default 3 h), go to `IDLE` even if media is still playing. This stops autoplay running overnight from counting as screen time.

---

## 5. States

| State | Meaning |
|---|---|
| `ACTIVE` | The user is interacting with the foreground app, or is watching (§4). |
| `IDLE` | No input for longer than the idle threshold, and the watching rule doesn't apply. |
| `LOCKED` | The Windows session is locked. |
| `SUSPENDED` | The laptop is asleep or hibernating. |

### Transitions

| From → To | Trigger | Reason recorded |
|---|---|---|
| `ACTIVE` → `IDLE` | Idle threshold passed and not watching, or the watching cap was hit | `idle_timeout` / `watch_cap` |
| `IDLE` → `ACTIVE` | New input detected, or the foreground window changed | `input_resumed` |
| any → `LOCKED` | Session lock event | `lock` |
| `LOCKED` → `ACTIVE` | Session unlock event | `unlock` |
| any → `SUSPENDED` | Power suspend event | `suspend` |
| `SUSPENDED` → `LOCKED` or `ACTIVE` | Power resume event, going to whichever state the session is actually in | `resume` |
| (stopped) → `ACTIVE` or `LOCKED` | The tracker starts | `startup` |
| any → (stopped) | Log off, shut down, or the tracker exits | `shutdown` |

**On startup:**
- The tracker starts in `ACTIVE` if the session is unlocked, or in `LOCKED` if it is locked.
- It first runs crash recovery (§7).

---

## 6. Background audio

- A **non-foreground** process that is playing audio produces spans with `span_type = background_audio`.
- These spans are **not** added to the screen time total. They are reported as their own bucket, for example "Music in the background: 1 h 20 m".
- **Browsers are treated as a whole process.** Without an extension we can't tell which tab is playing, so "a background tab playing music" is recorded as "the browser playing audio while not in the foreground".
- When an app playing audio becomes the foreground app, its background-audio span ends and normal screen-time rules take over.
- Background audio is recorded in `ACTIVE`, `IDLE` and `LOCKED`, because music while the laptop is locked is still listening. It is not recorded in `SUSPENDED`.

---

## 7. Span rules

**A span ends, and a new one may start, when any of these happen:**
- The foreground app changes.
- The state changes.
- `via` changes, i.e. input changes to media or back.
- Local midnight passes.

**Idle backdating:**
- When idle is detected, the span ends at the **time of the last input**, not the time the idle was detected.
- If the watching rule applies instead, the `input` span ends at the last input and a `media` span begins at that same moment.

**Midnight split:** a span that crosses local midnight is split into two spans at midnight. For example, 23:40 to 00:20 becomes 23:40 to 00:00 plus 00:00 to 00:20.

**Minimum length:** spans shorter than the minimum span length (default 1 s) are dropped. They come from flicker during Alt+Tab and similar.

**Crash recovery:**
- The tracker updates a `last_seen` timestamp periodically (default every 5 min).
- On startup, any span left open is closed at `last_seen`, and a `shutdown` entry is written to the state log.

---

## 8. Categories

- Categories live in a database table, **seeded from a built-in default list** the first time the tracker runs.
- Spans store only the exe name. **Categories are applied at report time** by joining spans to the categories table. Recategorising an app therefore updates all past history too.
- Apps with no entry show as **"Uncategorised"**. Reports should list the uncategorised apps so it's obvious which ones to add.

---

## 9. The State Log

- Every state transition is written to the state log, with a timestamp, the old state, the new state and the reason.
- The state log also gives time per state per day (locked, asleep, idle) and a debugging trail for when numbers look wrong.

---

## 10. Time and days

- All timestamps are stored in **UTC**, as integer milliseconds since the Unix epoch.
- Days are calculated in **local time** at report time.
- Data "resets" at local midnight, meaning daily totals start from zero. Nothing is ever deleted.
- Because storage is in UTC, changes to the PC clock, daylight-saving shifts and time-zone travel don't corrupt the stored data.

---

## 11. Data model (logical)

The SQL lives in `schema/schema.sql`. Both implementations use it unchanged.

**spans**

| Field | Notes |
|---|---|
| `id` | Primary key |
| `start_utc`, `end_utc` | Timestamps (UTC) |
| `exe` | Process name, lowercase, e.g. `code.exe` |
| `span_type` | `screen` or `background_audio` |
| `via` | `input` or `media` (for `screen` spans only) |

**categories**

| Field | Notes |
|---|---|
| `exe` | Primary key |
| `display_name` | e.g. "Visual Studio Code" |
| `category` | e.g. "Development" |

**state_log**

| Field | Notes |
|---|---|
| `id` | Primary key |
| `at_utc` | Timestamp (UTC) |
| `from_state`, `to_state` | One of the four states, or `stopped` |
| `reason` | See §5 |

**meta**

| Field | Notes |
|---|---|
| `key`, `value` | Holds `schema_version`, `last_seen`, and the active implementation (`python` / `cpp`) |

---

## 12. Settings and defaults

| Setting | Default | Notes |
|---|---|---|
| Idle threshold | 3 min | Time with no input before the tracker considers going idle |
| Idle check interval | 30 s | How often last-input time is checked. This is the only routine timer. |
| Watching cap | 3 h | Maximum time with no input that can still count as watching |
| Minimum span length | 1 s | Shorter spans are dropped |
| Commit interval | 5 min | Finished spans are batched and committed. The tracker also commits on lock, suspend and exit. |
| `last_seen` interval | 5 min | Used for crash recovery |

---

## 13. Signals (where each rule gets its data)

This section is for implementers. Both versions use the same signals.

| Need | Windows signal |
|---|---|
| Foreground app changed | `SetWinEventHook` with `EVENT_SYSTEM_FOREGROUND` (out of context) |
| Lock / unlock | `WTSRegisterSessionNotification` → `WM_WTSSESSION_CHANGE` |
| Suspend / resume | `WM_POWERBROADCAST` |
| Log off / shut down | `WM_QUERYENDSESSION` / `WM_ENDSESSION` |
| Last input time | `GetLastInputInfo`. The value is not guaranteed to increase, so handle negative differences. |
| Media playing (watching rule) | `GlobalSystemMediaTransportControlsSessionManager` (playback status and type) |
| Process playing audio (background audio) | Windows audio session enumeration (WASAPI) |

---

## 14. Open questions

1. **Foreground audio-only with no input.** If the foreground app is playing audio, but has no media session and no recent input, should that count as screen time? Current lean: **no**, treat it as idle.
2. **Multiple monitors.** The single-monitor assumption is fine for the MVP. Revisit it if this ever needs to handle a video playing on a second screen.