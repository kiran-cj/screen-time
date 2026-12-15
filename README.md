# Screen Time

A lightweight screen time tracker for Windows, in the spirit of Screen Time on iPhone and Mac.

The tracker sits in the system tray, records which app is in the foreground and for how long,
and answers the simple question "how much did I actually use this laptop today, and on what?"

## Download

Get **ScreenTime.exe** from the [latest release](https://github.com/kiran-cj/screen-time/releases/latest)
and double-click it. It needs Windows 10 or 11 and nothing else: Python is bundled inside. It
isn't code-signed yet, so SmartScreen may warn first; click **More info**, then **Run anyway**.

## Design goals

- **Only foreground use counts.** Visible apps count; downloads, updates and other background
  work never do. Audio playing in the background is kept as its own bucket, outside the total.
- **Very low memory and battery cost.** The tracker is driven by Windows events, not by polling
  every second. Its only routine timer is a 30-second idle check, and it writes to disk in batches.
- **Private by design.** It records process names only: no window titles, no URLs, no screenshots.
- **One spec, two implementations.** A Python MVP first, then a C/C++ port. Both follow
  [`docs/definitions.md`](docs/definitions.md) and write the same SQLite schema, so their numbers
  and resource use can be compared directly.

## How it decides what counts

| Situation | Counts as screen time? |
|---|---|
| Typing or clicking in the foreground app | Yes |
| Watching a video with no input (Windows media session playing) | Yes, for up to 3 h |
| No input for 3 minutes and nothing playing | No (idle, backdated to the last input) |
| Session locked or laptop asleep | No |
| Music playing from an app in the background | No, reported separately as background audio |

The full rules, including midnight splits, crash recovery and the state log, are in
[`docs/definitions.md`](docs/definitions.md).

## Repository layout

```
docs/definitions.md       the spec both implementations follow
schema/schema.sql         shared SQLite schema
schema/seed_categories.sql  default app categories
python/                   Python MVP (package `screentime`)
cpp/                      C/C++ port (later)
bench/                    how resource use is measured, and the results
```

## Roadmap

- [x] Spec and shared schema
- [x] Tracker state machine and SQLite storage, tested with simulated events
- [x] Windows event layer, tray icon and daily report
- [x] Screen Time window (Day/Week, categories, most used apps, settings)
- [x] Check for updates and update automatically from Settings
- [ ] Baseline benchmark (memory, CPU time, wake-ups)
- [ ] Watching rule and background audio
- [ ] C/C++ port and comparison

## Releases

Merging a PR with one of these labels publishes a GitHub Release; merges without one don't.

| Label | Version change |
|---|---|
| `release:patch` | 0.1.0 → 0.1.1 (fixes) |
| `release:minor` | 0.1.0 → 0.2.0 (new features) |
| `release:major` | 0.1.0 → 1.0.0 (breaking changes) |

The release workflow reruns the tests on Windows, tags `vX.Y.Z`, writes the notes from the PRs
merged since the last release, and attaches `ScreenTime.exe` (built with PyInstaller on Windows
and smoke-tested) plus `screen-time-vX.Y.Z.zip`, both with the version stamped in. Every PR's
test run also builds the exe, so you can download it from the run's artifacts and try it first.
For work pushed straight to `main`, run the **release** workflow by hand from the Actions tab.
Tags are the source of truth for versions; the first release uses `__version__` (0.1.0).

## Status

Early development. Windows 10/11 only.

## License

[MIT](LICENSE)
