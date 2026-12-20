"""Hard Tune bridge: native DLL loads, files are tuned in place, originals are kept."""

import math
import struct
import sys
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audio_tower import tune
from audio_tower.core.takes import scan_recordings, take_processing
from audio_tower.tune import native, render

RATE = 48000


def write_tone(path, hz, seconds=1.5, amplitude=6000):
    frames = int(RATE * seconds)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(
            struct.pack("<h", int(amplitude * math.sin(2 * math.pi * hz * i / RATE)))
            for i in range(frames)
        ))
    return frames


def write_voice(path, seconds=1.0, hz=226.0, amplitude=22000):
    """Voice-like test take: harmonic tone with vibrato and a fast attack, loud enough to
    drive the limiter, cut off at full level so the reverb has something to ring out."""
    frames = int(RATE * seconds)
    phase, samples = 0.0, []
    for i in range(frames):
        t = i / RATE
        phase += 2 * math.pi * hz * 2 ** (30 / 1200 * math.sin(2 * math.pi * 5.5 * t)) / RATE
        envelope = min(1.0, t / 0.03)
        value = sum(math.sin(k * phase) / k for k in range(1, 7)) / 1.6
        samples.append(int(amplitude * envelope * max(-1.0, min(1.0, value))))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(struct.pack(f"<{frames}h", *samples))
    return frames


def measure_hz(path, start=0.6, seconds=0.6):
    """Zero-crossing frequency of a pure tone (linear-interpolated crossings)."""
    with wave.open(str(path), "rb") as r:
        r.setpos(int(start * RATE))
        data = r.readframes(int(seconds * RATE))
    x = struct.unpack(f"<{len(data) // 2}h", data)
    crossings = [i + x[i] / (x[i] - x[i + 1]) for i in range(len(x) - 1) if x[i] <= 0 < x[i + 1]]
    return RATE * (len(crossings) - 1) / (crossings[-1] - crossings[0])


def cents_track(path, start=1.0, seconds=1.8, window=0.05, hop=0.025):
    """Autocorrelation pitch (cents re A3) over short windows of a voiced WAV."""
    with wave.open(str(path), "rb") as r:
        r.setpos(int(start * RATE))
        data = r.readframes(int(seconds * RATE))
    x = struct.unpack(f"<{len(data) // 2}h", data)
    size, step = int(window * RATE), int(hop * RATE)
    lo, hi = int(RATE / 300), int(RATE / 150)
    pitches = []
    for begin in range(0, len(x) - size - hi, step):
        frame = x[begin:begin + size + hi]
        def corr(lag, frame=frame):
            return sum(frame[i] * frame[i + lag] for i in range(0, size, 2))
        best = max(range(lo, hi), key=corr)
        # parabolic refinement
        a, b, c = corr(best - 1), corr(best), corr(best + 1)
        denom = a - 2 * b + c
        lag = best + (0.5 * (a - c) / denom if denom else 0)
        pitches.append(1200 * math.log2(RATE / lag / 220))
    return pitches


def cents_spread(path, **kw):
    """Std-dev (cents) of autocorrelation pitch over short windows of a voiced WAV."""
    pitches = cents_track(path, **kw)
    mean = sum(pitches) / len(pitches)
    return math.sqrt(sum((p - mean) ** 2 for p in pitches) / len(pitches))


def write_vibrato(path, centre_cents, depth_cents, seconds=3.0, rate_hz=5.5, amplitude=6000):
    """Harmonic tone around A3 + centre_cents with +-depth_cents sine vibrato."""
    phase, samples = 0.0, []
    for i in range(int(RATE * seconds)):
        t = i / RATE
        phase += 2 * math.pi * 220 * 2 ** ((centre_cents + depth_cents * math.sin(2 * math.pi * rate_hz * t)) / 1200) / RATE
        samples.append(int(amplitude * sum(math.sin(k * phase) / k for k in range(1, 9)) / 2))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def write_melody(path):
    """1.6 s sung line: three notes with vibrato, a step up, a gap and a lower note, so a
    render exercises note changes, held notes, the mix and its tail."""
    samples = []
    for hz, cents in ((226.0, 0), (249.0, 30), (0.0, 0), (296.0, -20)):
        n = int(0.4 * RATE)
        if not hz:
            samples += [0] * n
            continue
        phase = 0.0
        for i in range(n):
            phase += 2 * math.pi * hz * 2 ** ((cents + 25 * math.sin(2 * math.pi * 5.5 * i / RATE)) / 1200) / RATE
            fade = min(1.0, i / 480, (n - i) / 480)
            samples.append(int(9000 * fade * sum(math.sin(k * phase) / k for k in range(1, 6))))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))


# The keys 그립 and 클린 (now 플로우) used without a beat key up to version 19: their
# version-19 renders below were made with these keys, which are now manual keys.
REFERENCE_KEYS = {5: (9, False), 9: (3, False)}


def preset_render_hashes(folder, versions=(1, 3, 4, 5, 7, 9), keys=None):
    """SHA-256 of every pre-v20 preset as the app renders it: the file render (tune_file)
    and the live tuner (254-frame blocks), with and without the mix switch where it applies.
    keys: the 비트 키 per version (default REFERENCE_KEYS; a version not in it is 크로매틱)."""
    import hashlib

    from audio_tower.tune.presets import PRESETS

    keys = REFERENCE_KEYS if keys is None else keys
    source = Path(folder) / "melody.wav"
    write_melody(source)
    with wave.open(str(source)) as w:
        pcm = w.readframes(w.getnframes())
    hashes = {}
    for version in versions:
        preset, key = PRESETS[version], keys.get(version)
        for mix in sorted({preset.use_mix(False), preset.use_mix(True)}):
            if preset.strength == tune.OFF and not mix:
                continue
            out = Path(folder) / f"v{version}.wav"
            render.tune_file(source, out, preset.strength, key, version=preset.engine, mix=mix)
            hashes[f"file {version} mix={mix}"] = hashlib.sha256(out.read_bytes()).hexdigest()
            live = tune.AutoTune(RATE, preset.strength, key, version=preset.engine, mix=mix)
            try:
                data = b"".join(live.process(pcm[i:i + 508]) for i in range(0, len(pcm), 508))
                data += live.process(bytes(2 * RATE))
            finally:
                live.close()
            hashes[f"live {version} mix={mix}"] = hashlib.sha256(data).hexdigest()
    return hashes


# preset_render_hashes() with the shipped version-19 DLL (Windows, MSVC build). Version 20
# adds VER8 and takes the delay out of the mix (VER3 에코, mode3 itself, keeps it): every
# earlier preset whose render had no mix delay must render byte for byte as before.
V19_RENDERS = {
    "file 1 mix=False":
        "73430fbb29da424dead974ab09c702f01a3fe902343a8492e9dd5074ed3d976f",
    "live 1 mix=False":
        "478b91aaa0e19ab0155f95bd7dcdbcf6d76874e1953edc9c76b0546e70b15150",
    "file 1 mix=True":
        "3a71aa46d04fa5e2c2347384aaf24346d04db61417d402e6741547208860c0a6",
    "live 1 mix=True":
        "1ccff6354ba8f35e15444a033d525e89b66fffc67c1011a7a263fd5215561138",
    "file 3 mix=False":
        "5ea85987d1ccf121cd27e1a6f09f0c6a7bb6cb3ff7e3ee5c55ef799e95e34230",
    "live 3 mix=False":
        "af32cffd16dd1d354beab32293a016edccadfa57c00e7de9abc12282728f7b14",
    "file 3 mix=True":
        "5ea85987d1ccf121cd27e1a6f09f0c6a7bb6cb3ff7e3ee5c55ef799e95e34230",
    "live 3 mix=True":
        "af32cffd16dd1d354beab32293a016edccadfa57c00e7de9abc12282728f7b14",
    "file 4 mix=True":
        "c40b8a47b29520358deef768ff7ab6e387a2f17ec64a095d7fb2a68d2d8c9fdb",
    "live 4 mix=True":
        "3a51a3fe816aa14f8a1783dc4394db7c72409604abc34b71fabb412d9b4b5470",
    "file 5 mix=True":
        "dfd2e999b99fb11b54080cb91d4f7f522bb1f18164e7e93b219a7ed272cfe31b",
    "live 5 mix=True":
        "91f19b9d6af1ad70e03e54d09573e5dd6cd00c27454c21105c999b83fb024642",
    "file 9 mix=False":
        "67564bab406c2c35a58d7bbfab427c0f72105304f8cb8bdcc06ab4c028df0460",
    "live 9 mix=False":
        "ac3b2277d4627c3ec2e33456699fe1076e0d39d94c7c906e6fbc5c0bfe11c643",
}

