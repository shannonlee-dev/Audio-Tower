"""The taskbar button's overlay badge (ITaskbarList3::SetOverlayIcon), for the 상태 ring seen
from a full-screen game or another window: the app's taskbar icon carries the status ring's
colour, and Windows reads its description to a screen reader.

The badge is a courtesy. Without a taskbar (Explorer not running, a remote session, a button not
created yet) every call simply returns False and is tried again later by the caller; nothing
here may raise into the meter tick.
"""

import ctypes as c
import uuid

P = c.c_void_p
TASKBAR_LIST = "56fdf344-fd6d-11d0-958a-006097c9a090"  # CLSID_TaskbarList
TASKBAR_LIST3 = "ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf"  # IID_ITaskbarList3
CLSCTX_INPROC_SERVER = 1
COINIT_APARTMENTTHREADED = 2
# ITaskbarList3's slots, counting IUnknown's three (shobjidl_core.h).
RELEASE, HR_INIT, SET_OVERLAY_ICON = 2, 3, 18
SM_CXSMICON = 49  # the small icon's size, which the overlay is drawn at


def _guid(text):
    return (c.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def _slot(obj, slot, *types):
    table = c.cast(obj, c.POINTER(c.POINTER(P))).contents
    return c.WINFUNCTYPE(c.c_long, P, *types)(table[slot])


class Taskbar:
    """One ITaskbarList3, made on first use on the UI thread (COM apartment of Qt's)."""

    def __init__(self):
        self.list = None
        self.broken = False  # no taskbar list on this system: every call is a no-op

    def _open(self):
        if self.list is not None or self.broken:
            return self.list
        try:
            ole = c.WinDLL("ole32")
            ole.CoInitializeEx(None, COINIT_APARTMENTTHREADED)  # Qt's own, usually: S_FALSE
            ptr = P()
            if ole.CoCreateInstance(c.byref(_guid(TASKBAR_LIST)), None, CLSCTX_INPROC_SERVER,
                                    c.byref(_guid(TASKBAR_LIST3)), c.byref(ptr)) < 0 or not ptr:
                self.broken = True
                return None
            if _slot(ptr, HR_INIT)(ptr) < 0:
                _slot(ptr, RELEASE)(ptr)
                self.broken = True
                return None
            self.list = ptr
        except (OSError, AttributeError, ValueError):
            self.broken = True
        return self.list

    def icon_size(self, hwnd) -> int:
        """The overlay's size in pixels for the window's monitor (16 at 100%, 32 at 200%)."""
        try:
            user = c.WinDLL("user32")
            dpi = user.GetDpiForWindow(P(hwnd)) or 96
            return int(user.GetSystemMetricsForDpi(SM_CXSMICON, dpi)) or 16
        except (OSError, AttributeError):
            return 16

    def overlay(self, hwnd, hicon, description: str) -> bool:
        """Set the badge (hicon, which this call frees) and what it says, or clear it with
        hicon 0. True when the taskbar took it; False to try again later."""
        try:
            taskbar = self._open()
            if taskbar is None:
                return False
            result = _slot(taskbar, SET_OVERLAY_ICON, P, P, c.c_wchar_p)(
                taskbar, P(hwnd), P(hicon or None), description or None)
            return result >= 0
        except (OSError, ValueError):
            return False
        finally:
            if hicon:  # the taskbar keeps its own copy
                try:
                    c.WinDLL("user32").DestroyIcon(P(hicon))
                except OSError:
                    pass

    def close(self) -> None:
        if self.list is not None:
            try:
                _slot(self.list, RELEASE)(self.list)
            except OSError:
                pass
            self.list = None
