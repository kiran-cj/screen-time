"""The app's checker icon (Windows only), made in memory so no .ico file has to ship."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from .ui_logic import ICON_ACCENT as ACCENT
from .ui_logic import checker_pixels

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wintypes.BOOL), ("xHotspot", wintypes.DWORD), ("yHotspot", wintypes.DWORD),
                ("hbmMask", wintypes.HBITMAP), ("hbmColor", wintypes.HBITMAP)]


gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.CreateBitmap.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
gdi32.CreateBitmap.restype = wintypes.HBITMAP
gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
gdi32.DeleteObject.restype = wintypes.BOOL
user32.CreateIconIndirect.argtypes = [ctypes.POINTER(ICONINFO)]
user32.CreateIconIndirect.restype = wintypes.HICON


def make_icon(size: int = 32) -> int:
    """An HICON of the checker, ``size`` px square, with real alpha."""
    header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), size, -size, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    color = gdi32.CreateDIBSection(None, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    if not color:
        return 0
    r, g, b = ACCENT
    buf = (ctypes.c_uint32 * (size * size)).from_address(bits.value)
    for i, on in enumerate(checker_pixels(size)):
        buf[i] = (0xFF << 24 | r << 16 | g << 8 | b) if on else 0
    zeros = ctypes.create_string_buffer(((size + 15) // 16) * 2 * size)  # rows are WORD-aligned
    mask = gdi32.CreateBitmap(size, size, 1, 1, zeros)
    info = ICONINFO(True, 0, 0, mask, color)
    icon = user32.CreateIconIndirect(ctypes.byref(info))
    gdi32.DeleteObject(mask)
    gdi32.DeleteObject(color)
    return icon or 0


def icon_from_rgba(img) -> int:
    """An HICON from an :class:`~screentime.iconimage.Rgba` (straight alpha, as icons want)."""
    w, h = img.width, img.height
    header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    color = gdi32.CreateDIBSection(None, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    if not color:
        return 0
    bgra = bytearray(img.data)
    bgra[0::4], bgra[2::4] = img.data[2::4], img.data[0::4]
    ctypes.memmove(bits.value, bytes(bgra), len(bgra))
    zeros = ctypes.create_string_buffer(((w + 15) // 16) * 2 * h)
    mask = gdi32.CreateBitmap(w, h, 1, 1, zeros)
    info = ICONINFO(True, 0, 0, mask, color)
    icon = user32.CreateIconIndirect(ctypes.byref(info))
    gdi32.DeleteObject(mask)
    gdi32.DeleteObject(color)
    return icon or 0
