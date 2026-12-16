"""Custom app icons: crop, shrink, pixel style, rounded corners, and a tiny PNG codec.

Pure Python and platform-free so the window and the tests share it. Images are :class:`Rgba`:
straight (not premultiplied) 8-bit RGBA rows, top row first.

An icon is made once, when the user presses Apply, and stored as a small PNG (``ICON_PX``
square, a few KB). The source image the user dropped is kept too, shrunk to at most
``SOURCE_PX`` on its long side, so the icon panel can be opened again with the same crop.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field

ICON_PX = 64
"""Stored icon size. The window draws icons at 16 to 32 logical px, so up to 64 device px."""
SOURCE_PX = 256
"""Long side of the kept source image."""
PIXEL_GRID = 16
"""Pixel style: the icon is this many pixels across, each a flat square."""
PIXEL_COLORS = 16
"""Pixel style: at most this many colours."""
ROUND = 0.22
"""Rounded corners: radius as a share of the icon's side."""
MAX_BYTES = 20 * 1024 * 1024
"""Biggest image file accepted."""

SMOOTH, PIXEL = "smooth", "pixel"
TOO_LARGE = "Image too large"
UNREADABLE = "Can't read this image"


@dataclass(eq=False)
class Rgba:
    width: int
    height: int
    data: bytes
    """``width * height * 4`` bytes, RGBA, top row first."""
    cache: dict = field(default_factory=dict, repr=False)
    """Backends keep their own handle for this image here (e.g. a GDI+ bitmap)."""

    def __post_init__(self) -> None:
        if len(self.data) != self.width * self.height * 4:
            raise ValueError("pixel data does not match the size")

    def pixel(self, x: int, y: int) -> tuple[int, int, int, int]:
        i = (y * self.width + x) * 4
        return tuple(self.data[i: i + 4])


@dataclass(frozen=True)
class Crop:
    """A square in source pixels."""

    x: int
    y: int
    side: int

    def text(self) -> str:
        return f"{self.x},{self.y},{self.side}"

    @staticmethod
    def parse(s: str | None) -> Crop | None:
        try:
            x, y, side = (int(v) for v in (s or "").split(","))
        except ValueError:
            return None
        return Crop(x, y, side)


