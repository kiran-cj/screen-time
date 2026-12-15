"""Entry point.

    python -m screentime                  run the tracker in the tray (use pythonw for no console)
    python -m screentime report [--date]  print a day's report
    python -m screentime window           open the Screen Time window (the tray's double-click)
    python -m screentime autostart on|off start the tracker when you sign in
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

from .config import default_db_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="screentime", description="Lightweight screen time tracker")
    parser.add_argument("--db", type=Path, default=default_db_path(), help="database file")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("run", help="run the tracker (default)")
    rep = sub.add_parser("report", help="print a day's report")
    rep.add_argument("--date", type=date.fromisoformat, default=date.today(), help="YYYY-MM-DD")
    rep.add_argument("--db", type=Path, default=argparse.SUPPRESS, help="database file")
    rep.add_argument("--wait", action="store_true", help=argparse.SUPPRESS)
    win = sub.add_parser("window", help="open the Screen Time window")
    win.add_argument("--db", type=Path, default=argparse.SUPPRESS, help="database file")
    auto = sub.add_parser("autostart", help="start the tracker when you sign in to Windows")
    auto.add_argument("mode", choices=["on", "off"])
    args = parser.parse_args(argv)

    if args.command in ("report", "autostart"):
        _ensure_console()
    if args.command == "report":
        return _report(args.db, args.date, args.wait)
    if args.command == "autostart":
        return _autostart(args.mode == "on")
    if args.command == "window":
        return _window(args.db)
    return _run(args.db)


def _ensure_console() -> None:
    """Give the windowed ScreenTime.exe a console to print to; from source there already is one."""
    if sys.platform != "win32" or sys.stdout is not None:
        return
    import ctypes

    ctypes.windll.kernel32.AllocConsole()
    sys.stdout = sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
    sys.stdin = open("CONIN$", encoding="utf-8", errors="replace")


def _run(db: Path) -> int:
    if sys.platform != "win32":
        print("The tracker runs on Windows only. `screentime report` works anywhere.", file=sys.stderr)
        return 1
    from .app import App
    from .platform_win import WindowsHost, acquire_single_instance
    from .storage import Storage

    db.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=db.with_suffix(".log"),
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not acquire_single_instance():
        print("Screen Time is already running.", file=sys.stderr)
        return 1
    try:
        from . import autostart

        if autostart.refresh():
            logging.warning("Updated the Start with Windows entry to %s", autostart.command())
    except OSError:
        logging.exception("Could not check the Start with Windows entry")
    try:
        WindowsHost(App(Storage(db))).run()
    except Exception:
        # Under pythonw there is no console, so without this a crash at sign-in leaves no trace.
        logging.exception("The tracker stopped with an error")
        raise
    return 0


def _window(db: Path) -> int:
    if sys.platform != "win32":
        print("The window is Windows only. `screentime report` works anywhere.", file=sys.stderr)
        return 1
    from .window import run_window

    db.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=db.with_name("window.log"),
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return run_window(db)
    except Exception:
        logging.exception("The window stopped with an error")
        raise


def _report(db: Path, day: date, wait: bool) -> int:
    import sqlite3

    from .report import build_report, format_report

    if not db.exists():
        print(f"No data yet: {db} does not exist.")
    else:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            print(format_report(build_report(conn, day)))
        finally:
            conn.close()
    if wait:
        input("\nPress Enter to close.")
    return 0


def _autostart(enable: bool) -> int:
    if sys.platform != "win32":
        print("Autostart is Windows only.", file=sys.stderr)
        return 1
    from . import autostart

    autostart.set_enabled(enable)
    print(f"Autostart on: {autostart.command()}" if enable else "Autostart off.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
