"""The 상태 ring on the taskbar button, for the owner in a full-screen game or another window.

The app's taskbar icon carries a small badge in the status ring's own colour (shell.status_ring):
orange while my voice goes to the virtual mic (Discord hears it), green while I only hear it,
purple for 최종 입력 듣기 alone, red while recording or when Windows devices cannot be read. With
nothing live there is no badge, as the sidebar's ring is grey. The badge is the ring glyph whole
(a state, not a level: it never follows the meter, so the taskbar is not redrawn every tick) on
a coin of the window ground that keeps it apart from the app icon under it and readable on a
light or dark taskbar. Its description is the status sentence, for a screen reader.

Through the console services' taskbar (platforms/windows/taskbar.py; on macOS the Dock icon,
platforms/macos/dock.py, which names its Qt platform and makes its own image handle); anywhere
else, or without a taskbar, it does nothing. A refused call is tried again after RETRY_S, never
more often, so a missing taskbar costs the tick nothing.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen

from . import theme

# The badge's roles, as the 상태 ring's (shell.status_ring); any other role has no badge.
ROLES = ("record", "virtual", "voice", "listen")
RETRY_S = 2.0


def overlay_image(role: str, size: int = 16) -> QImage:
    """The badge at size px square: the 14 px status ring (3 px stroke) whole in the role's
    colour, on a coin of the window ground one pixel wider all round, scaled with size."""
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    scale = size / 16
    center = QPointF(size / 2, size / 2)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(theme.BG))
    p.drawEllipse(center, size / 2, size / 2)
    stroke = 3 * scale
    radius = (14 * scale - stroke) / 2
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(theme.ROLE_COLORS[role]), stroke))
    p.drawEllipse(QRectF(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius))
    p.end()
    return image


def icon_handle(image: QImage) -> int:
    """A Windows icon (HICON) of image; the taskbar adapter frees it once it took a copy."""
    return int(image.toHICON())


class TaskbarStatus:
    """Keeps the taskbar badge on the status: show(role, sentence) every tick is cheap, the
    taskbar is only called when the badge or its words change (or to retry a refusal)."""

    def __init__(self, window, service):
        self.window, self.service = window, service
        self.shown = (None, "")  # (role, words) the taskbar holds; (None, "") no badge
        self.retry_at = 0.0
        self.enabled = (service is not None and
                        QGuiApplication.platformName() == getattr(service, "plugin", "windows"))

    def show(self, role, words: str) -> None:
        if not self.enabled:
            return
        role = role if role in ROLES else None
        want = (role, words if role else "")
        if want == self.shown or time.monotonic() < self.retry_at:
            return
        try:
            hwnd = int(self.window.winId())
            hicon = 0
            if role:
                size = self.service.icon_size(hwnd)
                make = getattr(self.service, "handle", None) or icon_handle
                hicon = make(overlay_image(role, size))
            done = self.service.overlay(hwnd, hicon, want[1])
        except Exception:  # noqa: BLE001 - a courtesy badge never breaks the meter tick
            done = False
        if done:
            self.shown, self.retry_at = want, 0.0
        else:
            self.retry_at = time.monotonic() + RETRY_S

    def close(self) -> None:
        if self.enabled and self.shown[0]:
            try:
                self.service.overlay(int(self.window.winId()), 0, "")
            except Exception:  # noqa: BLE001
                pass
        self.shown = (None, "")
