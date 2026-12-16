"""Images coming into the window (Windows only): dropped from Explorer or a browser, or pasted.

* :class:`DropTarget` is an OLE ``IDropTarget`` made with ctypes, so the window can highlight
  where an image would go while it is dragged over, not only react once it lands.
* :func:`clipboard_image` reads Ctrl+V: a copied image (PNG or bitmap) or a copied file.
* :func:`decode` turns file bytes into an :class:`~screentime.iconimage.Rgba` with GDI+, shrunk
  to the size the icon panel keeps, or returns the message to show instead.
"""

from __future__ import annotations

import ctypes
import logging
import os
import struct
from ctypes import wintypes

from . import gfx_win
from .iconimage import MAX_BYTES, SOURCE_PX, TOO_LARGE, UNREADABLE, Rgba

log = logging.getLogger(__name__)

ole32 = ctypes.WinDLL("ole32")
shell32 = ctypes.WinDLL("shell32")
shlwapi = ctypes.WinDLL("shlwapi")
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

P = ctypes.c_void_p
HRESULT = ctypes.c_long
S_OK, S_FALSE = 0, 1
E_NOINTERFACE = ctypes.c_long(0x80004002).value
DROPEFFECT_NONE, DROPEFFECT_COPY = 0, 1
CF_DIB, CF_UNICODETEXT, CF_HDROP, CF_DIBV5 = 8, 13, 15, 17
TYMED_HGLOBAL = 1
DVASPECT_CONTENT = 1


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


def _guid(d1: int) -> bytes:
    return bytes(GUID(d1, 0, 0, (ctypes.c_ubyte * 8)(0xC0, 0, 0, 0, 0, 0, 0, 0x46)))


IID_IUNKNOWN = _guid(0x00000000)
IID_IDROPTARGET = _guid(0x00000122)


class FORMATETC(ctypes.Structure):
    _fields_ = [("cfFormat", wintypes.WORD), ("ptd", P), ("dwAspect", wintypes.DWORD),
                ("lindex", wintypes.LONG), ("tymed", wintypes.DWORD)]


class STGMEDIUM(ctypes.Structure):
    _fields_ = [("tymed", wintypes.DWORD), ("hGlobal", P), ("pUnkForRelease", P)]


for fn, args, res in [
    (ole32.OleInitialize, [P], HRESULT),
    (ole32.RegisterDragDrop, [wintypes.HWND, P], HRESULT),
    (ole32.RevokeDragDrop, [wintypes.HWND], HRESULT),
    (ole32.ReleaseStgMedium, [ctypes.POINTER(STGMEDIUM)], None),
    (shell32.DragQueryFileW, [P, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT], wintypes.UINT),
    (shlwapi.SHCreateMemStream, [ctypes.c_char_p, wintypes.UINT], P),
    (user32.OpenClipboard, [wintypes.HWND], wintypes.BOOL),
    (user32.CloseClipboard, [], wintypes.BOOL),
    (user32.GetClipboardData, [wintypes.UINT], wintypes.HANDLE),
    (user32.IsClipboardFormatAvailable, [wintypes.UINT], wintypes.BOOL),
    (user32.RegisterClipboardFormatW, [wintypes.LPCWSTR], wintypes.UINT),
    (user32.ScreenToClient, [wintypes.HWND, ctypes.POINTER(wintypes.POINT)], wintypes.BOOL),
    (user32.GetCursorPos, [ctypes.POINTER(wintypes.POINT)], wintypes.BOOL),
    (kernel32.GlobalLock, [P], P),
    (kernel32.GlobalUnlock, [P], wintypes.BOOL),
    (kernel32.GlobalSize, [P], ctypes.c_size_t),
]:
    fn.argtypes, fn.restype = args, res

CF_PNG = user32.RegisterClipboardFormatW("PNG")


# ------------------------------------------------------------------ reading


def _global_bytes(handle, limit: int = MAX_BYTES + 1) -> bytes | None:
    if not handle:
        return None
    size = kernel32.GlobalSize(handle)
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        return None
    try:
        return ctypes.string_at(ptr, min(size, limit))
    finally:
        kernel32.GlobalUnlock(handle)


def _first_file(hdrop) -> str | None:
    if not hdrop or shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0) < 1:
        return None
    buf = ctypes.create_unicode_buffer(32768)
    return buf.value if shell32.DragQueryFileW(hdrop, 0, buf, len(buf)) else None


