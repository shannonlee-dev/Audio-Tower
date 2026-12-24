"""The 상태 ring on the Dock icon: the macOS side of qtui.taskbar's badge. The Dock tile shows the
app's own icon with the ring at its lower right, and the plain icon again with no badge."""

from . import coreaudio


class Dock:
    plugin = "cocoa"  # the Qt platform this badge works on

    def icon_size(self, _window) -> int:
        return 96  # drawn on a 256 px tile, scaled by the Dock

    def handle(self, image) -> bytes:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice

        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        return bytes(data)

    def overlay(self, _window, image, _words) -> bool:
        data = image or b""
        return bool(coreaudio.lib().at_dock_badge(data, len(data)))
