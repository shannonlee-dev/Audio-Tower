"""ctypes binding of ta_tune.dll (vocal-tune-engine, C ABI version 21).

The DLL holds every tune engine, the low-latency WASAPI monitor and the backing-track
capture. AutoTune tunes one stream (live fallback or a saved take); NativeMonitor runs the
whole live path in the DLL's audio thread; NativeCaptureAudio lets the recorder take the
monitor's samples; LoopbackCapture records what the other apps play (the MR).
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

# Internal DSP strengths. MAX switches notes almost as soon as the voice is closer to
# another, so the voice jumps in more mechanical steps (the hard trap-vocal sound).
OFF, ON, MAX = 0, 1, 2
# Versions: VER1 = the original hard tune (engine 0); VER2 = gentle Classic tune (engine 1);
# VER3 = mode3, a mixed vocal chain (cleanup -> Classic tune -> mixing -> reverb/delay ->
# limiter, engine 2) whose ON/MAX presets are fixed inside the DLL. Only mode3 itself at MAX
# (VER3 에코) has the delay: since v20 the mix after the other engines has none.
# VER8 STAGE (engine 6, v20): Grip's note logic held tighter; with the mix the DLL uses the
# chain's STAGE preset (its tone and a small long room) instead of ON/MAX. Since v21 VER9
# CLEAN takes the mix too, so the mix follows every tune engine the app asks it for.
# Without a key (비트 키 크로매틱, v21) no engine looks for one in the singing: every version
# tunes to the nearest of all 12 semitones at once. The DLL does it for VER1 and the GRIP
# family; Classic (VER2) gets HARD below; mode3 MAX (VER3 에코) already is that hard tune.
VER1, VER2, VER3 = 1, 2, 3
GRIP, GLIDE, STAGE, CLEAN = 5, 7, 8, 9
ENGINES = {VER1: 0, VER2: 1, VER3: 2, GRIP: 3, GLIDE: 4, CLEAN: 5, STAGE: 6}
# VER2 ON is the public 자연 preset: a 30 ms retune (measured correction time constant about
# 30 ms), Humanize 30 so held vibrato passes (about 98% of its depth, never more), vibrato
# ignored when choosing the note, and no Flex (Flex 30 left notes sung 35 cents or more off
# entirely uncorrected). These apply with a beat key; without one Classic runs HARD.
PRESETS = {
    (VER2, ON): dict(retune_ms=30.0, humanize=30.0, flex=0.0, hysteresis_cents=12.0, eps=0.10, ignore_vibrato=1),
    (VER2, MAX): dict(retune_ms=20.0, humanize=20.0, flex=20.0, hysteresis_cents=12.0, eps=0.10, ignore_vibrato=1),
}
# 비트 키 크로매틱: instant retune, no Humanize or Flex, vibrato flattened, 3 cents of note
# hysteresis - the tuner of mode3 MAX (VER3 에코) in vocal_chain.h.
HARD = dict(retune_ms=0.0, humanize=0.0, flex=0.0, hysteresis_cents=3.0, eps=0.10, ignore_vibrato=0)
DLL_VERSION = 21


_lib = None  # the loaded DLL, once


class _ClassicParams(ctypes.Structure):
    _fields_ = [(name, ctypes.c_float) for name in
                ("retune_ms", "humanize", "flex", "hysteresis_cents", "eps")] + [
        ("ignore_vibrato", ctypes.c_int32)]


def _classic(version: int, level: int, key=None):
    """ctypes params for a Classic version/level, or None when no preset applies. Without a
    key (크로매틱) a tuning Classic is HARD."""
    preset = PRESETS.get((version, level))
    if preset and key is None:
        preset = HARD
    return _ClassicParams(**preset) if preset else None


def _dll_path() -> Path:
    name = "libta_tune.dylib" if sys.platform == "darwin" else "ta_tune.dll"
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "tune" / name
    return Path(__file__).resolve().parent / name


def _load():
    global _lib
    if _lib is None:
        if sys.platform not in ("win32", "darwin"):
            raise OSError("이 환경에서 튠 엔진을 사용할 수 없습니다.")
        lib = ctypes.CDLL(str(_dll_path()))
        lib.ta_version.restype = ctypes.c_int
        # Version first: an older DLL lacks symbols declared below (AttributeError, which
        # available() would not catch) - it must read as "unavailable" instead.
        if lib.ta_version() != DLL_VERSION:
            raise OSError("하드튠 엔진 버전이 맞지 않습니다.")
        _bind(lib)
        lib.ta_set_level.argtypes = [ctypes.c_void_p, ctypes.c_int32]
        lib.ta_set_level_hint.argtypes = [ctypes.c_void_p, ctypes.c_float]
        lib.ta_set_out_of_key.argtypes = [ctypes.c_void_p, ctypes.c_int32]
        lib.ta_set_mix.argtypes = [ctypes.c_void_p, ctypes.c_int32]
        if sys.platform == "win32":
            from ..platforms.windows.native import bind_streams
            bind_streams(lib)
        _lib = lib
    return _lib


def _bind(lib) -> None:
    """Declare the C signatures every version-6+ DLL has (the later additions are in
    _load). Tests also bind the version-6 and -7 baseline DLLs with it."""
    lib.ta_create.argtypes = [ctypes.c_double]
    lib.ta_create.restype = ctypes.c_void_p
    lib.ta_destroy.argtypes = [ctypes.c_void_p]
    lib.ta_latency.argtypes = [ctypes.c_void_p]
    lib.ta_latency.restype = ctypes.c_int64
    lib.ta_process_i16.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int32]
    lib.ta_set_strength.argtypes = [ctypes.c_void_p, ctypes.c_float]
    lib.ta_set_key.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32]
    lib.ta_key.argtypes = [ctypes.c_void_p]
    lib.ta_key.restype = ctypes.c_int32
    lib.ta_create_ex.argtypes = [ctypes.c_double, ctypes.c_int32]
    lib.ta_create_ex.restype = ctypes.c_void_p
    lib.ta_set_engine.argtypes = [ctypes.c_void_p, ctypes.c_int32]
    lib.ta_set_classic.argtypes = [ctypes.c_void_p, ctypes.POINTER(_ClassicParams)]
    lib.ta_state.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(ctypes.c_float)] * 3


def mix_level(level: int, mix: bool) -> int:
    """The DLL's mix level: the tune level's preset (no delay since v20), ON without tuning."""
    return (level or ON) if mix else 0


def available() -> bool:
    try:
        _load()
        return True
    except OSError:
        return False


class AutoTune:
    """One stream's pitch-correction state. Not thread-safe; one caller at a time."""

    def __init__(self, rate: int, level: int = ON, key=None, live: bool = True,
                 version: int = VER1, level_hint: float | None = None, out_of_key: bool = False,
                 mix: bool = False):
        """key: (tonic, minor) of the beat, or None = 크로매틱: every version snaps to the
        nearest semitone at once (no key is looked for in the singing).
        level_hint: voiced RMS (dBFS) to start mode3's AutoLevel from (VER3 only).
        out_of_key: with a key in use, a note outside it that is sung on pitch and held
        (about 60 ms) is kept instead of snapped into the key.
        mix: VER3's chain without its tuner after the tuned voice of any engine (VER8 STAGE:
        its STAGE preset) or after the plain voice (VER3 at OFF); a tuning VER3 already is
        the mix."""
        self._lib = _load()
        # Live: ~11 ms look-ahead. Files: ~21 ms, slightly cleaner (delay is irrelevant).
        self._handle = self._lib.ta_create_ex(float(rate), 1 if live else 0)
        if not self._handle:
            raise OSError(f"하드튠을 {rate} Hz로 시작할 수 없습니다.")
        self._lib.ta_set_engine(self._handle, ENGINES[version])
        params = _classic(version, level, key)
        if params is not None:
            self._lib.ta_set_classic(self._handle, ctypes.byref(params))
        if version == VER3:
            self._lib.ta_set_level(self._handle, level)
        self._lib.ta_set_strength(self._handle, 1.0 if level == MAX else 0.0)
        if key is not None:
            self._lib.ta_set_key(self._handle, key[0], int(key[1]))
        if out_of_key:  # a new tuner starts strict
            self._lib.ta_set_out_of_key(self._handle, 1)
        if mix:
            self._lib.ta_set_mix(self._handle, mix_level(level, True))
        # Last: selecting the engine (and ta_reset) clears the hint.
        if (version == VER3 or mix) and level_hint is not None:
            self._lib.ta_set_level_hint(self._handle, level_hint)
        self.rate = rate
        self.latency = int(self._lib.ta_latency(self._handle))

    def state(self):
        """(detected Hz, target Hz, confidence) of the latest analysis; 0 Hz = unvoiced."""
        values = [ctypes.c_float() for _ in range(3)]
        if self._handle:
            self._lib.ta_state(self._handle, *(ctypes.byref(v) for v in values))
        return tuple(v.value for v in values)

    def process(self, pcm: bytes) -> bytes:
        """Mono int16 PCM in, same length out (delayed by ``latency`` frames)."""
        frames = len(pcm) // 2
        if not frames:
            return b""
        buffer = (ctypes.c_int16 * frames).from_buffer_copy(pcm[: frames * 2])
        self._lib.ta_process_i16(self._handle, buffer, buffer, frames)
        return bytes(buffer)

    def close(self) -> None:
        if self._handle:
            self._lib.ta_destroy(self._handle)
            self._handle = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
