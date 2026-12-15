"""Build ScreenTime.exe, a single-file Windows app, with PyInstaller (Windows only).

    pip install pyinstaller
    python packaging/build_exe.py            # from python/; writes dist/ScreenTime.exe

The exe bundles Python, the screentime package and the shared schema. PyInstaller is only
needed to build it; the app itself still has no dependencies.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYTHON_DIR = HERE.parent
REPO = PYTHON_DIR.parent


def main() -> int:
    if sys.platform != "win32":
        print("ScreenTime.exe can only be built on Windows.", file=sys.stderr)
        return 1
    import PyInstaller.__main__

    work = PYTHON_DIR / "build" / "exe"
    work.mkdir(parents=True, exist_ok=True)
    icon = work / "ScreenTime.ico"
    sys.path.insert(0, str(HERE))
    from make_icon import ico

    icon.write_bytes(ico())
    PyInstaller.__main__.run([
        str(HERE / "ScreenTime.py"),
        "--name", "ScreenTime",
        "--onefile",
        "--windowed",  # no console window; `report` opens its own
        "--noconfirm",
        "--clean",
        "--icon", str(icon),
        "--paths", str(PYTHON_DIR),
        "--collect-submodules", "screentime",
        "--add-data", f"{REPO / 'schema'}{os.pathsep}schema",
        "--distpath", str(PYTHON_DIR / "dist"),
        "--workpath", str(work),
        "--specpath", str(work),
    ])
    print(f"Built {PYTHON_DIR / 'dist' / 'ScreenTime.exe'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
