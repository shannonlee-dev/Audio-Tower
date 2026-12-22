"""Which app a Core Audio process belongs to: Chrome plays through a helper process inside
Google Chrome.app, so the outermost .app bundle on the executable's path names the app."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Identity:
    path: str  # the .app bundle (or the executable), for its icon
    name: str


SYSTEM_KEY, SYSTEM_NAME = "@system", "시스템 소리"
# Daemons that play the system's own sounds (alerts, UI sounds), as one row like Windows'.
_SYSTEM = {"systemsoundserverd", "coreaudiod", "com.apple.audio.sandboxhelper"}
_KEYS = {"google chrome": "chrome"}  # the key every screen knows Chrome by
_known: dict[str, Identity] = {}


def app_of(process) -> tuple[str, str, str]:
    """(key, name, bundle or executable path) of a process row from coreaudio.processes()."""
    path = process.get("path") or ""
    head, found, _rest = path.partition(".app/")
    if found:
        bundle = head + ".app"
        name = Path(bundle).stem
    else:
        bundle = path
        name = Path(path).name or process.get("bundle") or f"pid {process.get('pid')}"
    if name in _SYSTEM:
        return SYSTEM_KEY, SYSTEM_NAME, ""
    key = _KEYS.get(name.casefold(), name.casefold())
    _known.setdefault(key, Identity(bundle, name))
    return key, name, bundle


def own(process) -> bool:
    """The process is Audio Tower itself (this process, or one from its own bundle)."""
    if process.get("pid") == os.getpid():
        return True
    path = process.get("path") or ""
    bundle = Path(sys.executable).resolve().as_posix().partition(".app/")
    return bool(bundle[1]) and path.startswith(bundle[0] + ".app/")


def identify(key):
    """The app behind a session key, once a scan has seen it; else None."""
    return _known.get(key)
