"""Select the desktop once. Import only the requested system's adapters."""

import sys

from .ports import Platform


def select_platform(name: str | None = None) -> Platform:
    name = name or sys.platform
    if name == "win32":
        from .platforms.windows import console, desktop, devices
        return Platform(desktop, devices, console)
    if name == "darwin":
        from .platforms.macos import console, desktop, devices
        return Platform(desktop, devices, console)
    raise OSError(f"Audio Tower supports Windows and macOS ({name}).")
