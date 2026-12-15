"""Entry point PyInstaller freezes into ScreenTime.exe (see build_exe.py)."""

import sys

from screentime.__main__ import main

sys.exit(main())