# Version 20: the renders whose version-19 mix had the delay (VER1 is MAX: mix level 2).
NO_MIX_DELAY_RENDERS = {
    "file 1 mix=True":
        "fe122624dbcc5e8706cd3148b330457e3a1ffbb7c64172e359e9fe191ccfba32",
    "live 1 mix=True":
        "181399a8efd5db78f04e39493bbe52a7a0cba9af75da43aee9fbf2e5b60ac8ec",
}

# Version 21, 비트 키 크로매틱: every tune preset is the hard chromatic tune, the nearest
# semitone at once (tune.native.HARD for 자연, the DLL for the others). 스냅 (VER1) and 에코
# (VER3) render as before (V19_RENDERS, NO_MIX_DELAY_RENDERS); these are the others.
CHROMATIC_RENDERS = {
    "file 2 mix=False":
        "1d228b23b059c34165958affebd4c7fbf4ba9a0469c6d04204180cb170bfebf5",
    "live 2 mix=False":
        "67b6620c0b846190aa43fee3a57c52cf3a621f6d65d1f4decdb15440bdd7fd36",
    "file 2 mix=True":
        "4401576e1456a1995590d6db3131d52fbd2794671ee616775e742707b2764ba2",
    "live 2 mix=True":
        "8bf07394b5c03169d70357c690cbaa9fad5971b3dcf2d9ae224d7cb64aa47def",
    "file 5 mix=True":
        "b7ecb40bf08fe289cf4afa2a2817c6642e08ac6b0f9769142fbc55217e7a5b2a",
    "live 5 mix=True":
        "70d7d883be7006dd95555a661074d0f4b09915de35d45dbf2692f15de072dd90",
    "file 7 mix=True":
        "a71b81ee7dc9d5c7feb1e9fe0933d2f1ae535a14e021bf2d2e09055972167514",
    "live 7 mix=True":
        "8231dae80821dfcbb73fbe24d6da9f5d4b0054a04a28a3ff7d3e2f3e30b37ca0",
    "file 8 mix=True":
        "dc7ed7bf1dca9448f278f3c2177c65b3d1041cf543c4b5adb1eb3a361a05f1b6",
    "live 8 mix=True":
        "574d67f14fd7b7ac9a2213a5c80cf32532bb562c657f917aafeda0465b266a19",
    "file 9 mix=False":
        "fab7582251965e2f73fba76804f428b703fe3b33ad98b640f27c364c869cee94",
    "live 9 mix=False":
        "4d859de24445a7d744525948a05651ac2cf14f7ba4e182ac39a4a5983a4df3bf",
}

# With a beat key 자연, 글라이드 and 무대 render byte for byte as with the version-20 DLL
# (recorded with it, A major); 그립 and 플로우 with a key are in V19_RENDERS.
KEYED_RENDERS = {
    "file 2 mix=False":
        "82de2d5b49b181d617521e300c77fa061904bccb79df729d6cdca5e677900a2a",
    "live 2 mix=False":
        "bf226905a267a126478a6362200bdaf95cb27e3d15f07dfc3535f67da8867210",
    "file 2 mix=True":
        "5ee94af446316de9e64a34cf7c2a458ef44dc26dff1dc608616bc4b4242539f9",
    "live 2 mix=True":
        "bd1e6b444e31975d87317b8132b07877614415acb5f9457564c866ffd8db4e19",
    "file 7 mix=True":
        "7b1c4c2551461b7225c2e0cd75cddbe1664281dab685c697622307eb4a9b1a13",
    "live 7 mix=True":
        "1e74340ce2fcdd348353b8c9b8cb1a399d571881ea00cf8364e961655ecf11b1",
    "file 8 mix=True":
        "30e49c4272571a9f5774a252d1e3e6016f1799bc9a8611dca4170dde38aacf70",
    "live 8 mix=True":
        "722a5c56fb42410836557d3aacda8315e35b7fc4016a226ec1066d002a4a2aae",
}


class NoteNameTests(unittest.TestCase):
    def test_korean_octave_names_and_tuning_advice(self):
        def hz(midi, cents=0):
            return 440 * 2 ** ((midi - 69 + cents / 100) / 12)

        g3 = tune.describe_pitch(hz(55))
        self.assertEqual((g3["label"], g3["letter"], g3["advice"]), ("1옥타브 솔", "G3", "정확합니다"))
        self.assertEqual(tune.describe_pitch(hz(60))["label"], "2옥타브 도")   # middle C
        self.assertEqual(tune.describe_pitch(hz(69))["label"], "2옥타브 라")   # A4
        self.assertEqual(tune.describe_pitch(hz(72))["label"], "3옥타브 도")   # C5
        self.assertEqual(tune.describe_pitch(hz(58))["label"], "1옥타브 라#")
        sharp = tune.describe_pitch(hz(55, 18))
        self.assertEqual((sharp["cents"], sharp["advice"]), (18, "조금 높습니다"))
        self.assertEqual(tune.describe_pitch(hz(55, -40))["advice"], "낮습니다")
        self.assertIsNone(tune.describe_pitch(0))


class TakeRecordTests(unittest.TestCase):
    def test_legacy_raw_without_record_is_tune(self):
        with TemporaryDirectory() as temp:
            take = Path(temp) / "take.wav"
            write_tone(take, 220.0, seconds=0.1)
            self.assertIsNone(take_processing(take))
            (take.parent / ".raw").mkdir()
            write_tone(take.parent / ".raw" / "take.wav", 220.0, seconds=0.1)
            self.assertEqual(take_processing(take), "tune")
            # A take gated by the removed noise gate keeps its badge.
            (take.parent / ".raw" / "take.json").write_text('{"tune": false, "gate": true}', encoding="utf-8")
            self.assertEqual(take_processing(take), "gate")
            (take.parent / ".raw" / "take.json").write_text("not json", encoding="utf-8")
            self.assertEqual(take_processing(take), "tune")


