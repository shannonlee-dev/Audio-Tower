"""ctypes binding of libat_audio.dylib (native/macos/at_audio.mm): Core Audio's devices,
processes and process taps. Loaded on first use; OSError when the library is missing."""

from __future__ import annotations

import ctypes
import json
import sys
import threading
import time
from collections import deque
from pathlib import Path

_lib = None


def _path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "tune" / "libat_audio.dylib"
    return Path(__file__).resolve().parent / "libat_audio.dylib"


def lib():
    global _lib
    if _lib is None:
        found = ctypes.CDLL(str(_path()))
        found.at_now.restype = ctypes.c_double
        found.at_set_default_output.argtypes = [ctypes.c_char_p]
        found.at_set_volume.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_float]
        found.at_set_mute.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
        found.at_tap_open.argtypes = [ctypes.POINTER(ctypes.c_int32), ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
        found.at_tap_open_device.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_int32), ctypes.c_int,
                                             ctypes.c_char_p, ctypes.c_int]
        found.at_dock_badge.argtypes = [ctypes.c_char_p, ctypes.c_int]
        found.at_link_open.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
        found.at_tap_read.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
        found.at_tap_start_time.restype = ctypes.c_double
        found.at_tap_dropped.restype = ctypes.c_uint64
        found.at_tap_peak.restype = ctypes.c_float
        found.at_tap_energy.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_double),
                                        ctypes.POINTER(ctypes.c_uint64)]
        found.at_tap_gain.argtypes = [ctypes.c_int, ctypes.c_float]
        _lib = found
    return _lib


def _json(read):
    size = read(None, 0)
    while True:  # the list can grow between asking its size and reading it
        buffer = ctypes.create_string_buffer(size + 1024)
        needed = read(buffer, len(buffer))
        if needed <= len(buffer):
            return json.loads(buffer.value)
        size = needed


def devices() -> list[dict]:
    return _json(lib().at_devices)


def processes() -> list[dict]:
    return _json(lib().at_processes)


def set_default_output(uid: str) -> None:
    if not lib().at_set_default_output(uid.encode()):
        raise OSError("기본 출력을 바꾸지 못했습니다.")


def set_volume(uid: str, capture: bool, fraction: float) -> bool:
    return bool(lib().at_set_volume(uid.encode(), int(capture), fraction))


def set_mute(uid: str, capture: bool, muted: bool) -> bool:
    return bool(lib().at_set_mute(uid.encode(), int(capture), int(muted)))


class Tap:
    """One running process tap: 48 kHz stereo int16 for read(), or played again on a device."""

    RATE, CHANNELS = 48000, 2

    def __init__(self, handle: int):
        self.handle = handle

    @classmethod
    def _open(cls, start, *args):
        error = ctypes.create_string_buffer(512)
        handle = start(*args, error, 512)
        if not handle:
            raise OSError(error.value.decode(errors="replace") or "소리 탭을 열지 못했습니다.")
        return cls(handle)

    @classmethod
    def of_processes(cls, pids, *, exclude=False, mute=False, play=""):
        """The mix of pids (exclude: of everything but pids). mute: they are not heard on
        their own device meanwhile. play: an output device UID that plays the tap again."""
        array = (ctypes.c_int32 * len(pids))(*pids)
        return cls._open(lib().at_tap_open, array, len(pids), int(exclude), int(mute),
                         play.encode() if play else None)

    @classmethod
    def of_device(cls, uid, without=()):
        """What the output device plays, but the processes in without (pids)."""
        pids = sorted(without)
        return cls._open(lib().at_tap_open_device, uid.encode(), (ctypes.c_int32 * len(pids))(*pids), len(pids))

    @classmethod
    def link(cls, source, play):
        """An input device played on an output device (UIDs), drift compensated."""
        return cls._open(lib().at_link_open, source.encode(), play.encode())

    def read(self, max_frames: int = 9600) -> bytes:
        buffer = (ctypes.c_int16 * (max_frames * self.CHANNELS))()
        frames = lib().at_tap_read(self.handle, buffer, max_frames)
        return bytes(buffer)[: frames * 2 * self.CHANNELS]

    def start_time(self) -> float:
        return float(lib().at_tap_start_time(self.handle))

    def alive(self) -> bool:
        return bool(self.handle and lib().at_tap_alive(self.handle))

    def dropped(self) -> int:
        return int(lib().at_tap_dropped(self.handle))

    def peak(self) -> float:
        return float(lib().at_tap_peak(self.handle))

    def energy(self) -> tuple[float, int]:
        """(sum of squared samples, samples) since the tap started."""
        total, count = ctypes.c_double(), ctypes.c_uint64()
        lib().at_tap_energy(self.handle, ctypes.byref(total), ctypes.byref(count))
        return total.value, count.value

    def set_live(self, live: bool = True) -> None:
        """Read as it plays (to forward it): pauses are not filled, and a reader that falls
        behind skips ahead instead of running late."""
        lib().at_tap_live(self.handle, int(live))

    def set_gain(self, gain: float) -> None:
        lib().at_tap_gain(self.handle, gain)

    def close(self) -> None:
        handle, self.handle = self.handle, 0
        if handle:
            lib().at_tap_close(handle)


