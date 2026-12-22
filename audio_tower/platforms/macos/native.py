"""Process taps as the recorder's backing-track capture, and the monitor's native slot."""

from __future__ import annotations

import os
import threading
import time

from . import apps, coreaudio


class LoopbackCapture:
    """What every other app plays (the MR in a browser), from a Core Audio process tap of
    everything but this process, so the live monitor never leaks into it. 48 kHz stereo int16;
    frame k is ``start_time + k / RATE`` on time.perf_counter's clock (mach_absolute_time),
    and stretches in which nothing plays come as silence. Silent throughout until the user
    allows Audio Tower to record system audio."""

    RATE = 48000
    CHANNELS = 2

    def __init__(self):
        coreaudio.lib()
        self._tap = None
        self.start_time = 0.0

    def _open(self, tap):
        self.stop()
        self._tap = tap
        deadline = time.monotonic() + 1.0
        while not tap.start_time() and time.monotonic() < deadline:
            time.sleep(0.005)  # the first block stamps the capture's start
        self.start_time = tap.start_time() or time.perf_counter()

    def start(self) -> None:
        self._open(coreaudio.Tap.of_processes([os.getpid()], exclude=True))

    def start_process(self, pids) -> None:
        self._open(coreaudio.Tap.of_processes(sorted(pids)))

    def read(self, max_frames: int = 9600) -> bytes:
        tap = self._tap
        return tap.read(max_frames) if tap is not None else b""

    def alive(self) -> bool:
        tap = self._tap
        return tap is not None and tap.alive()

    def dropped(self) -> int:
        tap = self._tap
        return tap.dropped() if tap is not None else 0

    def stop(self) -> None:
        tap, self._tap = self._tap, None
        if tap is not None:
            tap.close()


def chrome_pids():
    """Chrome's processes that Core Audio knows (its audio runs in a helper process)."""
    return {p["pid"] for p in coreaudio.processes() if apps.app_of(p)[0] == "chrome"}


class ChromeCapture(LoopbackCapture):
    """Chrome's own sound alone, never the system mix. Core Audio only knows a process once
    it has opened audio, so the tap is made again when Chrome's set of audio processes
    changes (a watcher thread; the audio callback only reads)."""

    def __init__(self):
        super().__init__()
        self._pids = set()
        self._watch = None
        self._stopped = threading.Event()

    def start(self):
        pids = chrome_pids()
        if not pids:
            raise OSError("Chrome에서 소리를 한 번 재생한 뒤 다시 켜세요.")
        self._pids = pids
        self.start_process(pids)
        self._stopped.clear()
        self._watch = threading.Thread(target=self._follow, name="Chrome tap", daemon=True)
        self._watch.start()

    def _follow(self):
        while not self._stopped.wait(1.0):
            try:
                pids = chrome_pids()
                if pids and pids != self._pids:
                    self._pids = pids
                    old, self._tap = self._tap, coreaudio.Tap.of_processes(sorted(pids))
                    if old is not None:
                        old.close()
                elif not pids:
                    self._pids = set()
            except OSError:
                pass

    def alive(self):
        return bool(self._pids) and super().alive()

    def stop(self):
        self._stopped.set()
        super().stop()
        self._pids = set()


class NativeMonitor:
    """The slot the Windows build fills with its WASAPI engine. macOS monitors through
    PortAudio (core.monitor's own path, with platforms.macos.devices' small buffers), so every
    start here declines and the monitor falls back to it."""

    exclusive_input = False
    running = False

    def start(self, input_name, output_name):
        raise OSError("macOS는 PortAudio로 듣습니다.")

    def start_dual(self, input_name, output_name, mirror_name):
        raise OSError("macOS에서는 두 장치로 동시에 들을 수 없습니다.")

    def stop(self):
        pass