class _OldLib:
    """Stand-in for an older ta_tune.dll: version 5 lacks engine selection, version 6
    lacks the mode3 level calls, version 7 the gate, version 8 the MR capture, version 9
    the out-of-key mode and the tap timing, version 10 the mix."""

    MISSING = {
        5: ("ta_set_engine", "ta_set_classic", "ta_monitor_set_engine", "ta_monitor_set_classic",
            "ta_set_level", "ta_set_level_hint"),
        6: ("ta_set_level", "ta_set_level_hint", "ta_set_gate", "ta_set_gate_floor_hint", "ta_monitor_set_gate"),
        7: ("ta_set_gate", "ta_set_gate_floor_hint", "ta_monitor_set_gate"),
        8: ("ta_loopback_start", "ta_loopback_start_time", "ta_loopback_read", "ta_loopback_dropped"),
        9: ("ta_set_out_of_key", "ta_monitor_set_out_of_key", "ta_monitor_tap_start_time",
            "ta_monitor_tap_filled"),
        10: ("ta_set_mix", "ta_monitor_set_mix"),
        12: ("ta_monitor_start_dual",),
        13: (),  # no Grip engine
        14: (),  # Grip only
        15: (),
        16: (),
        17: (),
        18: (),
        19: (),  # no Stage engine (VER8)
        11: ("ta_loopback_start_process",),
    }

    def __init__(self, version=5):
        self.version = version

    def __getattr__(self, name):
        if name in self.MISSING[self.version]:
            raise AttributeError(f"function '{name}' not found")
        fn = _Fn(self.version if name == "ta_version" else 0)
        setattr(self, name, fn)
        return fn


class _Fn:
    def __init__(self, result):
        self.result = result

    def __call__(self, *args):
        return self.result


class OldDllTests(unittest.TestCase):
    def test_older_dll_is_unavailable_not_a_crash(self):
        """A DLL without the new symbols makes song mode fall back instead of raising."""
        from unittest.mock import patch

        for version in (5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19):
            with self.subTest(version=version), patch.object(native, "_lib", None), \
                    patch.object(native.sys, "platform", "win32"), \
                    patch.object(native.ctypes, "CDLL", return_value=_OldLib(version)):
                self.assertFalse(tune.available())
                self.assertIsNone(native._lib)
                with self.assertRaises(OSError):
                    native._load()


class PresetTests(unittest.TestCase):
    def test_only_remaining_versions_are_selectable(self):
        from audio_tower.tune.presets import DRY, PRESETS, TUNES
        self.assertEqual(list(PRESETS), [1, 2, 3, 4, 5, 7, 8, 9])
        self.assertEqual(DRY, 4)
        self.assertEqual(TUNES, [1, 2, 3, 5, 7, 8, 9])  # 원음 is no tune: its own switch
        self.assertNotIn(6, native.ENGINES)
        self.assertEqual(native.ENGINES[8], 6)

    def test_natural_is_classic_with_measured_settings(self):
        """VER2 자연: with a beat key the Classic engine at ON with a 30 ms retune, Humanize
        kept for the vibrato, vibrato ignored when choosing the note, no Flex; 믹스 optional.
        With 비트 키 크로매틱 it is the hard tune (HARD: mode3 MAX's tuner)."""
        from audio_tower.tune.presets import PRESETS, mix_state, version_label
        natural = PRESETS[2]
        self.assertEqual(version_label(2), "자연 VER2")
        self.assertEqual((natural.engine, natural.strength), (tune.VER2, tune.ON))
        self.assertEqual(native.PRESETS[(tune.VER2, tune.ON)],
                         dict(retune_ms=30.0, humanize=30.0, flex=0.0, hysteresis_cents=12.0,
                              eps=0.10, ignore_vibrato=1))
        self.assertTrue(natural.mix_switch)
        on = native._classic(tune.VER2, tune.ON, (9, True))
        self.assertEqual((on.retune_ms, on.humanize, on.ignore_vibrato), (30.0, 30.0, 1))
        self.assertEqual(native.HARD, dict(retune_ms=0.0, humanize=0.0, flex=0.0,
                                           hysteresis_cents=3.0, eps=0.10, ignore_vibrato=0))
        hard = native._classic(tune.VER2, tune.ON)  # no key: 크로매틱
        self.assertEqual((hard.retune_ms, hard.humanize, hard.flex, hard.hysteresis_cents,
                          hard.ignore_vibrato), (0.0, 0.0, 0.0, 3.0, 0))
        self.assertEqual(mix_state(2, True, True), (True, ""))
        self.assertEqual(mix_state(2, True, False), (False, ""))

    def test_no_preset_looks_for_a_key(self):
        """비트 키 크로매틱 is one rule for every preset: no key is found in the singing (the
        DLL dropped it in version 21), and no preset keeps a key of its own."""
        from audio_tower.tune.presets import CHROMATIC, CHROMATIC_HINT, PRESETS
        self.assertEqual(native.DLL_VERSION, 21)
        self.assertEqual((CHROMATIC, CHROMATIC_HINT), ("크로매틱", "반음 단위"))
        self.assertFalse(any(hasattr(p, "finds_key") or hasattr(p, "default_key")
                             for p in PRESETS.values()))
        self.assertFalse(any("찾습니다" in p.description for p in PRESETS.values()))
        self.assertEqual(PRESETS[9].name, "플로우")

    def test_no_tune_has_no_version_prefix_and_keeps_pitch_off(self):
        from audio_tower.tune.presets import PRESETS, version_label

        self.assertEqual(version_label(4), "원음")
        self.assertEqual(PRESETS[4].strength, tune.OFF)
        self.assertTrue(PRESETS[4].use_mix(True))
        self.assertFalse(PRESETS[4].use_mix(False))

    def test_grip_selects_its_own_engine_without_classic_parameters(self):
        from audio_tower.tune.presets import PRESETS
        grip = PRESETS[5]
        self.assertEqual(native.ENGINES[grip.engine], 3)
        self.assertIsNone(native._classic(grip.engine, grip.strength))
        self.assertIsNone(native._classic(grip.engine, tune.OFF))

    def test_stage_is_a_mixed_preset(self):
        """VER8 무대: its own engine (6), no Classic parameters; with the mix (the switch
        decides, as for every preset but 에코) a tail longer than the others'."""
        from audio_tower.tune.presets import PRESETS, version_label
        stage = PRESETS[8]
        self.assertEqual(version_label(8), "무대 VER8")
        self.assertEqual(native.ENGINES[stage.engine], 6)
        self.assertFalse(stage.use_mix(False))
        self.assertTrue(stage.use_mix(True))
        self.assertIsNone(native._classic(stage.engine, stage.strength))
        self.assertEqual(render.tail_seconds(stage.engine), render.STAGE_TAIL_MAX_SECONDS)
        self.assertGreater(render.STAGE_TAIL_MAX_SECONDS, 2.0)
        self.assertEqual(render.tail_seconds(tune.VER3), render.TAIL_MAX_SECONDS)

    def test_ver3_is_mode3_without_classic_presets(self):
        """VER3 is the mode3 chain (engine 2); its presets live in the DLL, not in PRESETS."""
        self.assertEqual({version for version, _ in native.PRESETS}, {tune.VER2})
        self.assertIsNone(native._classic(tune.VER3, tune.ON))
        self.assertIsNone(native._classic(tune.VER3, tune.MAX))


def write_samples(path, samples):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def sine_samples(seconds, rms_dbfs, hz=220.0):
    amplitude = 32768 * 10 ** (rms_dbfs / 20) * math.sqrt(2)
    return [int(amplitude * math.sin(2 * math.pi * hz * i / RATE)) for i in range(int(seconds * RATE))]


def beat_bleed(seconds, rms_dbfs, seed=3):
    """Headphone beat bleed: a 60 Hz kick and 30 ms noise hits (snare/hat) on every half
    beat at 90 BPM, quiet on average but with hits well above -45 dBFS."""
    import random

    rng = random.Random(seed)
    n = int(seconds * RATE)
    x = [0.0] * n
    step = int(RATE * 60 / 90 / 2)
    for start in range(0, n, step):
        for i in range(min(int(0.15 * RATE), n - start)):  # kick
            t = i / RATE
            x[start + i] += math.sin(2 * math.pi * 60 * t) * math.exp(-t * 20)
        for i in range(min(int(0.03 * RATE), n - start)):  # hit
            x[start + i] += 0.8 * rng.gauss(0, 1) * math.exp(-i / RATE * 60)
    scale = 32768 * 10 ** (rms_dbfs / 20) / math.sqrt(sum(v * v for v in x) / n)
    return [int(v * scale) for v in x]


