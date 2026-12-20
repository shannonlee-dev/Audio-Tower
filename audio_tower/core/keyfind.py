"""Find the key of music from its 16-bit PCM: a tuning-tolerant chroma (12 pitch classes)
matched against major and minor key profiles. Standard library only (audioop, cmath).

The analyser downmixes to mono, low-passes and decimates to about 12 kHz (audioop, C speed),
then takes 4096-point FFTs (about 0.34 s, half overlapped). Spectral peaks between LOW and
HIGH Hz are placed on a fine pitch-class circle (FINE steps per semitone) with their
interpolated frequency and a decreasing share for their first subharmonics (a harmonic
pitch-class profile), each music frame weighing the same. The tuning of the whole
recording is the circular mean of where the peaks sit between semitones, so a band tuned a
little off A440 still folds onto the right notes. Quiet frames (below GATE_DB) are skipped:
silence and pauses add nothing and do not count as heard music.

The time-averaged chroma is correlated (Pearson) with Temperley's major and minor profiles
rotated to all 12 tonics. A natural minor key and its relative major use the same seven
notes, so the runner-up being the relative key is reported as same notes, not as doubt
about the notes.

How long to listen (Settling): a song's intro or one of its sections can be clearly in a key
the whole song is not (a chorus in the parallel major), so a fixed short listen is often sure
and wrong. The key is followed after every music frame instead, and the answer is settled when
the same notes (the key or its relative) have been clearly best (margin >= SURE) for the last
HOLD_SECONDS of music, after at least LEAST_SECONDS. Unsettled, it listens on up to
MOST_SECONDS and then gives its best answer, not settled. Measured on three real accompaniment
stems from 299 starting points: a fixed 8 s was right 84% of the time with 11 wrong answers
marked sure; this rule was right every time, none of them wrong and sure, stopping after a
median 29 s of music (p90 60 s, the cap the rule was measured with; the cap is now
a whole song, so the owner can wait out a hard one).
"""

from __future__ import annotations

import cmath
import math
import threading
import time
from array import array
from dataclasses import dataclass, replace

from .pcm import audioop

FRAME = 4096
HOP = 2048
LOW, HIGH = 100.0, 5000.0
FINE = 10  # pitch-class steps per semitone on the fine circle
GATE_DB = -48.0  # a frame quieter than this (mono RMS, dBFS) is silence, not music
FLOOR = 0.1  # peaks under 10% (-20 dB) of the frame's strongest are left out
HARMONICS, HARMONIC_DECAY = 4, 0.6
SUBHARMONIC_LOW = 55.0  # Hz: no subharmonic is placed below A1
# How long it listens, in seconds of music (silence does not count); see Settling.
EARLY_SECONDS = 8.0  # the owner may stop it and see the answer from here on
LEAST_SECONDS = 16.0  # never settled before this much
HOLD_SECONDS = 8.0  # the same notes clearly best for this long
MOST_SECONDS = 240.0  # a whole song; then it stops with its best answer, settled or not
EPSILON = 1e-6  # seconds: sums of frame lengths reach a limit a rounding short

# Temperley (2001, Kostka-Payne corpus) key profiles, tonic first.
MAJOR = (5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 4.0)
MINOR = (5.0, 2.0, 3.5, 4.5, 2.0, 4.0, 2.0, 4.5, 3.5, 2.0, 1.5, 4.0)

# The same pitch-class names as the 비트 키 popups (tune.NOTE_NAMES), set with real accidentals.
SHOWN = ("C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B")

# Confidence from the correlation margin over the best key with other notes.
SURE = 0.08
CLOSE = 0.04  # a runner-up this close is worth naming


def key_name(tonic: int, minor: bool) -> str:
    """E♭장조, C단조: the 비트 키 popups' names (korean_keys) with real accidentals."""
    return f"{SHOWN[tonic % 12]}{'단조' if minor else '장조'}"


def relative(tonic: int, minor: bool) -> tuple[int, bool]:
    """The key with the same seven notes: C minor -> (E♭, major), E♭ major -> (C, minor)."""
    return ((tonic + 3) % 12, False) if minor else ((tonic + 9) % 12, True)