def dib_to_bmp(dib: bytes) -> bytes:
    """A device-independent bitmap (as on the clipboard) with the 14-byte file header put back."""
    size, _, _, _, bits, compression = struct.unpack_from("<IiiHHI", dib)
    used = struct.unpack_from("<I", dib, 32)[0] if len(dib) >= 36 else 0
    colors = used or (1 << bits if bits <= 8 else 0)
    masks = 12 if size == 40 and compression == 3 else 0  # BI_BITFIELDS after a plain header
    offset = 14 + size + masks + colors * 4
    return b"BM" + struct.pack("<IHHI", 14 + len(dib), 0, 0, offset) + dib


def decode(data: bytes) -> Rgba | str:
    """Image file bytes -> pixels shrunk to the icon panel's size, or the message to show."""
    if len(data) > MAX_BYTES:
        return TOO_LARGE
    buf = ctypes.create_string_buffer(data, len(data))
    stream = shlwapi.SHCreateMemStream(buf, len(data))
    if not stream:
        return UNREADABLE
    try:
        img = gfx_win.decode_image(stream, SOURCE_PX)
    except OSError:
        log.exception("GDI+ could not read an image")
        img = None
    finally:
        _release(stream)
    return img if img is not None else UNREADABLE


def decode_file(path: str) -> Rgba | str:
    try:
        if os.path.getsize(path) > MAX_BYTES:
            return TOO_LARGE
        with open(path, "rb") as f:
            return decode(f.read())
    except OSError:
        return UNREADABLE


def _from_formats(get) -> Rgba | str | None:
    """Pick the best image from what a clipboard or drag offers. ``get(format)`` returns an
    HGLOBAL or None. None here means nothing image-like was offered."""
    if (h := get(CF_PNG)) and (data := _global_bytes(h)):
        return decode(data)
    if h := get(CF_HDROP):
        path = _first_file(h)
        return decode_file(path) if path else None
    for fmt in (CF_DIBV5, CF_DIB):
        if (h := get(fmt)) and (data := _global_bytes(h)):
            return TOO_LARGE if len(data) > MAX_BYTES else decode(dib_to_bmp(data))
    return None


def clipboard_image(hwnd) -> Rgba | str | None:
    """The image on the clipboard; None if there is none."""
    formats = (CF_PNG, CF_HDROP, CF_DIBV5, CF_DIB)
    if not any(user32.IsClipboardFormatAvailable(f) for f in formats):
        return None
    if not user32.OpenClipboard(hwnd):
        return None
    try:
        return _from_formats(
            lambda f: user32.GetClipboardData(f) if user32.IsClipboardFormatAvailable(f) else None)
    finally:
        user32.CloseClipboard()


def clipboard_text(hwnd) -> str | None:
    if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT) or not user32.OpenClipboard(hwnd):
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        ptr = kernel32.GlobalLock(h) if h else None
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


# ------------------------------------------------------------------ COM plumbing


def _vtable_fn(obj, index: int, restype, *argtypes):
    vtbl = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(P))[0], ctypes.POINTER(P))
    return ctypes.WINFUNCTYPE(restype, P, *argtypes)(vtbl[index])


def _release(obj) -> None:
    _vtable_fn(obj, 2, wintypes.ULONG)(obj)


class _DataObject:
    """Reads formats from an ``IDataObject`` the way the clipboard is read."""

    def __init__(self, ptr) -> None:
        self.ptr = ptr
        self._media: list[STGMEDIUM] = []

    def has(self, fmt: int) -> bool:
        fe = FORMATETC(fmt, None, DVASPECT_CONTENT, -1, TYMED_HGLOBAL)
        query = _vtable_fn(self.ptr, 5, HRESULT, ctypes.POINTER(FORMATETC))
        return query(self.ptr, ctypes.byref(fe)) == S_OK

    def get(self, fmt: int):
        fe = FORMATETC(fmt, None, DVASPECT_CONTENT, -1, TYMED_HGLOBAL)
        med = STGMEDIUM()
        get_data = _vtable_fn(self.ptr, 3, HRESULT, ctypes.POINTER(FORMATETC), ctypes.POINTER(STGMEDIUM))
        if get_data(self.ptr, ctypes.byref(fe), ctypes.byref(med)) != S_OK or med.tymed != TYMED_HGLOBAL:
            return None
        self._media.append(med)
        return med.hGlobal

    def close(self) -> None:
        for med in self._media:
            ole32.ReleaseStgMedium(ctypes.byref(med))
        self._media.clear()


