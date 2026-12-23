"""Process taps as the recorder's backing-track capture, and the monitor's native slot."""

from __future__ import annotations

import os
import threading

from . import apps, coreaudio


class LoopbackCapture:
    """What every other app plays (the MR in a browser), from a Core Audio process tap of
    everything but this process, so the live monitor never leaks into it. 48 kHz stereo int16;
    frame k is ``start_time + k / RATE`` on time.perf_counter's clock (mach_absolute_time),
    and stretches in which nothing plays come as silence once sound returns (Core Audio stops
    the tap while nothing plays; the native side fills the pause). Silent throughout until the
    user allows Audio Tower to record system audio."""

    RATE = 48000
    CHANNELS = 2

    def __init__(self):
        coreaudio.lib()
        self._tap = None
        self.start_time = 0.0

    def _open(self, tap):
        self.stop()
        self._tap = tap
        self.start_time = tap.start_time()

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


class ChromeTap(LoopbackCapture):
    """Follows Chrome's own sound alone, never the system mix. Core Audio only knows a process
    once it has opened audio and Chrome's audio runs in a helper that comes and goes, so a
    watcher thread taps Chrome's audio processes whenever their set changes: it can be
    switched on before Chrome plays anything, as on Windows."""

    def __init__(self):
        super().__init__()
        self._pids = set()
        self._watch = None
        self._stopped = threading.Event()

    def _make(self, pids):
        raise NotImplementedError

    def _attach(self):
        pids = chrome_pids()
        if pids == self._pids:
            return
        tap = self._make(sorted(pids)) if pids else None
        old, self._tap, self._pids = self._tap, tap, pids
        if tap is not None:
            self.start_time = tap.start_time()
        if old is not None:
            old.close()

    def start(self):
        self.stop()
        self._attach()  # a tap that cannot be made (macOS too old) fails the switch here
        self._stopped = threading.Event()
        self._watch = threading.Thread(target=self._follow, args=(self._stopped,),
                                       name="Chrome tap", daemon=True)
        self._watch.start()

    def _follow(self, stopped):
        while not stopped.wait(0.5):
            try:
                self._attach()
            except OSError:
                pass  # Chrome's helper left between the list and the tap: next pass

    def alive(self):
        watch, tap = self._watch, self._tap
        return watch is not None and watch.is_alive() and (tap is None or tap.alive())

    def stop(self):
        self._stopped.set()
        watch, self._watch = self._watch, None
        if watch is not None and watch is not threading.current_thread():
            watch.join(1.5)
        super().stop()
        self._pids = set()


class ChromeCapture(ChromeTap):
    """Chrome's sound to read as it plays (키 찾기); silent while Chrome is."""

    def _make(self, pids):
        tap = coreaudio.Tap.of_processes(pids)
        tap.set_live()
        return tap


class ChromeShare(ChromeTap):
    """Chrome's sound played on the cable by Core Audio itself, at gain. PortAudio cannot do
    this beside the voice: its streams of one process on one device change each other's
    buffers, and the cable then clicks."""

    def __init__(self, uid=""):
        super().__init__()
        self.uid, self.gain = uid, 0.0

    def _make(self, pids):
        tap = coreaudio.Tap.of_processes(pids, play=self.uid)
        tap.set_gain(self.gain)
        return tap

    def set_gain(self, gain):
        self.gain = gain
        tap = self._tap
        if tap is not None:
            tap.set_gain(gain)

    def meter(self):
        """(tap identity, peak since the last call, energy, samples), before the gain."""
        tap = self._tap
        return (tap.handle, tap.peak(), *tap.energy()) if tap is not None else (0, 0.0, 0.0, 0)


class NativeMonitor:
    """The slot the Windows build fills with its WASAPI engine. macOS monitors through
    PortAudio (core.monitor's own path, with platforms.macos.devices' small buffers), so every
    start here declines and the monitor falls back to it (동시 듣기 included: the monitor plays
    its second output itself, platforms.macos.devices.software_mirror)."""

    exclusive_input = False
    running = False

    def start(self, input_name, output_name):
        raise OSError("macOS는 PortAudio로 듣습니다.")

    def start_dual(self, input_name, output_name, mirror_name):
        raise OSError("macOS에서는 두 장치로 동시에 들을 수 없습니다.")

    def stop(self):
        pass