class Meters:
    """Level of what output devices play, each through a tap of the device's stream (macOS has
    no meter to ask). A tap is opened when a device is first asked for and closed once nobody
    asked for IDLE seconds. Until the user allows system audio recording the taps are silent."""

    IDLE = 6.0
    WINDOW = 3.0  # seconds of energy behind db(), as the Windows meters

    def __init__(self):
        self._lock = threading.Lock()
        self._taps = {}  # uid -> [tap or None, last asked, deque of (time, energy, samples), peak]
        self._without = frozenset()

    def leave_out(self, pids) -> None:
        """Processes the meters must not hear: the apps the mixer mutes and replays (a tap
        still hears their own output; what the device plays of them is the replay)."""
        pids = frozenset(pids)
        with self._lock:
            if pids != self._without:
                self._without = pids
                for entry in self._taps.values():  # reopened on the next read
                    if entry[0] is not None:
                        entry[0].close()
                self._taps.clear()

    def _entry(self, uid):
        entry = self._taps.get(uid)
        if entry is None:
            try:
                tap = Tap.of_device(uid, self._without)
            except OSError:
                tap = None
            entry = self._taps[uid] = [tap, 0.0, deque(), 0.0]
        entry[1] = time.monotonic()
        return entry

    def peak(self, uid) -> float:
        """Highest sample (0..1) since the last call."""
        with self._lock:
            entry = self._entry(uid)
            return entry[0].peak() if entry[0] is not None else 0.0

    def db(self, uid):
        """dBFS of the last WINDOW seconds, or None when the device cannot be read."""
        import math
        with self._lock:
            entry = self._entry(uid)
            tap, _asked, blocks, _peak = entry
            if tap is None:
                return None
            now = time.monotonic()
            blocks.append((now, *tap.energy()))
            while len(blocks) > 2 and blocks[1][0] <= now - self.WINDOW:
                blocks.popleft()
            (_t0, e0, n0), (_t1, e1, n1) = blocks[0], blocks[-1]
            if n1 <= n0:
                return -100.0
            return round(10 * math.log10(max(1e-10, (e1 - e0) / (n1 - n0))), 1)

    def trim(self, keep=()):
        """Close the taps nobody read lately (never those in keep)."""
        now = time.monotonic()
        with self._lock:
            for uid in [u for u, e in self._taps.items() if u not in keep and now - e[1] > self.IDLE]:
                tap = self._taps.pop(uid)[0]
                if tap is not None:
                    tap.close()

    def close(self):
        with self._lock:
            for tap, *_ in self._taps.values():
                if tap is not None:
                    tap.close()
            self._taps.clear()


METERS = Meters()
