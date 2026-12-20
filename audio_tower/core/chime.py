"""The 띠링 that says an analysis is done: two soft bell notes a fifth apart, made here so no
sound file ships. play() writes it to one output on its own thread; the caller picks the
device (never a virtual cable) and passes the audio module (sounddevice in the app)."""

from __future__ import annotations

import math
import threading
from array import array

RATE = 48000
# (start s, Hz): 띠 then 링, C6 then G6.
NOTES = ((0.0, 1046.5), (0.12, 1568.0))
# A bell's partials: (ratio to the note, level, decay time constant s). The slightly sharp
# third partial gives the struck-metal colour without a beat.
PARTIALS = ((1.0, 1.0, 0.42), (2.0, 0.22, 0.2), (3.01, 0.06, 0.1))
LENGTH = 1.1  # seconds, the tail faded to silence
PEAK = 0.22  # about -13 dBFS: a notice, never louder than the music


def chime_pcm(rate: int = RATE) -> bytes:
    """The chime as interleaved stereo int16 at rate."""
    count = int(LENGTH * rate)
    mono = [0.0] * count
    attack = 0.004 * rate
    for start, hz in NOTES:
        first = int(start * rate)
        for ratio, level, tau in PARTIALS:
            step = 2 * math.pi * hz * ratio / rate
            fall = math.exp(-1 / (tau * rate))
            gain = level
            for i in range(first, count):
                n = i - first
                ramp = n / attack if n < attack else 1.0
                mono[i] += gain * ramp * math.sin(step * n)
                gain *= fall
    top = max(abs(v) for v in mono) or 1.0
    fade = int(0.05 * rate)
    scale = PEAK * 32767 / top
    samples = array("h")
    for i, v in enumerate(mono):
        if i >= count - fade:
            v *= (count - i) / fade
        value = int(round(v * scale))
        samples.append(value)
        samples.append(value)
    return samples.tobytes()


_PCM: bytes | None = None


def play(audio, device: int, extra_settings=None) -> threading.Thread:
    """Play the chime once on device (an output index of audio) without blocking; errors
    (the device went away) are dropped: the chime is a courtesy, the screen says the rest."""

    def run():
        global _PCM
        try:
            if _PCM is None:
                _PCM = chime_pcm()
            options = {"extra_settings": extra_settings} if extra_settings is not None else {}
            stream = audio.RawOutputStream(device=device, samplerate=RATE, channels=2,
                                           dtype="int16", **options)
            try:
                stream.start()
                stream.write(_PCM)
                stream.stop()
            finally:
                stream.close()
        except Exception:  # noqa: BLE001 - see above
            pass

    thread = threading.Thread(target=run, name="Chime", daemon=True)
    thread.start()
    return thread
