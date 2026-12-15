"""Write the checker icon as a .ico file for ScreenTime.exe, using only the standard library.

    python packaging/make_icon.py out.ico
"""

from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from screentime.ui_logic import ICON_ACCENT, checker_pixels  # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256)


def png(size: int) -> bytes:
    """The checker at ``size`` px as an RGBA PNG."""
    r, g, b = ICON_ACCENT
    on, off = bytes((r, g, b, 255)), bytes(4)
    lit = checker_pixels(size)
    rows = b"".join(
        b"\x00" + b"".join(on if lit[y * size + x] else off for x in range(size)) for y in range(size)
    )

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 9))
            + chunk(b"IEND", b""))


def ico(sizes: tuple[int, ...] = SIZES) -> bytes:
    """An .ico holding one PNG image per size (Windows Vista and later read PNG entries)."""
    images = [png(s) for s in sizes]
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for size, data in zip(sizes, images, strict=True):
        dim = 0 if size >= 256 else size  # 0 means 256 in an icon directory entry
        out += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return out + b"".join(images)


if __name__ == "__main__":
    Path(sys.argv[1]).write_bytes(ico())
