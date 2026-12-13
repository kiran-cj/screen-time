"""Start the tracker when the user signs in, through the per-user Run registry key.

A Run key entry rather than a Windows service: services cannot see the user's desktop, so
they cannot receive foreground or session events.
"""

from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "ScreenTime"


def command() -> str:
    """The command line to register: this interpreter's pythonw, so no console window opens.

    Windows starts Run key entries with ``C:\\Windows\\System32`` as the working directory, so
    ``-m screentime`` only finds the package when it is pip-installed into this interpreter.
    The command therefore puts the package's own folder on ``sys.path`` first, which works
    whether or not it was installed, and from any working directory.
    """
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else python
    # A path with an apostrophe makes repr() use double quotes; escape them for the command line.
    code = launch_code().replace('"', '\\"')
    return f'"{exe}" -c "{code}"'


def launch_code() -> str:
    """Python code that starts the tracker from any working directory."""
    package_root = Path(__file__).resolve().parents[1]
    return (
        f"import sys; sys.path.insert(0, {str(package_root)!r}); "
        "from screentime.__main__ import main; sys.exit(main())"
    )


def is_enabled() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
        return True
    except FileNotFoundError:
        return False


def registered_command() -> str | None:
    """The command currently in the Run key, or None when autostart is off."""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, VALUE_NAME)[0]
    except FileNotFoundError:
        return None


def refresh() -> bool:
    """Rewrite a stale Run key entry so it matches :func:`command`; True if it changed.

    Entries written by older versions, or by an interpreter that has since moved, keep
    showing in Task Manager's Startup apps but fail silently at sign-in.
    """
    current = registered_command()
    if current is None or current == command():
        return False
    set_enabled(True)
    return True


def set_enabled(enable: bool) -> None:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enable:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                pass
