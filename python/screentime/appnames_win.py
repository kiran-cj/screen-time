"""Read the name an app gives itself (Windows only): the exe's version resource, and for Store
apps the package's display name. ``appnames.choose_name`` decides which one to use."""

from __future__ import annotations

import ctypes
import logging
import xml.etree.ElementTree as ET
from ctypes import wintypes
from pathlib import PureWindowsPath

from .appnames import choose_name

log = logging.getLogger(__name__)

version = ctypes.WinDLL("version")
shlwapi = ctypes.WinDLL("shlwapi")

version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
version.GetFileVersionInfoW.restype = wintypes.BOOL
version.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                   ctypes.POINTER(wintypes.UINT)]
version.VerQueryValueW.restype = wintypes.BOOL
shlwapi.SHLoadIndirectString.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.UINT, ctypes.c_void_p]
shlwapi.SHLoadIndirectString.restype = ctypes.c_long

FALLBACK_LANGS = [(0x0409, 0x04B0), (0x0409, 0x04E4), (0x0000, 0x04B0)]


def version_strings(path: str) -> tuple[str | None, str | None]:
    """(FileDescription, ProductName) from the exe's version resource."""
    size = version.GetFileVersionInfoSizeW(path, None)
    if not size:
        return None, None
    buf = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, buf):
        return None, None

    langs = []
    ptr, length = ctypes.c_void_p(), wintypes.UINT()
    if version.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(length)):
        pairs = (ctypes.c_uint16 * (length.value // 2)).from_address(ptr.value)
        langs = [(pairs[i], pairs[i + 1]) for i in range(0, len(pairs) - 1, 2)]

    def query(key: str) -> str | None:
        for lang, cp in langs + FALLBACK_LANGS:
            p, n = ctypes.c_void_p(), wintypes.UINT()
            sub = f"\\StringFileInfo\\{lang:04x}{cp:04x}\\{key}"
            if version.VerQueryValueW(buf, sub, ctypes.byref(p), ctypes.byref(n)) and n.value:
                text = ctypes.wstring_at(p.value, n.value).rstrip("\x00").strip()
                if text:
                    return text
        return None

    return query("FileDescription"), query("ProductName")


def package_name(path: str) -> str | None:
    """A Store app's display name, from the AppxManifest.xml of the package it lives in."""
    parts = PureWindowsPath(path).parts
    lower = [p.lower() for p in parts]
    if "windowsapps" not in lower:
        return None
    i = lower.index("windowsapps")
    if i + 1 >= len(parts):
        return None
    folder = parts[i + 1]
    manifest = PureWindowsPath(*parts[: i + 2], "AppxManifest.xml")
    try:
        root = ET.parse(str(manifest)).getroot()
    except (OSError, ET.ParseError):
        return None
    identity = next((e for e in root.iter() if e.tag.endswith("Identity")), None)
    ident = identity.get("Name") if identity is not None else None
    display = None
    for e in root.iter():
        if e.tag.endswith("Properties"):
            for child in e:
                if child.tag.endswith("DisplayName") and child.text:
                    display = child.text.strip()
    if not display:
        return None
    if not display.startswith("ms-resource:"):
        return display
    key = display[len("ms-resource:"):]
    candidates = [f"ms-resource:{key}"] if key.startswith("//") else [
        f"ms-resource://{ident}/resources/{key.lstrip('/')}",
        f"ms-resource://{ident}/{key.lstrip('/')}",
    ]
    out = ctypes.create_unicode_buffer(512)
    for res in candidates:
        if shlwapi.SHLoadIndirectString(f"@{{{folder}?{res}}}", out, len(out), None) == 0 and out.value:
            return out.value
    return None


def friendly_name(exe: str, path: str | None) -> str | None:
    """The best name the app gives itself, or None (then the exe name is shown)."""
    if not path:
        return None
    try:
        description, product = version_strings(path)
        package = package_name(path)
        return choose_name(exe, description, product, package)
    except Exception:
        log.exception("Could not read a name for %s", path)
        return None
