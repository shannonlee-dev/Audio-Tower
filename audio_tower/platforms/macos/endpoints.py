"""Core Audio's devices as the console's endpoint rows: one row per direction of a device,
named as PortAudio names it, with the level, volume, mute and default role 소리 길 draws."""

from __future__ import annotations

from dataclasses import dataclass

from ...core.routes import DISPLAY, HEADPHONES, SPEAKERS
from . import coreaudio

# kAudioDeviceTransportType* and the built-in output's data source, as four-character codes.
_FORMS = {"blue": HEADPHONES, "blea": HEADPHONES, "hdmi": DISPLAY, "dprt": DISPLAY,
          "airp": SPEAKERS}
_SOURCES = {"ispk": SPEAKERS, "hdpn": HEADPHONES}


def form(device):
    """What is listened through, as far as macOS says: its own speakers or the headphone jack,
    Bluetooth (earphones), a display. A USB or virtual device does not say (None)."""
    if device["transport"] == "bltn":
        return _SOURCES.get(device["source"])
    return _FORMS.get(device["transport"])


def container(device):
    """One physical device's inputs and outputs share this. macOS lists a USB interface as one
    device with both directions; Bluetooth earphones as two whose UIDs differ in the ending."""
    if device["transport"] in ("bltn", "virt", ""):
        return ""
    return device["uid"].removesuffix(":input").removesuffix(":output")


@dataclass
class Endpoint:
    name: str
    capture: bool
    uid: str = ""
    default: bool = False
    comms: bool = False  # macOS has no separate communications device
    level: float = 0
    percent: int | None = None
    muted: bool = False
    key: str = ""
    description: str = ""
    hardware: str = ""
    form: int | None = None
    container: str = ""
    running: bool = False

    def apply(self, percent, muted):
        if self.percent is None:
            raise OSError("이 장치는 macOS에서 음량을 바꿀 수 없습니다.")
        if percent != self.percent:
            coreaudio.set_volume(self.uid, self.capture, max(0, min(100, percent)) / 100)
            self.percent = percent
        if muted != self.muted:
            coreaudio.set_mute(self.uid, self.capture, muted)
            self.muted = muted

    def close(self):
        pass


def key_of(uid, capture):
    return uid + ("|in" if capture else "|out")


def uid_of(key):
    return key.rsplit("|", 1)[0]


class Endpoints:
    def __init__(self):
        coreaudio.lib()  # OSError now, not on the first tick
        self.items = {}

    def _read(self):
        seen = set()
        for device in coreaudio.devices():
            for capture, count in ((False, device["outputs"]), (True, device["inputs"])):
                if not count:
                    continue
                key = key_of(device["uid"], capture)
                seen.add(key)
                row = self.items.get(key)
                if row is None:
                    row = self.items[key] = Endpoint(
                        device["name"].strip(), capture, device["uid"], key=key,
                        hardware=device["name"].strip(), form=None if capture else form(device),
                        container=container(device))
                row.default = device["default_input" if capture else "default_output"]
                volume = device.get("input_volume" if capture else "volume")
                row.percent = None if volume is None else round(volume * 100)
                row.muted = bool(device.get("input_muted" if capture else "muted", False))
                row.running = device["running"]
        for key in self.items.keys() - seen:
            self.items.pop(key).close()

    def refresh(self):
        self._read()
        coreaudio.METERS.trim()

    def sample(self):
        self._read()
        for row in self.items.values():
            # Only a device something is playing on is tapped for its meter.
            row.level = coreaudio.METERS.peak(row.uid) if not row.capture and row.running else 0.0

    def close(self):
        self.items.clear()
        coreaudio.METERS.close()


def set_default(key):
    coreaudio.set_default_output(uid_of(key))
