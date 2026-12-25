"""WASAPI monitoring, capture tap and process loopback. DSP stays portable."""
from __future__ import annotations

import ctypes
import threading
import time

from ...tune import native as binding
from ...tune.native import ENGINES, VER1, _classic, _ClassicParams, mix_level


def bind_streams(lib):
    lib.ta_monitor_start.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int32, ctypes.c_char_p, ctypes.c_int32]
    lib.ta_monitor_input_rms.restype = ctypes.c_float
    lib.ta_monitor_output_rms.restype = ctypes.c_float
    lib.ta_monitor_start_dual.argtypes = [ctypes.c_char_p, *lib.ta_monitor_start.argtypes]
    lib.ta_loopback_start.argtypes = [ctypes.c_char_p, ctypes.c_int32]
    lib.ta_loopback_start_process.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_int32]
    lib.ta_loopback_start_time.restype = ctypes.c_double
    lib.ta_loopback_read.argtypes = [ctypes.c_void_p, ctypes.c_int32]
    lib.ta_loopback_dropped.restype = ctypes.c_uint64
    lib.ta_monitor_set_out_of_key.argtypes = [ctypes.c_int32]
    lib.ta_monitor_tap_start_time.restype = ctypes.c_double
    lib.ta_monitor_tap_filled.restype = ctypes.c_uint64
    lib.ta_monitor_set_mix.argtypes = [ctypes.c_int32]
    lib.ta_monitor_set_gain.argtypes = [ctypes.c_float]
    lib.ta_monitor_set_tune.argtypes = [ctypes.c_int32, ctypes.c_int32, ctypes.c_int32]
    lib.ta_monitor_set_engine.argtypes = [ctypes.c_int32]
    lib.ta_monitor_set_classic.argtypes = [ctypes.POINTER(_ClassicParams)]
    lib.ta_monitor_peak.restype = ctypes.c_float
    lib.ta_monitor_get_info.argtypes = [ctypes.c_void_p]
    lib.ta_monitor_read.argtypes = [ctypes.c_void_p, ctypes.c_int32]
    lib.ta_monitor_pitch.argtypes = [ctypes.POINTER(ctypes.c_float)] * 3


class _Info(ctypes.Structure):
    _fields_ = [(name, ctypes.c_int32) for name in (
        "input_exclusive", "output_exclusive", "input_period_frames", "output_period_frames",
        "fifo_frames", "tuner_latency_frames", "sample_rate")] + [("estimate_ms", ctypes.c_double)] + [
        (name, ctypes.c_uint64) for name in (
            "underruns", "input_glitches", "fifo_starved", "wait_timeouts", "tap_dropped")]


class NativeMonitor:
    """Low-latency WASAPI monitor in the DLL (shared headphones; the mic exclusive while I
    listen to my voice on the MiniFuse, else shared with other apps).

    The tuner runs inside the C++ audio thread. Devices are matched by the endpoint
    name Windows shows, which is what PortAudio's WASAPI host reports too.
    """

    def __init__(self):
        self._lib = binding._load()
        self.running = False
        self.exclusive_input = False
        self._out_of_key = False  # what the running engine has; a new one starts strict
        self._mix = 0

    def start(self, input_name: str, output_name: str) -> None:
        self._start(self._lib.ta_monitor_start, input_name, output_name)

    def start_dual(self, input_name, output_name, mirror_name):
        self._start(self._lib.ta_monitor_start_dual, input_name, output_name, mirror_name)

    def _start(self, start, *names):
        self.stop()
        encoded = [name.encode() for name in names]
        error = ctypes.create_string_buffer(1024)
        failures = []
        # Exclusive input gives 3 ms buffers but takes the mic from every other app, one already
        # using it too: only for my voice in the MiniFuse's earphones. It fails where the
        # driver or the Windows sound settings do not allow it.
        interface = any("minifuse" in name.lower() for name in names[1:])
        for exclusive in (1, 0) if interface else (0,):
            if start(*encoded, exclusive, error, 1024):
                self.running = True
                self._out_of_key = self._mix = 0
                self.exclusive_input = bool(self.info().input_exclusive)
                return
            failures.append(error.value.decode(errors="replace"))
        raise OSError("저지연 모니터를 시작할 수 없습니다.\n" + "\n".join(failures))

    def stop(self) -> None:
        if self.running:
            self._lib.ta_monitor_stop()
        self.running = False

    def set_gain(self, gain: float) -> None:
        self._lib.ta_monitor_set_gain(gain)

    def set_tune(self, level: int, key, version: int = VER1, out_of_key: bool = False,
                 mix: bool = False) -> None:
        # Engine, preset and tune go out together: the DLL re-snaps VER1 if they arrive alone.
        # mode3 (VER3) has no preset to send: the tune level picks its ON/MAX chain.
        self._lib.ta_monitor_set_engine(ENGINES[version])
        params = _classic(version, level, key)
        if params is not None:
            self._lib.ta_monitor_set_classic(ctypes.byref(params))
        if out_of_key != self._out_of_key:
            self._lib.ta_monitor_set_out_of_key(int(out_of_key))
            self._out_of_key = out_of_key
        if mix_level(level, mix) != self._mix:
            self._mix = mix_level(level, mix)
            self._lib.ta_monitor_set_mix(self._mix)
        tonic, minor = key if key is not None else (-1, False)
        self._lib.ta_monitor_set_tune(level, tonic, int(minor))

    def input_rms(self):
        return float(self._lib.ta_monitor_input_rms())

    def output_rms(self):
        return float(self._lib.ta_monitor_output_rms())

    def peak(self) -> float:
        return float(self._lib.ta_monitor_peak())

    def pitch(self):
        values = [ctypes.c_float() for _ in range(3)]
        self._lib.ta_monitor_pitch(*(ctypes.byref(v) for v in values))
        return tuple(v.value for v in values)

    def info(self) -> _Info:
        info = _Info()
        self._lib.ta_monitor_get_info(ctypes.byref(info))
        return info

    def alive(self) -> bool:
        return self.running and bool(self._lib.ta_monitor_running())

    def tap(self, on: bool) -> None:
        self._lib.ta_monitor_tap(1 if on else 0)

    def read(self, max_frames: int = 4096) -> bytes:
        buffer = (ctypes.c_int16 * max_frames)()
        frames = self._lib.ta_monitor_read(buffer, max_frames)
        return bytes(buffer)[: frames * 2]

    def tap_filled(self) -> int:
        """Silent frames the DLL put into the tap for frames the device lost."""
        return int(self._lib.ta_monitor_tap_filled())

    def tap_start_time(self) -> float | None:
        """time.perf_counter() at which the device captured the tap's first frame, or None."""
        value = float(self._lib.ta_monitor_tap_start_time())
        return value or None