def default_crop(img: Rgba) -> Crop:
    """The biggest centred square."""
    side = min(img.width, img.height)
    return Crop((img.width - side) // 2, (img.height - side) // 2, side)


def clamp_crop(img: Rgba, crop: Crop, min_side: int = 8) -> Crop:
    side = max(min(min_side, img.width, img.height), min(crop.side, img.width, img.height))
    x = max(0, min(crop.x, img.width - side))
    y = max(0, min(crop.y, img.height - side))
    return Crop(x, y, side)


# ------------------------------------------------------------------ resampling


def _weights(src: int, dst: int, start: float = 0.0,
             span: float | None = None) -> list[list[tuple[int, float]]]:
    """Box (area) weights mapping ``span`` source pixels from ``start`` onto ``dst`` pixels."""
    span = src if span is None else span
    step = span / dst
    out = []
    for i in range(dst):
        a = start + i * step
        b = a + step
        taps = []
        j = int(a)
        while j < b and j < src:
            w = min(b, j + 1) - max(a, j)
            if w > 1e-9:
                taps.append((j, w / step))
            j += 1
        if not taps:  # past the edge
            taps.append((min(src - 1, int(a)), 1.0))
        out.append(taps)
    return out


def resize(img: Rgba, width: int, height: int, region: tuple[float, float, float, float] | None = None,
           smooth: bool = True) -> Rgba:
    """Scale ``region`` (x, y, w, h in source px; default the whole image) to ``width x height``.

    Smooth averages every source pixel each output pixel covers (alpha-weighted, so transparent
    pixels don't darken edges). Not smooth picks the nearest pixel.
    """
    rx, ry, rw, rh = region or (0, 0, img.width, img.height)
    src, sw = img.data, img.width
    if not smooth:
        out = bytearray(width * height * 4)
        xs = [min(img.width - 1, int(rx + (i + 0.5) * rw / width)) for i in range(width)]
        for y in range(height):
            sy = min(img.height - 1, int(ry + (y + 0.5) * rh / height))
            row = sy * sw
            o = y * width * 4
            for x in xs:
                i = (row + x) * 4
                out[o: o + 4] = src[i: i + 4]
                o += 4
        return Rgba(width, height, bytes(out))
    wx = _weights(img.width, width, rx, rw)
    wy = _weights(img.height, height, ry, rh)
    # Premultiply once, as floats per channel.
    a = src[3::4]
    pr = [c * al for c, al in zip(src[0::4], a, strict=True)]
    pg = [c * al for c, al in zip(src[1::4], a, strict=True)]
    pb = [c * al for c, al in zip(src[2::4], a, strict=True)]
    pa = list(a)
    rows_needed = sorted({j for taps in wy for j, _ in taps})
    # Horizontal pass, only on the rows the vertical pass reads.
    hrows: dict[int, tuple[list[float], list[float], list[float], list[float]]] = {}
    for sy in rows_needed:
        base = sy * sw
        r_, g_, b_, a_ = [], [], [], []
        for taps in wx:
            sr = sg = sb = sa = 0.0
            for j, w in taps:
                k = base + j
                sr += pr[k] * w
                sg += pg[k] * w
                sb += pb[k] * w
                sa += pa[k] * w
            r_.append(sr)
            g_.append(sg)
            b_.append(sb)
            a_.append(sa)
        hrows[sy] = (r_, g_, b_, a_)
    out = bytearray(width * height * 4)
    o = 0
    for taps in wy:
        for x in range(width):
            sr = sg = sb = sa = 0.0
            for j, w in taps:
                r_, g_, b_, a_ = hrows[j]
                sr += r_[x] * w
                sg += g_[x] * w
                sb += b_[x] * w
                sa += a_[x] * w
            if sa > 0.5:
                out[o] = min(255, round(sr / sa))
                out[o + 1] = min(255, round(sg / sa))
                out[o + 2] = min(255, round(sb / sa))
                out[o + 3] = min(255, round(sa))
            o += 4
    return Rgba(width, height, bytes(out))


def fit_source(img: Rgba, longest: int = SOURCE_PX) -> Rgba:
    """Shrink so the long side is at most ``longest`` (never enlarges)."""
    big = max(img.width, img.height)
    if big <= longest:
        return img
    w = max(1, round(img.width * longest / big))
    h = max(1, round(img.height * longest / big))
    return resize(img, w, h)


# ------------------------------------------------------------------ styles


def _quantize(pixels: list[tuple[int, int, int]], n: int) -> list[tuple[int, int, int]]:
    """Median cut: up to ``n`` colours that stand for ``pixels``."""
    boxes = [list(pixels)]
    while len(boxes) < n:
        best, axis, spread = None, 0, 0
        for bi, box in enumerate(boxes):
            if len(box) < 2:
                continue
            for ax in range(3):
                vals = [p[ax] for p in box]
                s = max(vals) - min(vals)
                if s > spread:
                    best, axis, spread = bi, ax, s
        if best is None or spread == 0:
            break
        box = sorted(boxes.pop(best), key=lambda p: p[axis])
        mid = len(box) // 2
        boxes += [box[:mid], box[mid:]]
    return [tuple(round(sum(p[i] for p in box) / len(box)) for i in range(3)) for box in boxes if box]


def pixelate(img: Rgba, grid: int = PIXEL_GRID, colors: int = PIXEL_COLORS) -> Rgba:
    """A ``grid`` x ``grid`` image with at most ``colors`` colours and on/off transparency."""
    small = resize(img, grid, grid) if (img.width, img.height) != (grid, grid) else img
    d = small.data
    px = [(d[i], d[i + 1], d[i + 2], d[i + 3]) for i in range(0, len(d), 4)]
    solid = [p[:3] for p in px if p[3] >= 128]
    palette = _quantize(solid, colors) if solid else [(0, 0, 0)]
    out = bytearray()
    for r, g, b, a in px:
        if a < 128:
            out += b"\0\0\0\0"
            continue
        c = min(palette, key=lambda q: (q[0] - r) ** 2 + (q[1] - g) ** 2 + (q[2] - b) ** 2)
        out += bytes((c[0], c[1], c[2], 255))
    return Rgba(grid, grid, bytes(out))


def round_corners(img: Rgba, radius: float = ROUND) -> Rgba:
    """Fade out the corners outside a rounded square (4x4 samples per pixel for soft edges)."""
    w, h = img.width, img.height
    r = radius * min(w, h)
    out = bytearray(img.data)
    for y in range(h):
        for x in range(w):
            cx = r if x < r else (w - r if x >= w - r else None)
            cy = r if y < r else (h - r if y >= h - r else None)
            if cx is None or cy is None:
                continue
            inside = 0
            for sy in range(4):
                for sx in range(4):
                    dx = x + (sx + 0.5) / 4 - cx
                    dy = y + (sy + 0.5) / 4 - cy
                    if dx * dx + dy * dy <= r * r:
                        inside += 1
            i = (y * w + x) * 4 + 3
            out[i] = out[i] * inside // 16
    return Rgba(w, h, bytes(out))


def make_icon(source: Rgba, crop: Crop, style: str = SMOOTH, rounded: bool = False,
              px: int = ICON_PX) -> Rgba:
    """The finished icon, ``px`` square."""
    crop = clamp_crop(source, crop)
    region = (crop.x, crop.y, crop.side, crop.side)
    if style == PIXEL:
        grid = pixelate(resize(source, PIXEL_GRID, PIXEL_GRID, region))
        icon = resize(grid, px, px, smooth=False)
    else:
        icon = resize(source, px, px, region)
    return round_corners(icon) if rounded else icon


def at_size(icon: Rgba, px: int, style: str = SMOOTH) -> Rgba:
    """The stored icon at the size the screen needs: blended for Smooth, hard pixels for Pixel."""
    if px == icon.width:
        return icon
    return resize(icon, px, px, smooth=style != PIXEL)


# ------------------------------------------------------------------ PNG


def encode_png(img: Rgba) -> bytes:
    """An 8-bit RGBA PNG (no filtering; zlib does the work)."""
    def chunk(kind: bytes, body: bytes) -> bytes:
        crc = zlib.crc32(kind + body) & 0xFFFFFFFF
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc)

    stride = img.width * 4
    raw = b"".join(b"\0" + img.data[y * stride: (y + 1) * stride] for y in range(img.height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", img.width, img.height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def decode_png(blob: bytes) -> Rgba:
    """Read an 8-bit RGBA or RGB, non-interlaced PNG (what :func:`encode_png` writes, and more)."""
    if blob[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, head = 8, b"", None
    while pos < len(blob):
        n, kind = struct.unpack(">I4s", blob[pos: pos + 8])
        body = blob[pos + 8: pos + 8 + n]
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
        pos += 12 + n
    if head is None:
        raise ValueError("PNG has no header")
    w, h, depth, ctype, _, _, interlace = head
    if depth != 8 or ctype not in (2, 6) or interlace:
        raise ValueError("unsupported PNG")
    bpp = 4 if ctype == 6 else 3
    raw = zlib.decompress(idat)
    stride = w * bpp
    prev = bytearray(stride)
    out = bytearray()
    for y in range(h):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1: (y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                line[i] = (line[i] + _paeth(a, b, c)) & 255
        prev = line
        if bpp == 4:
            out += line
        else:
            for i in range(0, stride, 3):
                out += line[i: i + 3] + b"\xff"
    return Rgba(w, h, bytes(out))