def same_notes(key: tuple[int, bool]) -> tuple[int, bool]:
    """One name for a key and its relative (they use the same seven notes)."""
    return min(key, relative(*key))


@dataclass(frozen=True)
class KeyResult:
    tonic: int
    minor: bool
    score: float  # correlation with the key's profile, -1..1
    margin: float  # over the best key that uses other notes
    runner_up: tuple[int, bool]  # the next best key of all 24
    runner_margin: float  # score - runner-up's score
    runner_same_notes: bool  # the runner-up is the relative key: the same notes
    alternative: tuple[int, bool]  # the best key that uses other notes (margin's rival)
    heard: float = 0.0  # seconds of music behind it (Listener's answers)
    settled: bool = False  # the same notes held clearly best long enough (Settling)

    @property
    def key(self) -> tuple[int, bool]:
        return self.tonic, self.minor

    @property
    def name(self) -> str:
        return key_name(self.tonic, self.minor)

    @property
    def relative(self) -> tuple[int, bool]:
        return relative(self.tonic, self.minor)

    @property
    def relative_name(self) -> str:
        return key_name(*self.relative)

    @property
    def sure(self) -> bool:
        """Clearly these notes now: no key with other notes comes close. Not yet an answer to
        trust (an intro can be clearly in another key); settled is that."""
        return self.margin >= SURE

    @property
    def runner_close(self) -> bool:
        return self.runner_margin < CLOSE

    @property
    def runner_name(self) -> str:
        return key_name(*self.runner_up)

    @property
    def alternative_name(self) -> str:
        return key_name(*self.alternative)


def _correlate(chroma, profile) -> list[float]:
    """Pearson correlation of chroma with profile rotated to each tonic."""
    n = 12
    mp = sum(profile) / n
    p = [v - mp for v in profile]
    sp = math.sqrt(sum(v * v for v in p))
    mc = sum(chroma) / n
    c = [v - mc for v in chroma]
    sc = math.sqrt(sum(v * v for v in c))
    if sc <= 1e-12:
        return [0.0] * n
    return [sum(c[(t + i) % n] * p[i] for i in range(n)) / (sc * sp) for t in range(n)]


def estimate(chroma) -> KeyResult | None:
    """The best of the 24 keys for a 12-value chroma (C first), or None without notes."""
    if len(chroma) != 12 or max(chroma, default=0) <= 0 or max(chroma) - min(chroma) <= 1e-12:
        return None
    scores = [(s, t, False) for t, s in enumerate(_correlate(chroma, MAJOR))]
    scores += [(s, t, True) for t, s in enumerate(_correlate(chroma, MINOR))]
    scores.sort(key=lambda item: -item[0])
    best, second = scores[0], scores[1]
    twin = relative(best[1], best[2])
    other = next(s for s in scores[1:] if (s[1], s[2]) != twin)
    return KeyResult(best[1], best[2], best[0], best[0] - other[0], (second[1], second[2]),
                     best[0] - second[0], (second[1], second[2]) == twin, (other[1], other[2]))


_PLANS: dict[int, tuple[list[int], list[list[complex]]]] = {}


