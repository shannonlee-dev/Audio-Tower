"""Forward Chrome's tap to the virtual cable, and play the cable back for 최종 입력 듣기. Both
run inside Core Audio (coreaudio.Tap), beside the monitor's PortAudio stream."""

import math
import threading
import time
from collections import deque

from ...core.levels import dbfs
from ...core.routes import is_cable, is_cable_source
from . import coreaudio


def cable_output(audio):
    return next((i for i, d in enumerate(audio.query_devices())
                 if d.get("max_output_channels", 0) >= 2 and is_cable(d["name"].strip())), None)


def _uid(match, side):
    return next((d["uid"] for d in coreaudio.devices() if d[side] >= 2 and match(d["name"].strip())), None)


class ShareLevel:
    """dBFS of what the share sent in the last three seconds, or None before it runs."""

    WINDOW = 3.0

    def __init__(self):
        self.db = None
        self._blocks = deque()  # (time, seconds, energy * seconds), after the gain
        self._last = None  # (tap, samples, energy, time)

    def push(self, handle, energy, samples, gain, now):
        last, self._last = self._last, (handle, samples, energy, now)
        if last is None:
            return
        span, power = now - last[3], 0.0  # nothing plays: the tap stands still, silence
        if last[0] == handle and samples > last[1]:
            power = max(0.0, energy - last[2]) / (samples - last[1]) * gain * gain
        self._blocks.append((now, span, power * span))
        while len(self._blocks) > 1 and self._blocks[0][0] <= now - self.WINDOW:
            self._blocks.popleft()
        total = sum(b[1] for b in self._blocks)
        self.db = dbfs(math.sqrt(sum(b[2] for b in self._blocks) / total)) if total else None


class StereoSend:
    """Core Audio sums this sound and the voice stream on the cable."""

    METER_S = 0.05

    def __init__(self, share, listener):
        self.share = share
        self._listener = listener  # makes a capture for 키 찾기 while the share runs
        self._active = False
        self._gain = 0.35
        self.level = ShareLevel()
        self._peak = 0.0
        self._read_at = 0.0
        self._pump = None  # (stop event, thread) feeding tap

    @property
    def active(self):
        return self._active

    @property
    def gain(self):
        return self._gain

    @gain.setter
    def gain(self, value):
        self._gain = value
        if self.share is not None:
            self.share.set_gain(value)

    def _meter(self):
        now = time.monotonic()
        if self._active and now - self._read_at >= self.METER_S:
            self._read_at = now
            handle, peak, energy, samples = self.share.meter()
            self._peak = min(1.0, peak * self._gain)
            self._level.push(handle, energy, samples, self._gain, now)

    @property
    def peak(self):
        self._meter()
        return self._peak

    @property
    def level(self):
        self._meter()
        return self._level

    @level.setter
    def level(self, value):
        self._level = value

    def healthy(self):
        return self._active and self.share.alive()

    def start(self, device):
        if self._active:
            return
        uid = _uid(is_cable, "outputs")
        if uid is None:
            raise OSError("가상 케이블을 찾지 못했습니다.")
        self.share.uid = uid
        self.share.set_gain(self._gain)
        self.share.start()
        self.level, self._read_at, self._active = ShareLevel(), 0.0, True

    @property
    def tap(self):
        """키 찾기's listener: Chrome's blocks as captured, before the gain."""
        return self._pump[2] if self._pump else None

    @tap.setter
    def tap(self, put):
        pump, self._pump = self._pump, None
        if pump is not None:
            pump[0].set()
            pump[1].join(1.5)
        if put is None:
            return
        capture, stop = self._listener(), threading.Event()
        capture.start()

        def run():
            try:
                while not stop.wait(0.02):
                    while data := capture.read():
                        put(data)
            finally:
                capture.stop()

        thread = threading.Thread(target=run, name="Chrome listener", daemon=True)
        self._pump = (stop, thread, put)
        thread.start()

    def stop(self):
        if self._active:
            self._active = False
            self.share.stop()
            self._peak = 0.0


class _Link:
    """The preview's running copy, as the pages ask for it (.active)."""

    def __init__(self, tap):
        self.tap = tap

    @property
    def active(self):
        return self.tap.alive()


class CablePreview:
    """Unity-gain copy of the virtual mic's capture side to one physical output."""

    def __init__(self, audio):
        self.stream = None
        self.target = ""

    @property
    def active(self):
        return self.stream is not None

    def start(self, target):
        if self.active:
            return
        source = _uid(is_cable_source, "inputs")
        output = _uid(lambda name: name == target and not is_cable(name), "outputs")
        if source is None or output is None:
            raise ValueError("가상 케이블과 실제 스테레오 출력 장치를 확인하세요.")
        self.stream, self.target = _Link(coreaudio.Tap.link(source, output)), target

    def stop(self):
        stream, self.stream = self.stream, None
        self.target = ""
        if stream is not None:
            stream.tap.close()
