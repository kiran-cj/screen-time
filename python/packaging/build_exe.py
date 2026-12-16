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
APP_NAME = "Screen Time"
"""What Windows shows for the exe (search, Task Manager, file properties), not "ScreenTime.exe"."""


def version_info(version: str) -> str:
    """A PyInstaller --version-file: the exe's FileDescription and ProductName are "Screen Time"."""
    nums = [int(n) for n in version.split(".")[:3]]
    nums += [0] * (4 - len(nums))
    t = tuple(nums)
    strings = {
        "CompanyName": "kiran-cj",
        "FileDescription": APP_NAME,
        "FileVersion": version,
        "InternalName": "ScreenTime",
        "LegalCopyright": "Copyright (c) 2026 kiran-cj",
        "OriginalFilename": "ScreenTime.exe",
        "ProductName": APP_NAME,
        "ProductVersion": version,
    }
    table = ",\n          ".join(f"StringStruct({k!r}, {v!r})" for k, v in strings.items())
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
          {table}])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def current_version() -> str:
    """screentime.__version__, read from the source (the release workflow stamps it first)."""
    text = (PYTHON_DIR / "screentime" / "__init__.py").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise RuntimeError("no __version__ in screentime/__init__.py")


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
    version_file = work / "version_info.txt"
    version_file.write_text(version_info(current_version()), encoding="utf-8")
    PyInstaller.__main__.run([
        str(HERE / "ScreenTime.py"),
        "--name", "ScreenTime",
        "--onefile",
        "--windowed",  # no console window; `report` opens its own
        "--noconfirm",
        "--clean",
        "--icon", str(icon),
        "--version-file", str(version_file),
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
