"""Entry point.

    python -m screentime                  run the tracker in the tray (use pythonw for no console)
    python -m screentime report [--date]  print a day's report
    python -m screentime window           open the Screen Time window (the tray's double-click)
    python -m screentime autostart on|off start the tracker when you sign in
    python -m screentime debug on|off     write every raw tracking event to screentime-debug.log
    python -m screentime report --raw     print a day's spans and state changes one by one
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
    run = sub.add_parser("run", help="run the tracker (default)")
    run.add_argument("--db", type=Path, default=argparse.SUPPRESS, help="database file")
    run.add_argument("--after-update", action="store_true", help=argparse.SUPPRESS)
    run.add_argument("--open-window", action="store_true", help=argparse.SUPPRESS)
    run.add_argument("--debug", action="store_true", help="write the debug log this run")
    rep = sub.add_parser("report", help="print a day's report")
    rep.add_argument("--date", type=date.fromisoformat, default=date.today(), help="YYYY-MM-DD")
    rep.add_argument("--db", type=Path, default=argparse.SUPPRESS, help="database file")
    rep.add_argument("--wait", action="store_true", help=argparse.SUPPRESS)
    rep.add_argument("--raw", action="store_true", help="list every span and state change")
    win = sub.add_parser("window", help="open the Screen Time window")
    win.add_argument("--db", type=Path, default=argparse.SUPPRESS, help="database file")
    auto = sub.add_parser("autostart", help="start the tracker when you sign in to Windows")
    auto.add_argument("mode", choices=["on", "off"])
    dbg = sub.add_parser("debug", help="log every raw tracking event, for finding tracking bugs")
    dbg.add_argument("mode", choices=["on", "off"])
    dbg.add_argument("--db", type=Path, default=argparse.SUPPRESS, help="database file")
    args = parser.parse_args(argv)

    new_console = False
    if args.command in ("report", "autostart", "debug"):
        new_console = _ensure_console()
    if args.command == "report":
        return _report(args.db, args.date, args.wait or new_console, args.raw)
    if args.command == "debug":
        return _debug(args.db, args.mode == "on", wait=new_console)
    if args.command == "autostart":
        return _autostart(args.mode == "on")
    if args.command == "window":
        return _window(args.db)
    return _run(args.db, getattr(args, "after_update", False), getattr(args, "open_window", False),
                getattr(args, "debug", False))


def _ensure_console() -> bool:
    """Give the windowed ScreenTime.exe a console to print to; from source there already is one.
    True if it opened a new console window (which closes as soon as the command ends)."""
    if sys.platform != "win32" or sys.stdout is not None:
        return False
    import ctypes

    ctypes.windll.kernel32.AllocConsole()
    sys.stdout = sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
    sys.stdin = open("CONIN$", encoding="utf-8", errors="replace")
    return True


def _run(db: Path, after_update: bool = False, open_window: bool = False, debug: bool = False) -> int:
    if sys.platform != "win32":
        print("The tracker runs on Windows only. `screentime report` works anywhere.", file=sys.stderr)
        return 1
    from .app import App
    from .platform_win import WindowsHost, acquire_single_instance
    from .storage import Storage

    db.parent.mkdir(parents=True, exist_ok=True)
    # Started by an update: the old tracker is still closing, so wait for it.
    if not acquire_single_instance(wait_s=30 if after_update else 0):
        if after_update:
            print("Screen Time is already running.", file=sys.stderr)
            return 1
        # Already tracking (started again from the Start menu or the exe): show the window.
        return _window(db)
    logging.basicConfig(
        filename=db.with_suffix(".log"),
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    _clean_up_update()
    _start_menu_shortcut(db)
    try:
        from . import autostart

        if autostart.refresh():
            logging.warning("Updated the Start with Windows entry to %s", autostart.command())
    except OSError:
        logging.exception("Could not check the Start with Windows entry")
    try:
        WindowsHost(App(Storage(db)), open_window=open_window, debug=debug).run()
    except Exception:
        # Under pythonw there is no console, so without this a crash at sign-in leaves no trace.
        logging.exception("The tracker stopped with an error")
        raise
    return 0


def _start_menu_shortcut(db: Path) -> None:
    """ScreenTime.exe only: a "Screen Time" Start menu entry, so Windows search shows that name."""
    from . import launch

    if not launch.is_frozen():
        return
    from .shortcut import ensure

    try:
        ensure(Path(sys.executable), db)
    except Exception:  # noqa: BLE001 - a missing shortcut must never stop the tracker
        logging.exception("Could not check the Start menu shortcut")


def _clean_up_update() -> None:
    """Delete the exe an update replaced. It may take a moment to be released after its process
    exits, so this retries on a short-lived thread."""
    from . import launch

    if not launch.is_frozen():
        return
    import threading
    import time

    from .updates import clean_up

    exe = Path(sys.executable)

    def work() -> None:
        for _ in range(20):
            if clean_up(exe):
                return
            time.sleep(1)
        logging.warning("Could not remove the previous version beside %s", exe)

    threading.Thread(target=work, name="screentime-cleanup", daemon=True).start()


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


def _debug(db: Path, on: bool, wait: bool = False) -> int:
    """Save the debug log setting, and tell a running tracker so it starts or stops at once."""
    from . import debuglog
    from .storage import Storage

    db.parent.mkdir(parents=True, exist_ok=True)
    storage = Storage(db)
    try:
        storage.set_meta(debuglog.META_KEY, "1" if on else "0")
        storage.conn.commit()
    finally:
        storage.close()
    told = False
    if sys.platform == "win32":
        from .platform_win import DEBUG_MESSAGE, WindowsHost, user32

        hwnd = user32.FindWindowW(WindowsHost.CLASS_NAME, None)
        if hwnd:
            told = bool(user32.PostMessageW(hwnd, user32.RegisterWindowMessageW(DEBUG_MESSAGE),
                                            1 if on else 0, 0))
    log = debuglog.log_path(db)
    if on:
        print(f"Debug log on. It is written to:\n  {log}")
        print("The running tracker started writing it now." if told
              else "It starts when Screen Time next starts.")
    else:
        print("Debug log off." + (" The running tracker stopped writing it." if told else ""))
        print(f"The log so far stays at {log} until you delete it.")
    if wait:
        input("\nPress Enter to close.")
    return 0


def _report(db: Path, day: date, wait: bool, raw: bool = False) -> int:
    import sqlite3

    from .report import build_report, format_raw, format_report

    if not db.exists():
        print(f"No data yet: {db} does not exist.")
    else:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            print(format_raw(conn, day) if raw else format_report(build_report(conn, day)))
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
