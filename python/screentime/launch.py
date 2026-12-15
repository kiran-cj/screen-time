"""How the app starts copies of itself: the window, the report, and Start with Windows.

From source it runs ``python -m screentime ...``. Built into ScreenTime.exe (PyInstaller, see
``packaging/``) it runs the exe itself with the same arguments. No Windows calls here, so the
choice is tested on any OS.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    """True inside the PyInstaller-built ScreenTime.exe."""
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """Where the exe unpacked its bundled files (the schema)."""
    return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))


def package_root() -> Path:
    """The folder holding the ``screentime`` package when running from source."""
    return Path(__file__).resolve().parents[1]


def interpreter(console: bool) -> Path:
    """python.exe when a console is wanted, else pythonw.exe when it exists."""
    python = Path(sys.executable)
    if console:
        if python.name.lower() == "pythonw.exe":
            return python.with_name("python.exe")
        return python
    pythonw = python.with_name("pythonw.exe")
    return pythonw if pythonw.exists() else python


def self_command(args: list[str], console: bool = False) -> list[str]:
    """The command line that runs ``screentime`` with ``args``."""
    if is_frozen():
        return [sys.executable, *args]
    return [str(interpreter(console)), "-m", "screentime", *args]


def child_env() -> dict[str, str]:
    """The environment for a copy started by :func:`self_command`."""
    env = dict(os.environ)
    if is_frozen():
        # A one-file exe started from another one would otherwise share its parent's unpacked
        # folder, which is deleted when the parent quits.
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    else:
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(package_root()), env.get("PYTHONPATH")]))
    return env