class NativeCaptureAudio:
    """sounddevice-shaped input for Recorder that reads the monitor's microphone.

    With exclusive capture nothing else can open the mic, so the recording takes the
    exact samples the monitor captured (48 kHz mono int16).
    """

    RATE = 48000

    def __init__(self, base, monitor: NativeMonitor):
        self.base = base
        self.monitor = monitor

    def query_devices(self, device=None, kind=None):
        info = self.base.query_devices(device, kind)
        return dict(info, default_samplerate=self.RATE) if device is not None else info

    def check_input_settings(self, **kwargs):
        if kwargs.get("samplerate") != self.RATE or kwargs.get("channels") != 1 or kwargs.get("dtype") != "int16":
            raise ValueError("모니터 입력은 48 kHz 모노 16-bit만 제공합니다.")

    def RawInputStream(self, callback=None, **kwargs):
        return _TapStream(self.monitor, callback)


class _TapStream:
    def __init__(self, monitor: NativeMonitor, callback):
        self.monitor = monitor
        self.callback = callback
        self.active = False
        self.first_frame_time = None  # set by stop()
        self.filled_frames = 0  # set by stop(): silence put in for frames the device lost
        self._filled_at_start = 0
        self._stop = threading.Event()
        self._thread = None

    def _deliver(self) -> int:
        data = self.monitor.read()
        if data:
            self.callback(data, len(data) // 2, None, False)
        return len(data)

    def _pump(self):
        while not self._stop.is_set():
            if not self.monitor.alive():
                self.active = False  # the recorder reports the interruption
                return
            if not self._deliver():
                time.sleep(0.004)

    def start(self):
        self.first_frame_time = None
        self._filled_at_start = self.monitor.tap_filled()
        self.monitor.tap(True)
        self.active = True
        self._stop.clear()
        self._thread = threading.Thread(target=self._pump, name="Monitor tap", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(2)
        while self._deliver():  # the last samples before stop still belong to the take
            pass
        # The device's stamp of the take's first frame; lost frames came as silence, so the
        # whole take keeps this timeline.
        self.first_frame_time = self.monitor.tap_start_time()
        self.filled_frames = self.monitor.tap_filled() - self._filled_at_start
        self.monitor.tap(False)
        self.active = False

    def close(self):
        pass



class LoopbackCapture:
    """What every other app plays (the MR in a browser), from the DLL's process loopback.

    This app's own sound is left out, so the live monitor never leaks into it. 48 kHz
    stereo int16; frame k is ``start_time + k / RATE`` on time.perf_counter's clock, and
    stretches in which nothing plays come as silence. One capture at a time.
    """

    RATE = 48000
    CHANNELS = 2

    def __init__(self):
        self._lib = binding._load()
        self.start_time = 0.0

    def start(self) -> None:
        error = ctypes.create_string_buffer(512)
        if not self._lib.ta_loopback_start(error, 512):
            raise OSError(error.value.decode(errors="replace") or "MR 녹음을 시작할 수 없습니다.")
        self.start_time = float(self._lib.ta_loopback_start_time())

    def start_process(self, pid: int) -> None:
        error = ctypes.create_string_buffer(512)
        if not self._lib.ta_loopback_start_process(pid, error, 512):
            raise OSError(error.value.decode(errors="replace") or "앱 소리를 열 수 없습니다.")
        self.start_time = float(self._lib.ta_loopback_start_time())

    def read(self, max_frames: int = 9600) -> bytes:
        """Captured frames not read yet (also after stop), interleaved stereo int16."""
        buffer = (ctypes.c_int16 * (max_frames * self.CHANNELS))()
        frames = self._lib.ta_loopback_read(buffer, max_frames)
        return bytes(buffer)[: frames * 2 * self.CHANNELS]

    def alive(self) -> bool:
        return bool(self._lib.ta_loopback_running())

    def dropped(self) -> int:
        """Frames lost because nobody read them for 10 s."""
        return int(self._lib.ta_loopback_dropped())

    def stop(self) -> None:
        self._lib.ta_loopback_stop()
