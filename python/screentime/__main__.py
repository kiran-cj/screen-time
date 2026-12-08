"""Entry point.

    python -m screentime                  run the tracker in the tray (use pythonw for no console)
    python -m screentime report [--date]  print a day's report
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
    auto = sub.add_parser("autostart", help="start the tracker when you sign in to Windows")
    auto.add_argument("mode", choices=["on", "off"])
    args = parser.parse_args(argv)

    if args.command == "report":
        return _report(args.db, args.date, args.wait)
    if args.command == "autostart":
        return _autostart(args.mode == "on")
    return _run(args.db)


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
    WindowsHost(App(Storage(db))).run()
    return 0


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
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    command = f'"{pythonw if pythonw.exists() else python}" -m screentime'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        if enable:
            winreg.SetValueEx(key, "ScreenTime", 0, winreg.REG_SZ, command)
            print(f"Autostart on: {command}")
        else:
            try:
                winreg.DeleteValue(key, "ScreenTime")
            except FileNotFoundError:
                pass
            print("Autostart off.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