def _plan(n: int):
    """The bit-reversed order and each stage's twiddles for an n-point FFT, made once."""
    plan = _PLANS.get(n)
    if plan is None:
        bits = n.bit_length() - 1
        order = [int(f"{i:0{bits}b}"[::-1], 2) for i in range(n)]
        stages = []
        size = 2
        while size <= n:
            stages.append([cmath.exp(-2j * math.pi * k / size) for k in range(size // 2)])
            size <<= 1
        plan = _PLANS[n] = (order, stages)
    return plan


def _fft(values: list[complex]) -> list[complex]:
    """Iterative radix-2 FFT (len a power of two); returns a new list."""
    n = len(values)
    order, stages = _plan(n)
    x = [values[i] for i in order]
    half = 1
    for twiddles in stages:
        size = half * 2
        for start in range(0, n, size):
            for k in range(half):
                a = start + k
                t = x[a + half] * twiddles[k]
                x[a + half] = x[a] - t
                x[a] += t
        half = size
    return x


class _RealFFT:
    """Spectrum magnitudes of a real frame through one complex FFT of half the length."""

    def __init__(self, n: int):
        self.n, self.half = n, n // 2
        self.twiddles = [cmath.exp(-2j * math.pi * k / n) for k in range(n // 2)]

    def magnitudes(self, x: list[float], lo: int, hi: int) -> list[float]:
        """|X[k]| for k in lo..hi-1 (0 < lo, hi <= n/2)."""
        half = self.half
        z = _fft([complex(x[2 * i], x[2 * i + 1]) for i in range(half)])
        tw = self.twiddles
        out = []
        for k in range(lo, hi):
            a = z[k]
            b = z[half - k].conjugate()
            out.append(abs((a + b) + tw[k] * (b - a) * 1j) * 0.5)
        return out


class ChromaAnalyzer:
    """Feed interleaved int16 PCM (push); read the chroma, the music heard and the key.

    Not thread-safe by itself: one thread pushes, and others read only snapshot(), which is
    replaced whole after each frame."""

    def __init__(self, rate: int = 48000, channels: int = 2):
        self.rate, self.channels = rate, channels
        self.factor = max(1, round(rate / 12000))
        self.analysis_rate = rate / self.factor
        self.partial = b""  # the start of a frame the last push ended in
        self.pending = b""  # mono samples not yet filtered and decimated (bytes)
        self.decimated = bytearray()  # analysis-rate mono int16 not yet framed
        self.fine = [0.0] * (12 * FINE)
        self.music_seconds = 0.0
        self.frames = 0
        self.level_db = None  # the last frame's level, music or not
        self.window = [0.5 - 0.5 * math.cos(2 * math.pi * i / FRAME) for i in range(FRAME)]
        self.fft = _RealFFT(FRAME)
        bin_hz = self.analysis_rate / FRAME
        self.lo = max(2, int(LOW / bin_hz))
        self.hi = min(FRAME // 2 - 2, int(math.ceil(HIGH / bin_hz)) + 1)
        self.bin_hz = bin_hz
        # Each bin's weight: flat inside LOW..HIGH, tapering an octave outside it.
        self.weights = [self._band(k * bin_hz) for k in range(self.lo, self.hi)]
        self._snapshot = (0.0, None, (0.0,) * 12)
        self.on_music = None  # called with the analyzer after each frame of music

    @staticmethod
    def _band(hz: float) -> float:
        if hz <= 0:
            return 0.0
        if hz < LOW:
            return max(0.0, 1 - math.log2(LOW / hz))
        if hz > HIGH:
            return max(0.0, 1 - math.log2(hz / HIGH))
        return 1.0

    # --- input ---------------------------------------------------------------------------
    def push(self, data: bytes) -> int:
        """Add PCM; returns how many analysis frames were completed."""
        if not data:
            return 0
        width = 2 * self.channels
        data = self.partial + bytes(data)
        cut = len(data) - len(data) % width
        data, self.partial = data[:cut], data[cut:]  # a frame split across reads waits
        if self.channels == 2:
            data = audioop.tomono(data, 2, 0.5, 0.5)
        elif self.channels > 2:
            raise ValueError("mono or stereo PCM only")
        self._decimate(data)
        done = 0
        size = FRAME * 2
        while len(self.decimated) >= size:
            self._frame(bytes(self.decimated[:size]))
            del self.decimated[: HOP * 2]
            done += 1
        return done

    def _decimate(self, mono: bytes) -> None:
        """Two 4-sample box filters (a triangle low-pass, zero at rate / 4), then every
        factor-th sample. The last 6 samples stay as the next block's history."""
        f = self.factor
        if f == 1:
            self.decimated += mono
            return
        buf = self.pending + mono
        samples = len(buf) // 2
        n = (samples - 6) // f * f
        if n <= 0:
            self.pending = buf
            return
        x = audioop.mul(buf[: (n + 6) * 2], 2, 0.25)
        a = audioop.add(x[2:], x[:-2], 2)  # (s[n] + s[n-1]) / 4
        b = audioop.add(a[4:], a[:-4], 2)  # (s[n] + ... + s[n-3]) / 4: the first box
        c = audioop.add(audioop.mul(b[2:], 2, 0.5), audioop.mul(b[:-2], 2, 0.5), 2)
        d = audioop.add(audioop.mul(c[4:], 2, 0.5), audioop.mul(c[:-4], 2, 0.5), 2)  # second
        # d[i] is the filtered sample at buf position i + 6.
        self.decimated += array("h", d)[::f].tobytes()
        self.pending = buf[n * 2:]

    # --- analysis ------------------------------------------------------------------------
    def _frame(self, frame: bytes) -> None:
        rms = audioop.rms(frame, 2)
        db = 20 * math.log10(max(rms, 1) / 32768)
        self.level_db = db
        music = db >= GATE_DB
        if music:
            self._peaks(array("h", frame))
            self.music_seconds += HOP / self.analysis_rate
        self.frames += 1
        self._snapshot = (self.music_seconds, self.level_db, tuple(self.chroma()))
        if music and self.on_music is not None:
            self.on_music(self)

    def _peaks(self, samples) -> None:
        window = self.window
        x = [s * w for s, w in zip(samples, window, strict=True)]
        lo, hi = self.lo, self.hi
        mags = self.fft.magnitudes(x, lo - 1, hi + 1)  # one bin either side for peaks
        top = max(mags)
        if top <= 0:
            return
        floor = top * FLOOR
        found = []
        weights = self.weights
        for i in range(1, len(mags) - 1):
            m = mags[i]
            if m < floor or m <= mags[i - 1] or m < mags[i + 1]:
                continue
            # Parabolic interpolation on log magnitude: the peak's true bin.
            left, mid, right = (math.log(mags[i - 1] + 1e-9), math.log(m),
                                math.log(mags[i + 1] + 1e-9))
            bend = left - 2 * mid + right
            shift = 0.5 * (left - right) / bend if bend < 0 else 0.0
            hz = (lo - 1 + i + shift) * self.bin_hz
            weight = weights[i - 1] if 0 <= i - 1 < len(weights) else 0.0
            if hz <= 0 or weight <= 0:
                continue
            found.append((hz, m / top * weight))
        total = sum(w for _, w in found)
        if total <= 0:
            return
        fine, steps = self.fine, 12 * FINE
        for hz, w in found:
            # A peak is also a harmonic of lower notes: give its subharmonics a decreasing
            # share (HARMONIC_DECAY per step), so a note's fifth and third overtones lift
            # its own pitch class and not only theirs.
            share = w / total
            for h in range(1, HARMONICS + 1):
                f = hz / h
                if f < SUBHARMONIC_LOW:
                    break
                pitch = 12 * math.log2(f / 440.0) + 9  # semitones above C (A = 9)
                fine[int(round(pitch * FINE)) % steps] += share
                share *= HARMONIC_DECAY

    # --- results -------------------------------------------------------------------------
    def tuning(self) -> float:
        """Where the notes sit between semitones (-0.5..0.5; 0 = A440 tuning)."""
        z = sum(w * cmath.exp(2j * math.pi * (i % FINE) / FINE) for i, w in enumerate(self.fine) if w)
        if abs(z) <= 1e-12:
            return 0.0
        return cmath.phase(z) / (2 * math.pi)

    def chroma(self) -> list[float]:
        """The 12 pitch-class weights (C first), folded at the estimated tuning; sum 1."""
        offset = self.tuning()
        out = [0.0] * 12
        for i, w in enumerate(self.fine):
            if w:
                out[int(math.floor(i / FINE - offset + 0.5)) % 12] += w
        total = sum(out)
        return [v / total for v in out] if total > 0 else out

    def result(self) -> KeyResult | None:
        return estimate(self.chroma())

    def snapshot(self):
        """(music seconds, last level dBFS or None, chroma tuple), safe to read from another
        thread: replaced whole after each frame."""
        return self._snapshot


@dataclass(frozen=True)
class Progress:
    """Where the listening stands, for the page."""

    heard: float = 0.0  # seconds of music
    held: float = 0.0  # seconds of music the present notes have been clearly best
    fraction: float = 0.0  # toward settled, 0..1: the lesser of heard and held of their need
    settled: bool = False
    done: bool = False  # settled, or MOST heard

    @property
    def clear(self) -> bool:
        """Some notes are clearly best now."""
        return self.held > 0


class Settling:
    """Whether the key heard so far has settled. add() after every frame of music with the
    music heard so far and the key from it: the same notes (the key or its relative) clearly
    best (sure) for the last `hold` seconds of music, at least `least` heard, settle it; a key
    with other notes, or none clearly best, starts the hold again. done once settled or `most`
    seconds were heard. Pure: no clock, no thread."""

    def __init__(self, least: float = LEAST_SECONDS, hold: float = HOLD_SECONDS,
                 most: float = MOST_SECONDS):
        self.least, self.hold, self.most = least, hold, most
        self.heard = 0.0
        self.since = 0.0  # music heard when the present notes became clearly best
        self.notes: tuple[int, bool] | None = None  # those notes (same_notes), or None

    def add(self, heard: float, result: KeyResult | None) -> Progress:
        if result is None or not result.sure:
            self.notes, self.since = None, heard
        elif same_notes(result.key) != self.notes:
            self.notes, self.since = same_notes(result.key), self.heard  # this frame counts
        self.heard = heard
        return self.progress()

    @property
    def held(self) -> float:
        return self.heard - self.since if self.notes is not None else 0.0

    @property
    def settled(self) -> bool:
        return self.heard >= self.least - EPSILON and self.held >= self.hold - EPSILON

    @property
    def done(self) -> bool:
        return self.settled or self.heard >= self.most - EPSILON

    def progress(self) -> Progress:
        fraction = min(1.0, self.heard / self.least if self.least > 0 else 1.0,
                       self.held / self.hold if self.hold > 0 else 1.0)
        return Progress(self.heard, self.held, max(0.0, fraction), self.settled, self.done)


class Listener:
    """Analyse PCM from read() on a worker thread until the key settled (Settling), MOST
    seconds of music were heard, or stop(). read() returns interleaved int16 frames not read
    yet (b"" when none came). The UI thread reads snapshot(), progress() and finished; nothing
    it reads is changed in place."""

    IDLE_WAIT = 0.02  # seconds between reads while nothing new came

    def __init__(self, read, rate: int = 48000, channels: int = 2, least: float = LEAST_SECONDS,
                 hold: float = HOLD_SECONDS, most: float = MOST_SECONDS):
        self.analyzer = ChromaAnalyzer(rate, channels)
        self.analyzer.on_music = self._heard
        self.settling = Settling(least, hold, most)
        self._progress = Progress()
        self._answer: tuple[KeyResult | None, list[float]] | None = None  # when it ended itself
        self._read = read
        self._stop = threading.Event()
        self.finished = False  # it settled or heard the most
        self.error: Exception | None = None  # read() failed; the thread ended
        self.thread = threading.Thread(target=self._run, name="Key finder", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                data = self._read()
            except Exception as exc:  # noqa: BLE001 - reported to the UI, which stops the source
                self.error = exc
                return
            if not data:
                time.sleep(self.IDLE_WAIT)
                continue
            self.analyzer.push(data)
            if self._answer is not None:
                self.finished = True
                return

    def _heard(self, analyzer: ChromaAnalyzer) -> None:
        """After each frame of music (on the worker thread): follow the key; once done, keep
        the answer of that very frame (the rest of the read is not part of it)."""
        if self._answer is not None:
            return
        chroma = list(analyzer.snapshot()[2])
        progress = self.settling.add(analyzer.music_seconds, estimate(chroma))
        self._progress = progress
        if progress.done:
            self._answer = (self._result(chroma), chroma)

    @property
    def running(self) -> bool:
        return self.thread.is_alive()

    def snapshot(self):
        return self.analyzer.snapshot()

    def progress(self) -> Progress:
        return self._progress

    def _result(self, chroma) -> KeyResult | None:
        result = estimate(chroma)
        if result is None:
            return None
        return replace(result, heard=self.settling.heard, settled=self.settling.settled)

    def result(self) -> KeyResult | None:
        """The key from what was heard, settled or not; call after the thread ended (stop(),
        finished)."""
        if self._answer is not None:
            return self._answer[0]
        return self._result(self.analyzer.chroma())

    def chroma(self) -> list[float]:
        """The 12 notes behind result()."""
        if self._answer is not None:
            return list(self._answer[1])
        return self.analyzer.chroma()

    def stop(self) -> None:
        self._stop.set()
        if self.thread.is_alive() and self.thread is not threading.current_thread():
            self.thread.join(2)