class VoicedLevelTests(unittest.TestCase):
    def level(self, samples):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "take.wav"
            write_samples(path, samples)
            with wave.open(str(path), "rb") as r:
                level = render.voiced_rms_dbfs(r)
                self.assertEqual(r.tell(), 0)  # rewound for the render
            return level

    def test_beat_bleed_intro_does_not_set_the_level(self):
        """The take usually starts with headphone beat bleed; the hint must be the voice's
        level, not the bleed's drum hits (the first 3 s alone gave about -40 here)."""
        for bleed_db in (-55.0, -45.0):
            with self.subTest(bleed=bleed_db):
                samples = beat_bleed(10.0, bleed_db) + sine_samples(4.0, -20.0)
                self.assertAlmostEqual(self.level(samples), -20.0, delta=2.0)

    def test_whole_take_counts_frames_near_the_loud_end(self):
        # 1 s silence, 1 s at -30 dBFS (over 20 dB under the loud part: not counted),
        # 1 s silence, then 2 s at -6 dBFS - after the first 3 s, still counted.
        samples = [0] * RATE + sine_samples(1.0, -30.0) + [0] * RATE + sine_samples(2.0, -6.0)
        self.assertAlmostEqual(self.level(samples), -6.0, delta=0.3)
        # Frames within 20 dB of the loud end count, as a power mean.
        samples = sine_samples(2.0, -6.0) + sine_samples(2.0, -16.0)
        expected = 10 * math.log10((10 ** -0.6 + 10 ** -1.6) / 2)
        self.assertAlmostEqual(self.level(samples), expected, delta=0.3)

    def test_rumble_is_high_passed_like_the_chain(self):
        # Voice at -26 dBFS over 20 Hz rumble at -14 dBFS: after the 90 Hz high-pass the
        # rumble is ~ -42 dBFS and barely counts.
        voice = sine_samples(3.0, -26.0)
        rumble = sine_samples(3.0, -14.0, hz=20.0)
        self.assertAlmostEqual(self.level([a + b for a, b in zip(voice, rumble, strict=True)]), -26.0, delta=1.0)

    def test_silent_take_has_no_voiced_level(self):
        self.assertIsNone(self.level([50, -50] * (RATE // 2)))  # about -56 dBFS
        self.assertIsNone(self.level([0] * RATE))


class FakeLib:
    """Stands in for the DLL: records every call; processing leaves the audio unchanged."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def call(*args):
            self.calls.append((name,) + args[1:])
            return {"ta_create_ex": 1, "ta_latency": 0}.get(name, 0)
        return call


class TuneFileHintTests(unittest.TestCase):
    def test_ver3_render_starts_the_autolevel_from_the_whole_take_level(self):
        from unittest.mock import patch

        with TemporaryDirectory() as temp:
            source = Path(temp) / "take.wav"
            write_samples(source, beat_bleed(4.0, -55.0) + sine_samples(2.0, -20.0))
            with wave.open(str(source), "rb") as r:
                expected = render.voiced_rms_dbfs(r)
            for version in (tune.VER1, tune.VER2, tune.VER3):
                lib = FakeLib()
                with self.subTest(version=version), patch.object(native, "_load", return_value=lib):
                    tune.tune_file(source, Path(temp) / "out.wav", tune.ON, version=version)
                    hints = [c[1] for c in lib.calls if c[0] == "ta_set_level_hint"]
                    if version == tune.VER3:
                        self.assertEqual(len(hints), 1)
                        self.assertAlmostEqual(hints[0], expected, places=6)
                        self.assertAlmostEqual(hints[0], -20.0, delta=2.0)
                    else:
                        self.assertEqual(hints, [])


@unittest.skipUnless(sys.platform in ("win32", "darwin"), "native DSP")
class AutoTuneTests(unittest.TestCase):
    def test_grip_moves_a_flat_b_to_b_in_the_reference_scale(self):
        from audio_tower.tune.presets import PRESETS
        grip = PRESETS[5]
        with TemporaryDirectory() as folder:
            source, out = Path(folder) / "in.wav", Path(folder) / "out.wav"
            write_tone(source, 237.0)
            tune.tune_file(source, out, grip.strength, REFERENCE_KEYS[5], version=grip.engine,
                           mix=True)
            self.assertAlmostEqual(measure_hz(out), 246.94, delta=1.0)

    def test_grip_limits_vowel_formant_drift_when_pitch_rises(self):
        # Synthetic 119 Hz vowel, with known resonances. Tuning to B2 raises
        # harmonics by 3.76%. Measure the envelope separately from the pitch.
        peaks = [(640, 110, 1), (1510, 100, .75), (2710, 115, .5)]
        weights = [sum(g / (1 + ((119*k-f)/width)**2) for f, width, g in peaks)
                   for k in range(1, 42)]
        wavelet = [sum(w * math.sin(k*phase) for k, w in enumerate(weights, 1))
                   for phase in (2*math.pi*119*i/RATE for i in range(RATE//2))]
        gain = 14000 / max(map(abs, wavelet))
        pcm = struct.pack(f"<{len(wavelet)}h", *(round(x*gain) for x in wavelet))
        tuner = tune.AutoTune(RATE, key=(9, False), version=native.GRIP)
        self.addCleanup(tuner.close)
        out = struct.unpack(f"<{len(wavelet)}h", tuner.process(pcm))[RATE//4:]
        windowed = [x*(1-math.cos(2*math.pi*i/(len(out)-1))) for i, x in enumerate(out)]

        def power(freq):
            step = 2*math.pi*freq/RATE
            return sum(x*math.sin(step*i) for i, x in enumerate(windowed))**2 + sum(
                x*math.cos(step*i) for i, x in enumerate(windowed))**2

        for band, centre in [(range(4, 8), 640), (range(10, 15), 1510), (range(17, 27), 2710)]:
            freqs = [123.470825*k for k in band]
            energies = [power(f) for f in freqs]
            observed = sum(f*p for f, p in zip(freqs, energies)) / sum(energies)
            self.assertLess(abs(observed-centre), .022*centre)

    def test_grip_steps_between_vowels_and_releases_fricatives(self):
        # B3 -> C#4 across a 46 ms glide, followed by a high unvoiced sound.
        hz = [237.]*10000 + [237 + 30*i/2199 for i in range(2200)] + [267.]*12000 + [7800.]*5000
        phase, samples = 0., []
        for f in hz:
            phase += 2*math.pi*f/RATE
            samples.append(round(8500*math.sin(phase)))
        pcm = struct.pack(f"<{len(samples)}h", *samples)
        tuner = tune.AutoTune(RATE, key=(9, False), version=native.GRIP)
        self.addCleanup(tuner.close)
        self.assertEqual(tuner.latency, 8 + 168 + 106)
        out = b"".join(tuner.process(pcm[i:i+254]) for i in range(0, len(pcm), 254))
        other = tune.AutoTune(RATE, key=(9, False), version=native.GRIP, live=False)
        self.addCleanup(other.close)
        self.assertEqual(out, other.process(pcm))
        data = struct.unpack(f"<{len(samples)}h", out)
        crossings = [i for i in range(9000, 15000) if data[i] < 0 <= data[i+1]]
        periods = [RATE/(b-a) for a, b in zip(crossings, crossings[1:])]
        self.assertAlmostEqual(sum(periods[:4])/4, 246.94, delta=2)
        self.assertAlmostEqual(sum(periods[-4:])/4, 277.18, delta=2)
        self.assertLessEqual(sum(252 < p < 272 for p in periods), 5)
        self.assertEqual(data[26700:28000], tuple(samples[26700-tuner.latency:28000-tuner.latency]))

    def _singer(self, key, version=native.GRIP):
        """sing(hz, ms) feeds a sine to a live tuner and returns the note it targets after."""
        tuner = tune.AutoTune(RATE, key=key, version=version)
        self.addCleanup(tuner.close)
        phase = 0.

        def sing(hz, ms):
            nonlocal phase
            samples = []
            for _ in range(ms*48):
                phase += 2*math.pi*hz/RATE
                samples.append(round(7000*math.sin(phase)))
            tuner.process(struct.pack(f"<{len(samples)}h", *samples))
            return tuner.state()[1]

        return tuner, sing

    def test_grip_holds_a_brief_boundary_crossing_and_accepts_deliberate_steps(self):
        """With a beat key (A major) Grip times its notes: a brief crossing stays on the old
        note, a centred or held step is taken, and after a phrase a fleeting unfamiliar note
        is skipped until a long pause clears the phrase."""
        tuner, sing = self._singer((9, False))
        self.assertAlmostEqual(sing(220, 150), 220, delta=.5)
        self.assertAlmostEqual(sing(240, 18), 220, delta=.5)
        self.assertAlmostEqual(sing(220, 70), 220, delta=.5)
        self.assertAlmostEqual(sing(247, 25), 246.94, delta=.5)
        self.assertAlmostEqual(sing(220, 30), 220, delta=.5)
        self.assertAlmostEqual(sing(240, 60), 246.94, delta=.5)
        self.assertAlmostEqual(sing(247, 1100), 246.94, delta=.5)
        self.assertAlmostEqual(sing(268, 44), 246.94, delta=.5)
        self.assertAlmostEqual(sing(277, 30), 277.18, delta=.5)
        tuner.process(bytes(RATE*3))
        self.assertAlmostEqual(sing(247, 150), 246.94, delta=.5)
        self.assertAlmostEqual(sing(268, 45), 277.18, delta=.5)

    def test_without_a_key_every_grip_engine_takes_the_nearest_semitone_at_once(self):
        """비트 키 크로매틱 (DLL v21): the same brief crossing Grip holds with a key is the
        nearest semitone within 18 ms, in every engine of the Grip family, and so is a note
        outside any one key (A#, then C#)."""
        for version in (native.GRIP, native.GLIDE, native.STAGE, native.CLEAN):
            with self.subTest(version=version):
                tuner, sing = self._singer(None, version)
                self.assertAlmostEqual(sing(220, 150), 220, delta=.5)
                self.assertAlmostEqual(sing(229, 18), 233.08, delta=.5)
                self.assertAlmostEqual(sing(220, 18), 220, delta=.5)
                self.assertAlmostEqual(sing(275, 18), 277.18, delta=.5)
                self.assertEqual(tuner._lib.ta_key(tuner._handle), -1)

    def test_grip_rearticulates_a_repeated_a_without_retriggering_on_sustain(self):
        samples = [int((200 if 9000 <= i < 9300 else 10000)*math.sin(2*math.pi*440*i/RATE))
                   for i in range(16000)]
        pcm = struct.pack("<16000h", *samples)
        tuner = tune.AutoTune(RATE, key=(9, False), version=native.GRIP)
        self.addCleanup(tuner.close)
        y = struct.unpack("<16000h", tuner.process(pcm))
        crossings = [i for i in range(9740, 15999) if y[i] < 0 <= y[i+1]]
        hz = [RATE/(b-a) for a, b in zip(crossings, crossings[1:])]
        self.assertGreater(max(hz[:3]), 445)
        self.assertLess(max(hz[8:]), 445)

    def test_glide_traverses_the_gap_then_locks(self):
        phase, samples = 0., []
        for hz in [237.]*10000 + [237 + 30*i/2199 for i in range(2200)] + [267.]*20000:
            phase += 2*math.pi*hz/RATE
            samples.append(round(8500*math.sin(phase)))
        tuner = tune.AutoTune(RATE, key=(9, False), version=native.GLIDE)
        self.addCleanup(tuner.close)
        data = struct.unpack("<32200h", tuner.process(struct.pack("<32200h", *samples)))
        crossings = [i for i in range(9000, 32199) if data[i] < 0 <= data[i+1]]
        hz = [RATE/(b-a) for a, b in zip(crossings, crossings[1:])]
        self.assertGreater(sum(252 < f < 272 for f in hz), 10)
        self.assertAlmostEqual(sum(hz[-10:])/10, 277.18, delta=1)

    def test_clean_partly_follows_fast_speech_then_centres_the_held_vowel(self):
        tuner = tune.AutoTune(RATE, version=9, key=(3, False))
        self.addCleanup(tuner.close)
        phase, samples = 0., []
        for hz in [225.]*9600 + [225 + 80*i/4799 for i in range(4800)] + [305.]*9600:
            phase += 2*math.pi*hz/RATE
            samples.append(round(8000*math.sin(phase)))
        data = struct.unpack("<24000h", tuner.process(struct.pack("<24000h", *samples)))
        crossings = [i + data[i]/(data[i]-data[i+1]) for i in range(len(data)-1)
                     if data[i] < 0 <= data[i+1]]
        cycles = [(a, RATE/(b-a)) for a, b in zip(crossings, crossings[1:])]
        # The fast ramp still moves through the C4 plateau, then holds Eb4.
        ramp = [hz for i, hz in cycles if 10100 < i < 14600 and 255 < hz < 268]
        self.assertGreaterEqual(len(ramp), 7)
        self.assertGreater(max(ramp)-min(ramp), 6)
        self.assertTrue(all(abs(hz-311.13) < .5 for _, hz in cycles[-20:]))

    def test_clean_without_the_mix_locks_with_no_tail(self):
        with TemporaryDirectory() as folder:
            source, result = Path(folder)/"tone.wav", Path(folder)/"clean.wav"
            size = write_tone(source, 225)
            tune.tune_file(source, result, version=9, mix=False, key=(3, False))
            with wave.open(str(result)) as wav:
                self.assertEqual(wav.getnframes(), size)
                output = wav.readframes(size)
            self.assertAlmostEqual(measure_hz(result), 233.08, delta=1)
            with wave.open(str(source)) as wav:
                pcm = wav.readframes(size)
            live = tune.AutoTune(RATE, version=9, key=(3, False))
            self.addCleanup(live.close)
            data = b"".join(live.process(pcm[i:i+254]) for i in range(0, len(pcm), 254))
            data += live.process(bytes(RATE))
            self.assertEqual(output, data[2*live.latency:2*(live.latency+size)])
            self.assertFalse(any(data[2*(size+RATE//20):]))

    def test_mix_switch_takes_grip_glide_stage_and_flow(self):
        """DLL v21: the 믹스 switch decides for 그립, 글라이드, 무대 and 플로우 as for 스냅 and
        자연. Off, a take is the tune alone: as long as the take, about as loud as sung, no
        tail. On, the vocal chain follows: levelled louder and a reverb tail (무대: its STAGE
        room). Both in 크로매틱 and with a key."""
        def level(samples):
            return 10 * math.log10(sum(x * x for x in samples) / len(samples) / 32768 ** 2)

        with TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / "voice.wav"
            frames = write_voice(source, seconds=1.0, hz=237, amplitude=9000)
            with wave.open(str(source)) as w:
                sung = level(struct.unpack(f"<{frames}h", w.readframes(frames)))
            for version in (native.GRIP, native.GLIDE, native.STAGE, native.CLEAN):
                for key in (None, (9, False)):
                    with self.subTest(version=version, key=key):
                        off, on = folder / "off.wav", folder / "on.wav"
                        tune.tune_file(source, off, tune.ON, key, version=version, mix=False)
                        tune.tune_file(source, on, tune.ON, key, version=version, mix=True)
                        with wave.open(str(off)) as w:
                            self.assertEqual(w.getnframes(), frames)
                            dry = struct.unpack(f"<{frames}h", w.readframes(frames))
                        with wave.open(str(on)) as w:
                            n = w.getnframes()
                            wet = struct.unpack(f"<{n}h", w.readframes(n))
                        self.assertLess(abs(level(dry) - sung), 1.5)
                        self.assertGreater(level(wet[:frames]) - level(dry), 1)  # AutoLevel, comps
                        tail = (n - frames) / RATE
                        self.assertGreater(tail, 0.3)
                        self.assertGreater(level(wet[frames:frames + RATE // 5]), -60)

    def test_removed_engine_id_is_ignored(self):
        tuner = tune.AutoTune(RATE, version=tune.VER1)
        self.addCleanup(tuner.close)
        lib = native._load()
        lib.ta_set_engine(tuner._handle, 7)
        self.assertEqual(lib.ta_latency(tuner._handle), tuner.latency)

    def test_timbres_cross_live_file_boundary(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "input.wav"
            write_voice(source, hz=237)
            with wave.open(str(source)) as stream:
                pcm = stream.readframes(RATE)
        outputs = set()
        for version in (5, 7):
            live = tune.AutoTune(RATE, key=(9, False), version=version)
            file = tune.AutoTune(RATE, key=(9, False), version=version, live=False)
            self.addCleanup(live.close)
            self.addCleanup(file.close)
            out = b"".join(live.process(pcm[i:i+254]) for i in range(0, len(pcm), 254))
            self.assertEqual(out, file.process(pcm))
            self.assertEqual(live.latency, 282)
            self.assertAlmostEqual(live.state()[1], 246.94, delta=1)
            outputs.add(out)
        self.assertEqual(len(outputs), 2)

    def test_dll_loads_with_fixed_latency(self):
        self.assertTrue(tune.available())
        tuner = tune.AutoTune(RATE)
        self.assertEqual(tuner.latency, 144)  # live: 3.0 ms on attacks and consonants
        self.assertEqual(tune.AutoTune(RATE, live=False).latency, 1024)  # files: cleaner
        self.assertEqual(len(tuner.process(bytes(960))), 960)
        tuner.close()

    @unittest.skipUnless(sys.platform == "win32", "hashes of the MSVC build")
    def test_existing_presets_render_like_v19(self):
        """Version 20 adds VER8 and removes the mix's delay: VER1/3/4/5/9, with and
        without the mix, file and live, are byte-identical to the version-19 DLL, except
        the one preset whose mix had the delay (VER1 스냅 = MAX + mix). That render
        changes only by the delay: the engine test delay_only_in_mode3 shows the new mix is
        the version-19 MAX mix with its delay return at zero gain, bit for bit. VER7 글라이드
        was rendered without a key, which is the hard tune since version 21 (its keyed
        renders are unchanged: KEYED_RENDERS, engine test api_manual_key_unchanged)."""
        with TemporaryDirectory() as folder:
            hashes = preset_render_hashes(folder, versions=(1, 3, 4, 5, 9))
        # Version 21 adds the 믹스 switch's other side to 그립 (off) and 플로우 (on): new sounds,
        # not in the table (test_mix_switch_takes_grip_glide_stage_and_flow).
        hashes = {key: hashes[key] for key in V19_RENDERS}
        self.assertEqual(hashes, V19_RENDERS | NO_MIX_DELAY_RENDERS)
        self.assertEqual({key for key in hashes if hashes[key] != V19_RENDERS[key]}, set(NO_MIX_DELAY_RENDERS))

    @unittest.skipUnless(sys.platform == "win32", "hashes of the MSVC build")
    def test_chromatic_and_keyed_renders(self):
        """Without a key every preset is the hard chromatic tune (스냅 and 에코 as before);
        with one 자연, 글라이드 and 무대 render exactly as with the version-20 DLL."""
        with TemporaryDirectory() as folder:
            chromatic = preset_render_hashes(folder, versions=(1, 2, 3, 5, 7, 8, 9), keys={})
            keyed = preset_render_hashes(folder, versions=(2, 7, 8),
                                         keys=dict.fromkeys((2, 7, 8), (9, False)))
        before = {k: v for k, v in (V19_RENDERS | NO_MIX_DELAY_RENDERS).items()
                  if k.split()[1] in ("1", "3")}
        expected = before | CHROMATIC_RENDERS  # the 믹스 switch's v21 sides are new: not here
        self.assertEqual({key: chromatic[key] for key in expected}, expected)
        self.assertEqual({key: keyed[key] for key in KEYED_RENDERS}, KEYED_RENDERS)

    def test_no_preset_finds_a_key_in_the_singing(self):
        """A D major line, then a G# sung 35 cents flat: without a beat key every tune preset
        tunes it to G# (the nearest semitone; up to version 20 스냅, 그립, 무대 and 플로우 found
        D major and put it on G) and reports no key. With D major chosen it goes to G."""
        from audio_tower.tune.presets import PRESETS, TUNES
        notes = [62, 64, 66, 67, 69, 71, 73, 74, 71, 69, 66, 62] * 3 + [69, 68, 69]
        phase, samples = 0.0, []
        for index, note in enumerate(notes):
            hz = 440 * 2 ** ((note - 69 - (0.35 if index == len(notes) - 2 else 0)) / 12)
            for _ in range(RATE // 4):
                phase += 2 * math.pi * hz / RATE
                samples.append(int(7000 * sum(math.sin(k * phase) / k for k in range(1, 6)) / 1.6))
        pcm = struct.pack(f"<{len(samples)}h", *samples)
        start = (len(notes) - 2) * (RATE // 4) + RATE // 16

        def passing_note(key, preset):
            tuner = tune.AutoTune(RATE, preset.strength, key, version=preset.engine, live=False)
            self.addCleanup(tuner.close)
            out = struct.unpack(f"<{len(samples)}h", tuner.process(pcm))
            seg = out[start + tuner.latency:start + tuner.latency + RATE // 8]
            crossings = [i + seg[i] / (seg[i] - seg[i + 1]) for i in range(len(seg) - 1)
                         if seg[i] <= 0 < seg[i + 1]]
            return RATE * (len(crossings) - 1) / (crossings[-1] - crossings[0]), \
                tuner._lib.ta_key(tuner._handle)

        for version in TUNES:
            if version == 3:
                continue  # 에코's echo crosses zero between periods; its tuner is HARD already
            with self.subTest(version=version):
                hz, key = passing_note(None, PRESETS[version])
                self.assertAlmostEqual(hz, 415.3, delta=3)  # G#4, not G4 (392)
                self.assertEqual(key, -1)
                hz, key = passing_note((2, False), PRESETS[version])
                self.assertLess(hz, 403)  # nearer G: 자연 and 글라이드 still ease in there
                self.assertEqual(key, 2)

    def test_stage_tunes_hard_with_a_long_tail(self):
        """VER8: a 20-cents-sharp note lands on the note, and the take keeps a reverb tail
        longer than the other mixes' (more than 2 s is allowed)."""
        from audio_tower.tune.presets import PRESETS
        stage = PRESETS[8]
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            source, result = folder / "sharp.wav", folder / "stage.wav"
            total = write_tone(source, 220 * 2 ** (20 / 1200), seconds=1.5, amplitude=12000)
            tune.tune_file(source, result, stage.strength, version=stage.engine, mix=True)
            with wave.open(str(result)) as r:
                n = r.getnframes()
                out = struct.unpack(f"<{n}h", r.readframes(n))
            self.assertGreater(n, total + RATE // 2)
            self.assertLessEqual(n, total + int(render.STAGE_TAIL_MAX_SECONDS * RATE))
            self.assertLessEqual(abs(out[-1]), 1)
            self.assertLess(abs(1200 * math.log2(measure_hz(result) / 220.0)), 5)

    @unittest.skipUnless(sys.platform == "win32", "Windows audio or baseline DLL")
    def test_process_capture_rejects_zero_without_system_fallback(self):
        lib = native._load()
        self.assertFalse(lib.ta_loopback_start_process(0, None, 0))
        self.assertFalse(lib.ta_loopback_running())
        self.assertEqual(tune.AutoTune(RATE, version=tune.VER3).latency, 59)

    @unittest.skipUnless(sys.platform == "win32", "Windows audio or baseline DLL")
    def test_mr_capture_keeps_the_perf_counter_timeline(self):
        """Silence fills the capture while nothing plays (this test plays nothing)."""
        import time

        from audio_tower.platforms.windows.native import LoopbackCapture
        capture = LoopbackCapture()
        before = time.perf_counter()
        capture.start()
        self.assertTrue(capture.alive())
        self.assertAlmostEqual(capture.start_time, before, delta=0.5)
        time.sleep(0.5)
        capture.stop()
        self.assertFalse(capture.alive())
        data = b""
        while chunk := capture.read():
            data += chunk
        frames = len(data) // 4
        self.assertGreater(frames, 0.3 * RATE)
        self.assertLess(frames, 0.7 * RATE)

    def test_tuned_take_is_tune(self):
        with TemporaryDirectory() as temp:
            take = Path(temp) / "take.wav"
            write_tone(take, 226.0)
            tune.apply_to_take(take, tune.ON)
            self.assertEqual(take_processing(take), "tune")
            self.assertEqual((take.parent / ".raw" / "take.json").read_text(encoding="utf-8"), '{"tune": true}')
            self.assertLess(abs(1200 * math.log2(measure_hz(take) / 220.0)), 10)

    def test_ver3_selects_mode3_with_level_then_hint(self):
        from unittest.mock import patch

        lib = native._load()
        calls = []

        def spy(name):
            real = getattr(lib, name)
            return patch.object(lib, name, side_effect=lambda *a: (calls.append((name,) + a[1:]), real(*a))[1])

        with spy("ta_set_engine"), spy("ta_set_level"), spy("ta_set_level_hint"), spy("ta_set_classic"):
            tune.AutoTune(RATE, tune.MAX, version=tune.VER3, live=False, level_hint=-24.0).close()
        # The hint goes last: selecting the engine resets the chain, which clears it.
        self.assertEqual(calls, [("ta_set_engine", 2), ("ta_set_level", 2), ("ta_set_level_hint", -24.0)])

    def test_ver3_take_has_reverb_tail_and_is_mixed(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / "sing.wav"
            total = write_voice(source, seconds=1.0)
            tune.tune_file(source, folder / "on.wav", tune.ON, version=tune.VER3)
            tune.tune_file(source, folder / "max.wav", tune.MAX, version=tune.VER3)
            ceiling = 32768 * 10 ** (-1 / 20)
            for name in ("on.wav", "max.wav"):
                with wave.open(str(folder / name), "rb") as r:
                    n = r.getnframes()
                    out = struct.unpack(f"<{n}h", r.readframes(n))
                with self.subTest(name=name):
                    self.assertGreater(n, total)               # the reverb rings past the take
                    self.assertLessEqual(n, total + int(render.TAIL_MAX_SECONDS * RATE))  # at most 2 s of tail
                    self.assertLessEqual(abs(out[-1]), 1)      # faded to silence, no click
                    self.assertLessEqual(max(map(abs, out)), ceiling)  # limiter: <= -1 dBFS
                    self.assertGreater(max(map(abs, out[total:])), 33)  # a real tail (> -60 dBFS), not padding

    @unittest.skipUnless(sys.platform == "win32", "Windows audio or baseline DLL")
    def test_ver1_and_ver2_unchanged(self):
        """VER1 takes are byte-identical to the version-6 DLL (engine 0 untouched); VER2 still tunes.

        VER2 is no longer compared byte-for-byte: the 2026-11-28 DLL fixed "ignore vibrato"
        flipping notes on wide (+-60c) off-centre vibrato (vocal-tune-engine "fix: VER2
        ignore-vibrato no longer flips on wide off-centre vibrato"), which deliberately
        changes VER2 output. VER2 must still pull a 20c-sharp tone onto A3 and keep a
        +-60c vibrato sung 20c sharp centred on A3 (the version-6 DLL left it ~30c sharp).
        """
        import ctypes
        import shutil
        from unittest.mock import patch

        baseline = Path(__file__).resolve().parents[1] / ".superpowers" / "testdata" / "baseline-v6" / "ta_autotune.dll"
        if not baseline.exists():
            self.skipTest("baseline-v6 DLL not available")
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / "sing.wav"
            write_voice(source, seconds=1.0)
            # A different file name, so Windows loads it instead of reusing the app's DLL.
            copy = folder / "ta_autotune_v6.dll"
            shutil.copyfile(baseline, copy)
            import _ctypes

            old = ctypes.CDLL(str(copy))
            try:
                old.ta_version.restype = ctypes.c_int
                self.assertEqual(old.ta_version(), 6)
                native._bind(old)
                for level in (tune.ON, tune.MAX):  # 1 s: too short for v6 MAX to find a key
                    with self.subTest(version=tune.VER1, level=level):
                        new_out, old_out = folder / "new.wav", folder / "old.wav"
                        tune.tune_file(source, new_out, level, version=tune.VER1)
                        with patch.object(native, "_lib", old):
                            tune.tune_file(source, old_out, level, version=tune.VER1)
                        self.assertEqual(new_out.read_bytes(), old_out.read_bytes())
            finally:
                _ctypes.FreeLibrary(old._handle)  # so the temporary copy can be deleted

            sharp, wide = folder / "sharp.wav", folder / "wide.wav"
            write_tone(sharp, 220 * 2 ** (20 / 1200))
            write_vibrato(wide, 20, 60)
            for level in (tune.ON, tune.MAX):  # with a key: 크로매틱 is the hard tune
                with self.subTest(version=tune.VER2, level=level):
                    out = folder / "v2.wav"
                    tune.tune_file(sharp, out, level, (9, True), version=tune.VER2)
                    self.assertNotEqual(out.read_bytes(), sharp.read_bytes())
                    self.assertLess(abs(1200 * math.log2(measure_hz(out) / 220)), 3)  # on A3, not +20c
                    tune.tune_file(wide, out, level, (9, True), version=tune.VER2)
                    track = cents_track(out)
                    self.assertLess(abs(sum(track) / len(track)), 10)  # vibrato centred on A3

    def test_ver1_take_matches_previous_engine(self):
        from unittest.mock import patch

        with TemporaryDirectory() as temp:
            folder = Path(temp)
            write_tone(folder / "a.wav", 226.0)
            tune.tune_file(folder / "a.wav", folder / "default.wav")
            lib = native._load()
            calls = []
            real = lib.ta_set_engine
            with patch.object(lib, "ta_set_engine", side_effect=lambda *a: (calls.append(a[1]), real(*a))[1]):
                tune.tune_file(folder / "a.wav", folder / "ver1.wav", version=tune.VER1)
            self.assertEqual(calls, [0])  # VER1 selects the original engine
            self.assertEqual((folder / "default.wav").read_bytes(), (folder / "ver1.wav").read_bytes())

    def test_ver3_max_snaps_and_ver2_keeps_vibrato_with_a_key(self):
        """에코 flattens the vibrato; 자연 keeps it with a beat key and flattens it like 에코
        in 크로매틱."""
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / "vib.wav"
            seconds, phase = 3.0, 0.0
            samples = []
            for i in range(int(RATE * seconds)):
                t = i / RATE
                hz = 220 * 2 ** (40 / 1200 * math.sin(2 * math.pi * 5.5 * t))
                phase += 2 * math.pi * hz / RATE
                samples.append(int(6000 * math.sin(phase)))
            with wave.open(str(source), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(struct.pack(f"<{len(samples)}h", *samples))
            tune.tune_file(source, folder / "v3.wav", tune.MAX, version=tune.VER3)
            tune.tune_file(source, folder / "v2.wav", tune.ON, (9, True), version=tune.VER2)
            tune.tune_file(source, folder / "hard.wav", tune.ON, version=tune.VER2)
            self.assertLess(cents_spread(folder / "v3.wav"), 5)
            self.assertGreater(cents_spread(folder / "v2.wav"), 15)
            self.assertLess(cents_spread(folder / "hard.wav"), 5)

    def test_out_of_key_mode_keeps_a_held_note_outside_the_key(self):
        """D#4 sung 20 cents sharp in E minor. Strict: VER1 and VER2 자연 (no Flex) pull it
        towards E, VER3 (Flex) leaves a note that far from the key alone. The new mode tunes it
        onto D#."""
        d_sharp = 440 * 2 ** (-6 / 12)
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            write_tone(folder / "d_sharp.wav", d_sharp * 2 ** (20 / 1200))
            for version in (tune.VER1, tune.VER2, tune.VER3):
                with self.subTest(version=version):
                    tune.tune_file(folder / "d_sharp.wav", folder / "strict.wav", tune.ON, (4, True),
                                   version=version)
                    tune.tune_file(folder / "d_sharp.wav", folder / "loose.wav", tune.ON, (4, True),
                                   version=version, out_of_key=True)
                    strict = 1200 * math.log2(measure_hz(folder / "strict.wav") / d_sharp)
                    loose = 1200 * math.log2(measure_hz(folder / "loose.wav") / d_sharp)
                    if version == tune.VER1:  # its ON level leaves a little of the deviation
                        self.assertAlmostEqual(loose, 0, delta=10)  # on D#
                        self.assertGreater(strict, 80)  # on E
                    elif version == tune.VER2:
                        self.assertAlmostEqual(loose, 0, delta=3)  # on D#
                        self.assertAlmostEqual(strict, 100, delta=3)  # on E
                    else:
                        self.assertAlmostEqual(loose, 0, delta=3)  # on D#
                        self.assertAlmostEqual(strict, 20, delta=3)  # left alone

    def test_mix_adds_the_vocal_chain_to_ver1_and_to_the_dry_voice(self):
        """VER1 + mix and SELF (VER3 at OFF) + mix: aligned, reverb tail kept, sound changed;
        a VER3 take is the same with or without the switch."""
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            frames = write_voice(folder / "voice.wav")
            tune.tune_file(folder / "voice.wav", folder / "v1.wav", tune.ON)
            tune.tune_file(folder / "voice.wav", folder / "v1mix.wav", tune.ON, mix=True)
            tune.tune_file(folder / "voice.wav", folder / "self.wav", tune.OFF, version=tune.VER3,
                           mix=True)
            for name in ("v1mix.wav", "self.wav"):
                with wave.open(str(folder / name), "rb") as r:
                    self.assertGreater(r.getnframes(), frames)  # the reverb rings out
                    self.assertLessEqual(r.getnframes(), frames + int(render.TAIL_MAX_SECONDS * RATE))
            self.assertNotEqual((folder / "v1.wav").read_bytes()[44:44 + frames * 2],
                                (folder / "v1mix.wav").read_bytes()[44:44 + frames * 2])
            tune.tune_file(folder / "voice.wav", folder / "v3.wav", tune.ON, version=tune.VER3)
            tune.tune_file(folder / "voice.wav", folder / "v3mix.wav", tune.ON, version=tune.VER3,
                           mix=True)
            self.assertEqual((folder / "v3.wav").read_bytes(), (folder / "v3mix.wav").read_bytes())
            with self.assertRaises(ValueError):  # nothing to do without tune or mix
                tune.tune_file(folder / "voice.wav", folder / "none.wav", tune.OFF)
            take = folder / "self_take.wav"
            write_voice(take)
            tune.apply_to_take(take, tune.OFF, version=tune.VER3, mix=True)
            self.assertEqual(take_processing(take), "mix")

    def test_take_is_tuned_aligned_and_original_kept(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            take = folder / "2026-11-19" / "take.wav"
            take.parent.mkdir()
            frames = write_tone(take, 226.0)  # +46 cents above A3
            self.assertAlmostEqual(measure_hz(take), 226.0, delta=0.5)
            raw = tune.apply_to_take(take)
            self.assertEqual(raw, take.parent / ".raw" / "take.wav")
            self.assertAlmostEqual(measure_hz(raw), 226.0, delta=0.5)  # original untouched
            tuned = measure_hz(take)
            self.assertLess(abs(1200 * math.log2(tuned / 220.0)), 10, tuned)
            with wave.open(str(take), "rb") as r:
                self.assertEqual(r.getnframes(), frames)  # same length: latency removed
            self.assertEqual(take_processing(take), "tune")
            # MAX on a separate copy also lands exactly on a note.
            maxed = take.parent / "max.wav"
            write_tone(maxed, 226.0)
            tune.apply_to_take(maxed, tune.MAX)
            self.assertLess(abs(1200 * math.log2(measure_hz(maxed) / 220.0)), 10)
            # Beat key A major: C sung 20 cents sharp goes to C# (A minor would keep C).
            keyed = take.parent / "keyed.wav"
            write_tone(keyed, 440 * 2 ** ((60.2 - 69) / 12))
            tune.apply_to_take(keyed, tune.ON, (9, False))
            self.assertLess(abs(1200 * math.log2(measure_hz(keyed) / (440 * 2 ** ((61 - 69) / 12)))), 10)
            self.assertEqual(tune.notes_name(0), "C Major / A Minor")
            self.assertEqual(tune.scale_notes((9, True)), "A B C D E F G (C Major와 같은 음)")
            self.assertEqual(tune.scale_notes((7, False)), "G A B C D E F# (E Minor와 같은 음)")
            self.assertEqual(tune.scale_notes((3, False)).split(" (")[0], "Eb F G Ab Bb C D")
            self.assertEqual(tune.scale_notes((4, True)).split(" (")[0], "E F# G A B C D")
            self.assertEqual(sorted(r.path.name for r in scan_recordings(folder)),
                             ["keyed.wav", "max.wav", "take.wav"])  # .raw originals hidden

    def test_failed_tuning_leaves_the_take_untouched(self):
        with TemporaryDirectory() as temp:
            take = Path(temp) / "stereo.wav"
            with wave.open(str(take), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(bytes(400))
            before = take.read_bytes()
            with self.assertRaises(ValueError):
                tune.apply_to_take(take)
            self.assertEqual(take.read_bytes(), before)
            self.assertFalse((Path(temp) / ".raw").exists())
            self.assertEqual(sorted(p.name for p in Path(temp).iterdir()), ["stereo.wav"])


if __name__ == "__main__":
    unittest.main()
