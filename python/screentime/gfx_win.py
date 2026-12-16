"""GDI+ and GDI drawing for the Screen Time window (Windows only).

Shapes go through the GDI+ flat API for antialiasing. Text goes through classic GDI
``DrawTextW`` (crisp ClearType Tahoma), reached through ``GdipGetDC``. Only ``ctypes``.
"""

from __future__ import annotations

import ctypes
import weakref
from ctypes import wintypes

from .gfx import Canvas, Font

gdiplus = ctypes.WinDLL("gdiplus")
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)

P = ctypes.c_void_p
F = ctypes.c_float
I = ctypes.c_int  # noqa: E741 - matches the Win32 name


class GdiplusStartupInput(ctypes.Structure):
    _fields_ = [("GdiplusVersion", ctypes.c_uint32), ("DebugEventCallback", P),
                ("SuppressBackgroundThread", wintypes.BOOL), ("SuppressExternalCodecs", wintypes.BOOL)]


class PointF(ctypes.Structure):
    _fields_ = [("X", F), ("Y", F)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


def _declare() -> None:
    U32 = ctypes.c_uint32
    sigs = [
        ("GdiplusStartup", [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(GdiplusStartupInput), P]),
        ("GdipCreateFromHDC", [wintypes.HDC, ctypes.POINTER(P)]),
        ("GdipDeleteGraphics", [P]),
        ("GdipSetSmoothingMode", [P, I]),
        ("GdipSetPixelOffsetMode", [P, I]),
        ("GdipCreateSolidFill", [U32, ctypes.POINTER(P)]),
        ("GdipDeleteBrush", [P]),
        ("GdipCreatePen1", [U32, F, I, ctypes.POINTER(P)]),
        ("GdipDeletePen", [P]),
        ("GdipSetPenDashStyle", [P, I]),
        ("GdipSetPenDashArray", [P, ctypes.POINTER(F), I]),
        ("GdipSetPenStartCap", [P, I]),
        ("GdipSetPenEndCap", [P, I]),
        ("GdipSetPenLineJoin", [P, I]),
        ("GdipFillRectangle", [P, P, F, F, F, F]),
        ("GdipFillEllipse", [P, P, F, F, F, F]),
        ("GdipDrawEllipse", [P, P, F, F, F, F]),
        ("GdipDrawLine", [P, P, F, F, F, F]),
        ("GdipDrawLines", [P, P, ctypes.POINTER(PointF), I]),
        ("GdipFillPolygon", [P, P, ctypes.POINTER(PointF), I, I]),
        ("GdipCreatePath", [I, ctypes.POINTER(P)]),
        ("GdipDeletePath", [P]),
        ("GdipAddPathArc", [P, F, F, F, F, F, F]),
        ("GdipAddPathLine", [P, F, F, F, F]),
        ("GdipClosePathFigure", [P]),
        ("GdipFillPath", [P, P, P]),
        ("GdipDrawPath", [P, P, P]),
        ("GdipSetClipRect", [P, F, F, F, F, I]),
        ("GdipResetClip", [P]),
        ("GdipGetDC", [P, ctypes.POINTER(wintypes.HDC)]),
        ("GdipReleaseDC", [P, wintypes.HDC]),
        ("GdipCreateBitmapFromHBITMAP", [wintypes.HBITMAP, P, ctypes.POINTER(P)]),
        ("GdipSaveImageToFile", [P, wintypes.LPCWSTR, ctypes.POINTER(GUID), P]),
        ("GdipDisposeImage", [P]),
        ("GdipCreateBitmapFromScan0", [I, I, I, I, P, ctypes.POINTER(P)]),
        ("GdipCreateBitmapFromStream", [P, ctypes.POINTER(P)]),
        ("GdipGetImageWidth", [P, ctypes.POINTER(U32)]),
        ("GdipGetImageHeight", [P, ctypes.POINTER(U32)]),
        ("GdipGetImageGraphicsContext", [P, ctypes.POINTER(P)]),
        ("GdipSetInterpolationMode", [P, I]),
        ("GdipSetCompositingMode", [P, I]),
        ("GdipDrawImageRect", [P, P, F, F, F, F]),
    ]
    for name, args in sigs:
        fn = getattr(gdiplus, name)
        fn.argtypes, fn.restype = args, ctypes.c_int

    H = wintypes.HANDLE
    D = wintypes.DWORD
    for fn, args, res in [
        (gdi32.CreateFontW, [I, I, I, I, I, D, D, D, D, D, D, D, D, wintypes.LPCWSTR], wintypes.HFONT),
        (gdi32.DeleteObject, [H], wintypes.BOOL),
        (gdi32.SelectObject, [wintypes.HDC, H], H),
        (gdi32.SetTextColor, [wintypes.HDC, wintypes.COLORREF], wintypes.COLORREF),
        (gdi32.SetBkMode, [wintypes.HDC, I], I),
        (gdi32.SetTextCharacterExtra, [wintypes.HDC, I], I),
        (gdi32.SaveDC, [wintypes.HDC], I),
        (gdi32.RestoreDC, [wintypes.HDC, I], wintypes.BOOL),
        (gdi32.IntersectClipRect, [wintypes.HDC, I, I, I, I], I),
        (gdi32.GetTextExtentPoint32W, [wintypes.HDC, wintypes.LPCWSTR, I, ctypes.POINTER(SIZE)],
         wintypes.BOOL),
        (gdi32.CreateCompatibleDC, [wintypes.HDC], wintypes.HDC),
        (gdi32.CreateCompatibleBitmap, [wintypes.HDC, I, I], wintypes.HBITMAP),
        (gdi32.DeleteDC, [wintypes.HDC], wintypes.BOOL),
        (user32.DrawTextW, [wintypes.HDC, wintypes.LPCWSTR, I, ctypes.POINTER(wintypes.RECT), wintypes.UINT],
         I),
        (user32.DrawIconEx, [wintypes.HDC, I, I, wintypes.HICON, I, I, wintypes.UINT, wintypes.HBRUSH,
                             wintypes.UINT], wintypes.BOOL),
        (user32.GetDC, [wintypes.HWND], wintypes.HDC),
        (user32.ReleaseDC, [wintypes.HWND, wintypes.HDC], I),
    ]:
        fn.argtypes, fn.restype = args, res


_declare()

_token = ctypes.c_size_t(0)


def startup() -> None:
    """Start GDI+ once per process."""
    if _token.value:
        return
    inp = GdiplusStartupInput(1, None, False, False)
    status = gdiplus.GdiplusStartup(ctypes.byref(_token), ctypes.byref(inp), None)
    if status != 0:
        raise OSError(f"GdiplusStartup failed: {status}")


SMOOTHING_ANTIALIAS = 4
PIXEL_OFFSET_HALF = 4
UNIT_PIXEL = 2
DASH_CUSTOM = 5
CAP_ROUND = 2
JOIN_ROUND = 2
TRANSPARENT = 1
DT_LEFT, DT_CENTER, DT_RIGHT = 0x0, 0x1, 0x2
DT_VCENTER, DT_SINGLELINE, DT_NOPREFIX, DT_NOCLIP = 0x4, 0x20, 0x800, 0x100
DI_NORMAL = 0x3
CLEARTYPE_QUALITY = 5
DEFAULT_CHARSET = 1
PNG_ENCODER = GUID(0x557CF406, 0x1A04, 0x11D3,
                   (ctypes.c_ubyte * 8)(0x9A, 0x73, 0x00, 0x00, 0xF8, 0x1E, 0xF3, 0x2E))


def _argb(color: str, alpha: float = 1.0) -> int:
    c = color.lstrip("#")
    a = round(255 * max(0.0, min(1.0, alpha)))
    return (a << 24) | int(c, 16)


def _colorref(color: str) -> int:
    c = color.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return r | (g << 8) | (b << 16)


class Fonts:
    """HFONTs for one scale, plus a memory DC for measuring text."""

    UI_FACE = "Tahoma"
    MONO_FACE = "Consolas"

    def __init__(self, scale: float) -> None:
        self.scale = scale
        self._fonts: dict[tuple, int] = {}
        self.dc = gdi32.CreateCompatibleDC(None)
        self._widths: dict[tuple, float] = {}

    def get(self, font: Font) -> int:
        key = (font.size, font.bold, font.mono)
        if key not in self._fonts:
            face = self.MONO_FACE if font.mono else self.UI_FACE
            self._fonts[key] = gdi32.CreateFontW(
                -round(font.size * self.scale), 0, 0, 0, 700 if font.bold else 400, 0, 0, 0,
                DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, face)
        return self._fonts[key]

    def measure_px(self, s: str, font: Font) -> float:
        key = (s, font)
        if key not in self._widths:
            if len(self._widths) > 4000:
                self._widths.clear()
            gdi32.SelectObject(self.dc, self.get(font))
            size = SIZE()
            gdi32.GetTextExtentPoint32W(self.dc, s, len(s), ctypes.byref(size))
            self._widths[key] = size.cx + round(font.spacing * self.scale) * len(s)
        return self._widths[key]

    def close(self) -> None:
        for h in self._fonts.values():
            gdi32.DeleteObject(h)
        self._fonts.clear()
        gdi32.DeleteDC(self.dc)


class GdipCanvas(Canvas):
    """Draws on ``hdc`` (normally a back buffer) at ``scale`` device pixels per logical pixel."""

    def __init__(self, hdc: int, fonts: Fonts, icons=None) -> None:
        self.hdc = hdc
        self.fonts = fonts
        self.scale = fonts.scale
        self.icons = icons
        self.g = P()
        status = gdiplus.GdipCreateFromHDC(hdc, ctypes.byref(self.g))
        if status != 0:
            raise OSError(f"GdipCreateFromHDC failed: {status}")
        gdiplus.GdipSetSmoothingMode(self.g, SMOOTHING_ANTIALIAS)
        gdiplus.GdipSetPixelOffsetMode(self.g, PIXEL_OFFSET_HALF)
        self._clips: list[tuple[float, float, float, float]] = []

    def close(self) -> None:
        gdiplus.GdipDeleteGraphics(self.g)

    # ------------------------------------------------------------- helpers

    def _brush(self, color, alpha):
        b = P()
        gdiplus.GdipCreateSolidFill(_argb(color, alpha), ctypes.byref(b))
        return b

    def _pen(self, color, width, alpha):
        pen = P()
        gdiplus.GdipCreatePen1(_argb(color, alpha), F(width * self.scale), UNIT_PIXEL, ctypes.byref(pen))
        return pen

    def _round_path(self, x, y, w, h, r, top_only=False):
        s = self.scale
        x, y, w, h, r = x * s, y * s, w * s, h * s, r * s
        r = min(r, w / 2, h / 2)
        d = 2 * r
        path = P()
        gdiplus.GdipCreatePath(0, ctypes.byref(path))
        gdiplus.GdipAddPathArc(path, x, y, d, d, 180, 90)
        gdiplus.GdipAddPathArc(path, x + w - d, y, d, d, 270, 90)
        if top_only:
            gdiplus.GdipAddPathLine(path, x + w, y + r, x + w, y + h)
            gdiplus.GdipAddPathLine(path, x + w, y + h, x, y + h)
        else:
            gdiplus.GdipAddPathArc(path, x + w - d, y + h - d, d, d, 0, 90)
            gdiplus.GdipAddPathArc(path, x, y + h - d, d, d, 90, 90)
        gdiplus.GdipClosePathFigure(path)
        return path

    # -------------------------------------------------------------- shapes

    def rect(self, x, y, w, h, color, alpha=1.0, radius=0.0, top_only=False):
        if w <= 0 or h <= 0:
            return
        brush = self._brush(color, alpha)
        if radius * self.scale < 0.5:
            s = self.scale
            gdiplus.GdipFillRectangle(self.g, brush, x * s, y * s, w * s, h * s)
        else:
            path = self._round_path(x, y, w, h, radius, top_only)
            gdiplus.GdipFillPath(self.g, brush, path)
            gdiplus.GdipDeletePath(path)
        gdiplus.GdipDeleteBrush(brush)

    def frame(self, x, y, w, h, color, radius=0.0, width=1.0, alpha=1.0):
        half = width / 2
        pen = self._pen(color, width, alpha)
        path = self._round_path(x + half, y + half, w - width, h - width, max(0.0, radius - half))
        gdiplus.GdipDrawPath(self.g, pen, path)
        gdiplus.GdipDeletePath(path)
        gdiplus.GdipDeletePen(pen)

    def circle(self, cx, cy, r, color, alpha=1.0):
        s = self.scale
        brush = self._brush(color, alpha)
        gdiplus.GdipFillEllipse(self.g, brush, (cx - r) * s, (cy - r) * s, 2 * r * s, 2 * r * s)
        gdiplus.GdipDeleteBrush(brush)

    def ring(self, cx, cy, r, color, width=1.0, alpha=1.0):
        s = self.scale
        pen = self._pen(color, width, alpha)
        r -= width / 2
        gdiplus.GdipDrawEllipse(self.g, pen, (cx - r) * s, (cy - r) * s, 2 * r * s, 2 * r * s)
        gdiplus.GdipDeletePen(pen)

    def line(self, x1, y1, x2, y2, color, width=1.0, dash=None, alpha=1.0):
        s = self.scale
        pen = self._pen(color, width, alpha)
        if dash:
            gdiplus.GdipSetPenDashStyle(pen, DASH_CUSTOM)
            arr = (F * 2)(dash[0] / width, dash[1] / width)
            gdiplus.GdipSetPenDashArray(pen, arr, 2)
        gdiplus.GdipDrawLine(self.g, pen, x1 * s, y1 * s, x2 * s, y2 * s)
        gdiplus.GdipDeletePen(pen)

    def _points(self, points):
        arr = (PointF * len(points))()
        for i, (x, y) in enumerate(points):
            arr[i].X, arr[i].Y = x * self.scale, y * self.scale
        return arr

    def polygon(self, points, color, alpha=1.0):
        brush = self._brush(color, alpha)
        gdiplus.GdipFillPolygon(self.g, brush, self._points(points), len(points), 0)
        gdiplus.GdipDeleteBrush(brush)

    def polyline(self, points, color, width=1.0, alpha=1.0):
        pen = self._pen(color, width, alpha)
        gdiplus.GdipSetPenStartCap(pen, CAP_ROUND)
        gdiplus.GdipSetPenEndCap(pen, CAP_ROUND)
        gdiplus.GdipSetPenLineJoin(pen, JOIN_ROUND)
        gdiplus.GdipDrawLines(self.g, pen, self._points(points), len(points))
        gdiplus.GdipDeletePen(pen)

    # ---------------------------------------------------------------- text

    def measure(self, s, font):
        return self.fonts.measure_px(s, font) / self.scale

    def _with_dc(self, fn) -> None:
        hdc = wintypes.HDC()
        if gdiplus.GdipGetDC(self.g, ctypes.byref(hdc)) != 0:
            return
        saved = gdi32.SaveDC(hdc)
        try:
            if self._clips:
                x, y, w, h = self._clips[-1]
                s = self.scale
                gdi32.IntersectClipRect(hdc, round(x * s), round(y * s),
                                        round((x + w) * s), round((y + h) * s))
            fn(hdc)
        finally:
            gdi32.RestoreDC(hdc, saved)
            gdiplus.GdipReleaseDC(self.g, hdc)

    def text(self, x, y, w, h, s, font, color, align="l"):
        if not s:
            return
        s = self.fit(s, font, w)
        sc = self.scale
        width = w if w is not None else self.measure(s, font) + 4
        rc = wintypes.RECT(round(x * sc), round(y * sc), round((x + width) * sc), round((y + h) * sc))
        flags = DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX | DT_NOCLIP
        flags |= {"l": DT_LEFT, "c": DT_CENTER, "r": DT_RIGHT}[align]

        def draw(hdc):
            gdi32.SelectObject(hdc, self.fonts.get(font))
            gdi32.SetTextColor(hdc, _colorref(color))
            gdi32.SetBkMode(hdc, TRANSPARENT)
            gdi32.SetTextCharacterExtra(hdc, round(font.spacing * sc))
            user32.DrawTextW(hdc, s, len(s), ctypes.byref(rc), flags)

        self._with_dc(draw)

    def icon(self, key, x, y, size):
        if self.icons is None:
            return False
        px = round(size * self.scale)
        hicon = self.icons(key, px)
        if not hicon:
            return False
        sc = self.scale
        self._with_dc(lambda hdc: user32.DrawIconEx(hdc, round(x * sc), round(y * sc), hicon, px, px, 0, None,
                                                   DI_NORMAL))
        return True

    def bitmap(self, img, x, y, w, h, smooth=True):
        bmp = rgba_bitmap(img)
        if not bmp:
            return
        sc = self.scale
        mode = INTERPOLATION_HQ_BICUBIC if smooth else INTERPOLATION_NEAREST
        gdiplus.GdipSetInterpolationMode(self.g, mode)
        gdiplus.GdipDrawImageRect(self.g, bmp, x * sc, y * sc, w * sc, h * sc)
        gdiplus.GdipSetInterpolationMode(self.g, INTERPOLATION_DEFAULT)

    # ---------------------------------------------------------------- clip

    def push_clip(self, x, y, w, h):
        self._clips.append((x, y, w, h))
        s = self.scale
        gdiplus.GdipSetClipRect(self.g, x * s, y * s, w * s, h * s, 0)

    def pop_clip(self):
        self._clips.pop()
        if self._clips:
            x, y, w, h = self._clips[-1]
            s = self.scale
            gdiplus.GdipSetClipRect(self.g, x * s, y * s, w * s, h * s, 0)
        else:
            gdiplus.GdipResetClip(self.g)


INTERPOLATION_DEFAULT = 0
INTERPOLATION_NEAREST = 5
INTERPOLATION_HQ_BICUBIC = 7
PIXEL_FORMAT_32BPP_ARGB = 0x26200A


def _bgra(data: bytes) -> bytearray:
    """RGBA <-> BGRA (the same swap both ways)."""
    out = bytearray(data)
    out[0::4], out[2::4] = data[2::4], data[0::4]
    return out


def rgba_bitmap(img) -> int:
    """A GDI+ bitmap of an :class:`~screentime.iconimage.Rgba`, made once and kept on the image."""
    bmp = img.cache.get("gdip")
    if bmp is None:
        buf = ctypes.create_string_buffer(bytes(_bgra(img.data)), len(img.data))
        handle = P()
        if gdiplus.GdipCreateBitmapFromScan0(img.width, img.height, img.width * 4, PIXEL_FORMAT_32BPP_ARGB,
                                             buf, ctypes.byref(handle)) != 0:
            img.cache["gdip"] = 0
            return 0
        bmp = img.cache["gdip"] = handle.value
        img.cache["gdip_buf"] = buf
        weakref.finalize(img, gdiplus.GdipDisposeImage, P(bmp))
    return bmp


def decode_image(stream: int, longest: int):
    """Read an image from an IStream (PNG, JPEG, BMP, GIF, ICO, TIFF) with GDI+, shrunk so its long
    side is at most ``longest``. Returns an :class:`~screentime.iconimage.Rgba`, or None if GDI+
    can't read it."""
    from .iconimage import Rgba

    src = P()
    if gdiplus.GdipCreateBitmapFromStream(P(stream), ctypes.byref(src)) != 0 or not src.value:
        return None
    try:
        w, h = ctypes.c_uint32(), ctypes.c_uint32()
        gdiplus.GdipGetImageWidth(src, ctypes.byref(w))
        gdiplus.GdipGetImageHeight(src, ctypes.byref(h))
        if not w.value or not h.value:
            return None
        k = min(1.0, longest / max(w.value, h.value))
        tw, th = max(1, round(w.value * k)), max(1, round(h.value * k))
        buf = ctypes.create_string_buffer(tw * th * 4)
        dst = P()
        made = gdiplus.GdipCreateBitmapFromScan0(tw, th, tw * 4, PIXEL_FORMAT_32BPP_ARGB, buf,
                                                 ctypes.byref(dst))
        if made != 0:
            return None
        g = P()
        ok = gdiplus.GdipGetImageGraphicsContext(dst, ctypes.byref(g)) == 0
        if ok:
            gdiplus.GdipSetInterpolationMode(g, INTERPOLATION_HQ_BICUBIC)
            gdiplus.GdipSetPixelOffsetMode(g, PIXEL_OFFSET_HALF)
            ok = gdiplus.GdipDrawImageRect(g, src, 0.0, 0.0, float(tw), float(th)) == 0
            gdiplus.GdipDeleteGraphics(g)
        gdiplus.GdipDisposeImage(dst)  # the pixels stay in buf
        return Rgba(tw, th, bytes(_bgra(buf.raw))) if ok else None
    finally:
        gdiplus.GdipDisposeImage(src)


class Surface:
    """An offscreen bitmap to paint into, then copy to the window (or save as PNG)."""

    def __init__(self, width_px: int, height_px: int) -> None:
        screen = user32.GetDC(None)
        self.dc = gdi32.CreateCompatibleDC(screen)
        self.bitmap = gdi32.CreateCompatibleBitmap(screen, width_px, height_px)
        user32.ReleaseDC(None, screen)
        self._old = gdi32.SelectObject(self.dc, self.bitmap)
        self.width, self.height = width_px, height_px

    def save_png(self, path: str) -> None:
        gdi32.SelectObject(self.dc, self._old)
        image = P()
        try:
            if gdiplus.GdipCreateBitmapFromHBITMAP(self.bitmap, None, ctypes.byref(image)) != 0:
                raise OSError("GdipCreateBitmapFromHBITMAP failed")
            status = gdiplus.GdipSaveImageToFile(image, str(path), ctypes.byref(PNG_ENCODER), None)
            gdiplus.GdipDisposeImage(image)
            if status != 0:
                raise OSError(f"GdipSaveImageToFile failed: {status}")
        finally:
            self._old = gdi32.SelectObject(self.dc, self.bitmap)

    def close(self) -> None:
        gdi32.SelectObject(self.dc, self._old)
        gdi32.DeleteObject(self.bitmap)
        gdi32.DeleteDC(self.dc)