# POINTL is passed by value: one 64-bit register on x64, two 32-bit stack slots on x86.
_PT = (ctypes.c_int64,) if ctypes.sizeof(P) == 8 else (ctypes.c_long, ctypes.c_long)


def _point(args) -> tuple[int, int]:
    if len(args) == 1:
        v = args[0] & 0xFFFFFFFFFFFFFFFF
        x, y = v & 0xFFFFFFFF, v >> 32
        return (x - (1 << 32) if x >= 1 << 31 else x), (y - (1 << 32) if y >= 1 << 31 else y)
    return args[0], args[1]


class DropTarget:
    """``IDropTarget`` for the window. ``to_view(sx, sy)`` maps screen px to the view's logical
    px; ``view`` gets drag_over / drag_leave / receive_image."""

    def __init__(self, hwnd, view, to_view) -> None:
        self.hwnd, self.view, self.to_view = hwnd, view, to_view
        self._offered = False
        D = wintypes.DWORD
        PD = ctypes.POINTER(D)
        proto = ctypes.WINFUNCTYPE
        self._fns = [
            proto(HRESULT, P, P, ctypes.POINTER(P))(self._qi),
            proto(wintypes.ULONG, P)(lambda this: 1),
            proto(wintypes.ULONG, P)(lambda this: 1),
            proto(HRESULT, P, P, D, *_PT, PD)(self._enter),
            proto(HRESULT, P, D, *_PT, PD)(self._over),
            proto(HRESULT, P)(self._leave),
            proto(HRESULT, P, P, D, *_PT, PD)(self._drop),
        ]
        self._vtbl = (P * len(self._fns))(*(ctypes.cast(f, P) for f in self._fns))
        self._obj = (P * 1)(ctypes.cast(self._vtbl, P))
        self.registered = False

    @property
    def ptr(self) -> int:
        return ctypes.addressof(self._obj)

    def register(self) -> None:
        ole32.OleInitialize(None)
        self.registered = ole32.RegisterDragDrop(self.hwnd, self.ptr) == S_OK
        if not self.registered:
            log.warning("Could not register for drag and drop")

    def revoke(self) -> None:
        if self.registered:
            ole32.RevokeDragDrop(self.hwnd)
            self.registered = False

    # The callbacks must never raise into Windows.

    def _qi(self, this, riid, ppv):
        iid = ctypes.string_at(riid, 16)
        if iid in (IID_IUNKNOWN, IID_IDROPTARGET):
            ppv[0] = this
            return S_OK
        ppv[0] = None
        return E_NOINTERFACE

    def _where(self, args):
        # The point OLE hands over can be in another DPI scale than this per-monitor-aware window
        # (the drag source's), which put drops on an app row somewhere else (CJ, Dec 16). The
        # cursor position read here is always in this window's own pixels, like ScreenToClient.
        pt = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(pt)):
            pt.x, pt.y = _point(args)
        user32.ScreenToClient(self.hwnd, ctypes.byref(pt))
        return self.to_view(pt.x, pt.y)

    def _effect(self, args, effect) -> int:
        try:
            ok = self._offered and self.view.drag_over(*self._where(args[:-1]))
        except Exception:
            log.exception("drag over failed")
            ok = False
        effect[0] = DROPEFFECT_COPY if ok else DROPEFFECT_NONE
        return S_OK

    def _enter(self, this, data, keys, *rest):
        try:
            obj = _DataObject(data)
            self._offered = any(obj.has(f) for f in (CF_PNG, CF_HDROP, CF_DIBV5, CF_DIB))
        except Exception:
            log.exception("drag enter failed")
            self._offered = False
        return self._effect(rest, rest[-1])

    def _over(self, this, keys, *rest):
        return self._effect(rest, rest[-1])

    def _leave(self, this):
        try:
            self.view.drag_leave()
        except Exception:
            log.exception("drag leave failed")
        return S_OK

    def _drop(self, this, data, keys, *rest):
        effect = rest[-1]
        effect[0] = DROPEFFECT_NONE
        obj = _DataObject(data)
        try:
            result = _from_formats(obj.get)
            x, y = self._where(rest[:-1])
            if result is None:
                log.warning("Dropped something with no image we can read")
                self.view.drag_leave()
            elif self.view.receive_image(result, x, y):
                effect[0] = DROPEFFECT_COPY
            else:
                log.warning("Image dropped at (%.0f, %.0f), not on an app", x, y)
        except Exception:
            log.exception("drop failed")
        finally:
            obj.close()
        return S_OK
