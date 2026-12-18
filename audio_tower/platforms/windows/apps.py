"""Find the program behind an audio session: its exe path and the name it gives itself.

The volume engine names a session by its process ("msedge"). The 소리 길 board shows the app
as people know it ("Microsoft Edge") with its own icon, so this looks the process up once:
a Toolhelp snapshot finds the process by its exe name, QueryFullProcessImageNameW gives the
path, and the exe's version resource gives FileDescription (or ProductName). Read-only, no
handle is kept. Off Windows (the Linux test run) every lookup is simply None.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from functools import cache
from pathlib import PureWindowsPath


@dataclass(frozen=True)
class Identity:
    path: str  # the exe, for its icon
    name: str  # FileDescription or ProductName; "" when the exe has none


@cache
def _api():
    import ctypes as c
    from ctypes import wintypes as w

    kernel = c.WinDLL("kernel32", use_last_error=True)
    version = c.WinDLL("version", use_last_error=True)

    class Entry(c.Structure):  # PROCESSENTRY32W
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                    ("th32DefaultHeapID", c.c_size_t), ("th32ModuleID", w.DWORD),
                    ("cntThreads", w.DWORD), ("th32ParentProcessID", w.DWORD),
                    ("pcPriClassBase", c.c_long), ("dwFlags", w.DWORD),
                    ("szExeFile", w.WCHAR * 260)]

    kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    kernel.Process32FirstW.argtypes = [w.HANDLE, c.POINTER(Entry)]
    kernel.Process32NextW.argtypes = [w.HANDLE, c.POINTER(Entry)]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    version.GetFileVersionInfoSizeW.argtypes = [w.LPCWSTR, c.POINTER(w.DWORD)]
    version.GetFileVersionInfoW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p]
    version.VerQueryValueW.argtypes = [c.c_void_p, w.LPCWSTR, c.POINTER(c.c_void_p),
                                       c.POINTER(w.UINT)]
    return c, w, kernel, version, Entry


def processes():
    """Every running process as (pid, exe file name)."""
    if sys.platform != "win32":
        return []
    c, _w, kernel, _version, Entry = _api()
    snap = kernel.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == c.c_void_p(-1).value:
        return []
    found = []
    try:
        entry = Entry()
        entry.dwSize = c.sizeof(Entry)
        ok = kernel.Process32FirstW(snap, c.byref(entry))
        while ok:
            found.append((entry.th32ProcessID, entry.szExeFile))
            ok = kernel.Process32NextW(snap, c.byref(entry))
    finally:
        kernel.CloseHandle(snap)
    return found


def image_path(pid):
    """A process's exe path ("" when Windows does not let us read it)."""
    if sys.platform != "win32":
        return ""
    c, w, kernel, _version, _entry = _api()
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        buffer = c.create_unicode_buffer(32768)
        size = w.DWORD(len(buffer))
        if kernel.QueryFullProcessImageNameW(handle, 0, buffer, c.byref(size)):
            return buffer.value
        return ""
    finally:
        kernel.CloseHandle(handle)


def description(path):
    """The exe's own name for itself: FileDescription, else ProductName ("" when none)."""
    if sys.platform != "win32" or not path:
        return ""
    c, w, _kernel, version, _entry = _api()
    size = version.GetFileVersionInfoSizeW(path, None)
    if not size:
        return ""
    data = c.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, data):
        return ""

    def query(block):
        pointer, length = c.c_void_p(), w.UINT()
        if not version.VerQueryValueW(data, block, c.byref(pointer), c.byref(length)) or not length.value:
            return None
        return pointer, length.value

    pages = []
    found = query("\\VarFileInfo\\Translation")
    if found:
        pointer, length = found
        words = (c.c_ushort * (length // 2)).from_address(pointer.value)
        pages = [(words[i], words[i + 1]) for i in range(0, len(words) - 1, 2)]
    pages += [(0x0409, 0x04B0), (0x0409, 0x04E4), (0x0412, 0x04B0)]
    for field in ("FileDescription", "ProductName"):
        for language, page in pages:
            found = query(f"\\StringFileInfo\\{language:04x}{page:04x}\\{field}")
            if found:
                text = c.wstring_at(found[0].value, found[1]).rstrip("\0").strip()
                if text:
                    return text
    return ""


def identify(key):
    """The program behind a volume-engine session key ("msedge", or "msedge.exe"): its exe
    path and display name, or None when no running process matches (or off Windows)."""
    if sys.platform != "win32" or not key:
        return None
    want = key.casefold().removesuffix(".exe")
    for pid, exe in processes():
        if PureWindowsPath(exe).stem.casefold() != want:
            continue
        path = image_path(pid)
        if path:
            return Identity(path, description(path))
    return None
