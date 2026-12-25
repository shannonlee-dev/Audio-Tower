"""키 찾기: the key module on synthetic accompaniment, the page's states, applying the key."""

import math
import os
import random
import sys
import threading
import time
import unittest
from array import array
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from audio_tower.core import chime, keyfind  # noqa: E402
from audio_tower.core.pcm import audioop  # noqa: E402

try:
    from PySide6.QtWidgets import QApplication
except ImportError:  # pragma: no cover - both venvs have PySide6
    QApplication = None

TABLE = 2048
# A bright, keyboard-like tone: eight harmonics falling as 1/h.
WAVE = array("f", [sum(math.sin(2 * math.pi * h * i / TABLE) / h for h in range(1, 9)) / 2
                   for i in range(TABLE)])
# (root step, minor) per bar.
MAJOR_CADENCE = ((0, False), (7, False), (9, True), (5, False))  # I V vi IV
MINOR_CADENCE = ((0, True), (5, True), (7, False), (0, True))  # i iv V i (harmonic minor)
MINOR_POP = ((0, True), (8, False), (3, False), (10, False))  # i VI III VII: all natural minor


def accompaniment(tonic, minor, seconds=9.0, rate=12000, bars=None, cents=0.0, seed=1,
                  rest=(0.0, 0.0)):
    """Mono int16 PCM: chords and a bass line in a key, a hat on every half second, a band
    tuned `cents` off A440, and an optional silent rest (start, length) in seconds."""
    rnd = random.Random(seed)
    bars = bars or (MINOR_CADENCE if minor else MAJOR_CADENCE)
    out = array("h", bytes(2 * int(seconds * rate)))
    bar = int(2.0 * rate)
    for index, start in enumerate(range(0, len(out), bar)):
        root, chord_minor = bars[index % len(bars)]
        notes = [60 + tonic + root + step for step in (0, 3 if chord_minor else 4, 7)]
        notes.append(36 + (tonic + root) % 12)
        steps = [TABLE * 440 * 2 ** ((n - 69 + cents / 100) / 12) / rate for n in notes]
        levels = (0.18, 0.15, 0.15, 0.3)
        phases = [rnd.random() * TABLE for _ in notes]
        for j in range(start, min(len(out), start + bar)):
            t = j - start
            env = min(1.0, t / 200) * (0.6 + 0.4 * math.exp(-t / rate * 3))
            v = sum(level * WAVE[int((phase + step * t) % TABLE)]
                    for level, step, phase in zip(levels, steps, phases, strict=True)) * env
            if t % (rate // 2) < 300:
                v += 0.15 * (rnd.random() * 2 - 1)
            out[j] = max(-32767, min(32767, int(v * 9000)))
    first, length = (int(x * rate) for x in rest)
    for j in range(first, min(len(out), first + length)):
        out[j] = 0
    return out.tobytes()


def analyse(pcm, rate=12000, channels=1, block=4800):
    analyzer = keyfind.ChromaAnalyzer(rate, channels)
    for i in range(0, len(pcm), block):
        analyzer.push(pcm[i:i + block])
    return analyzer


class KeyModuleTests(unittest.TestCase):
    def assertKey(self, result, tonic, minor):
        self.assertIsNotNone(result)
        self.assertEqual(result.key, (tonic, minor),
                         f"{keyfind.key_name(tonic, minor)} heard as {result.name}")

    def test_major_keys(self):
        for tonic in (0, 3, 6, 9, 11):  # C, E♭, F♯, A, B
            with self.subTest(key=keyfind.key_name(tonic, False)):
                result = analyse(accompaniment(tonic, False, seed=tonic)).result()
                self.assertKey(result, tonic, False)
                self.assertTrue(result.sure)

    def test_minor_keys(self):
        for tonic in (0, 4, 6, 9, 10):  # C, E, F♯, A, B♭ minor with a raised seventh
            with self.subTest(key=keyfind.key_name(tonic, True)):
                result = analyse(accompaniment(tonic, True, seed=tonic)).result()
                self.assertKey(result, tonic, True)
                self.assertTrue(result.sure)

    def test_a_band_tuned_off_a440_still_folds_onto_its_notes(self):
        for cents, tonic, minor in ((35, 2, False), (-40, 7, True), (45, 5, False)):
            with self.subTest(cents=cents):
                analyzer = analyse(accompaniment(tonic, minor, cents=cents, seed=3))
                self.assertAlmostEqual(analyzer.tuning(), cents / 100, delta=0.08)
                self.assertKey(analyzer.result(), tonic, minor)

    def test_relative_minor_and_major_are_reported_as_the_same_notes(self):
        # A natural-minor loop uses exactly the relative major's notes: either answer is the
        # same seven notes, and the result says which key shares them.
        result = analyse(accompaniment(9, True, bars=MINOR_POP)).result()
        self.assertIn(result.key, ((9, True), (0, False)))
        self.assertIn((9, True), (result.key, result.relative))
        self.assertTrue(result.sure, "the notes themselves are clear")
        # The seven notes with both home chords (C-E and A) leaning equally: the relative key
        # is the runner-up, and it is reported as the same notes, not as doubt.
        scale = [1.0 if pc in (0, 2, 4, 5, 7, 9, 11) else 0.0 for pc in range(12)]
        for pc in (0, 4, 9):
            scale[pc] += 1.0
        result = keyfind.estimate(scale)
        self.assertIn(result.key, ((0, False), (9, True)))
        self.assertTrue(result.runner_same_notes)
        self.assertEqual(result.runner_up, result.relative)
        self.assertNotIn(result.alternative, ((0, False), (9, True)))
        self.assertTrue(result.sure)

    def test_names_and_relatives(self):
        self.assertEqual(keyfind.key_name(3, False), "E♭장조")
        self.assertEqual(keyfind.key_name(*keyfind.relative(3, False)), "C단조")
        self.assertEqual(keyfind.key_name(*keyfind.relative(9, True)), "C장조")
        self.assertEqual(keyfind.key_name(6, True), "F♯단조")
        self.assertIsNone(keyfind.estimate([0.0] * 12))
        self.assertIsNone(keyfind.estimate([1.0] * 12))

    def test_silence_and_pauses_do_not_count_as_music(self):
        analyzer = analyse(bytes(2 * 12000 * 4))
        self.assertEqual(analyzer.music_seconds, 0.0)
        self.assertIsNone(analyzer.result())
        self.assertLess(analyzer.level_db, keyfind.GATE_DB)
        # 9 s with a 3 s rest in the middle: about 6 s of music.
        analyzer = analyse(accompaniment(0, False, rest=(3.0, 3.0)))
        self.assertAlmostEqual(analyzer.music_seconds, 6.0, delta=0.7)

    def test_48k_stereo_in_odd_sized_reads(self):
        mono = accompaniment(3, False, seconds=6.0, rate=48000, seed=4)
        stereo = audioop.tostereo(mono, 2, 1, 1)
        analyzer = keyfind.ChromaAnalyzer(48000, 2)
        sizes = [1, 4097, 3, 19200, 7]
        position = index = 0
        while position < len(stereo):  # reads that split frames and samples
            size = sizes[index % len(sizes)]
            analyzer.push(stereo[position:position + size])
            position += size
            index += 1
        self.assertAlmostEqual(analyzer.music_seconds, 5.6, delta=0.6)
        self.assertKey(analyzer.result(), 3, False)
        chroma = analyzer.chroma()
        self.assertAlmostEqual(sum(chroma), 1.0, places=6)
        top = sorted(range(12), key=lambda i: -chroma[i])[:3]
        self.assertTrue(set(top) <= {3, 5, 7, 8, 10, 0, 2})  # E♭ major's notes

    def test_listener_reads_on_its_own_thread_until_the_key_settles(self):
        pcm = accompaniment(4, True, seconds=10.0, seed=5)
        chunks = [pcm[i:i + 2400] for i in range(0, len(pcm), 2400)]
        reads = []

        def read():
            reads.append(threading.current_thread().name)
            return chunks.pop(0) if chunks else b""

        listener = keyfind.Listener(read, rate=12000, channels=1, least=4.0, hold=3.0, most=9.0)
        listener.start()
        listener.thread.join(10)
        self.assertTrue(listener.finished)
        self.assertEqual(set(reads), {"Key finder"})
        result = listener.result()
        self.assertKey(result, 4, True)
        self.assertTrue(result.settled)
        progress = listener.progress()
        self.assertTrue(progress.settled and progress.done)
        self.assertEqual(progress.fraction, 1.0)
        self.assertEqual(result.heard, progress.heard)
        self.assertGreaterEqual(result.heard, 4.0)
        self.assertGreaterEqual(progress.held, 3.0)
        # It ends on the very frame that settled it: the later of the two needs just met.
        self.assertLess(min(progress.heard - 4.0, progress.held - 3.0), 0.2)
        self.assertEqual(len(listener.chroma()), 12)

        broken = keyfind.Listener(Mock(side_effect=OSError("gone")), 12000, 1)
        broken.start()
        broken.thread.join(2)
        self.assertIsInstance(broken.error, OSError)
        quiet = keyfind.Listener(lambda: b"", 12000, 1)
        quiet.start()
        quiet.stop()
        self.assertFalse(quiet.running)
        self.assertFalse(quiet.finished)

    def test_a_key_that_changes_is_heard_out_before_it_settles(self):
        """An intro in C major, then the song in F♯ major (no notes but F and B in common):
        not settled while the intro still leads, settled on F♯ only after it held."""
        pcm = accompaniment(0, False, seconds=6.0, seed=6) + accompaniment(6, False, seconds=26.0,
                                                                            seed=7)
        chunks = [pcm[i:i + 2400] for i in range(0, len(pcm), 2400)]
        listener = keyfind.Listener(lambda: chunks.pop(0) if chunks else b"", rate=12000,
                                    channels=1, least=4.0, hold=4.0, most=40.0)
        listener.start()
        listener.thread.join(30)
        self.assertTrue(listener.finished)
        result = listener.result()
        self.assertKey(result, 6, False)
        self.assertTrue(result.settled)
        self.assertGreater(result.heard, 6.0 + 4.0, "the intro alone never settles it")

    def test_at_the_most_it_ends_with_its_best_answer_unsettled(self):
        # A key that never holds (least above most): it ends at most, the answer not settled.
        pcm = accompaniment(9, False, seconds=8.0, seed=8)
        chunks = [pcm[i:i + 2400] for i in range(0, len(pcm), 2400)]
        listener = keyfind.Listener(lambda: chunks.pop(0) if chunks else b"", rate=12000,
                                    channels=1, least=99.0, hold=1.0, most=6.0)
        listener.start()
        listener.thread.join(10)
        self.assertTrue(listener.finished)
        result = listener.result()
        self.assertKey(result, 9, False)
        self.assertFalse(result.settled)
        self.assertGreaterEqual(result.heard, 6.0)
        self.assertLess(result.heard, 6.3, "it ends at the most")
        self.assertLess(listener.progress().fraction, 1.0)

    def test_stopped_early_the_answer_so_far_is_not_settled(self):
        pcm = accompaniment(2, False, seconds=8.0, seed=9)
        chunks = [pcm[i:i + 2400] for i in range(0, len(pcm), 2400)]
        listener = keyfind.Listener(lambda: chunks.pop(0) if chunks else b"", rate=12000,
                                    channels=1)
        listener.start()
        deadline = time.monotonic() + 10
        while listener.progress().heard < 6.0 and time.monotonic() < deadline:
            time.sleep(0.01)
        listener.stop()
        self.assertFalse(listener.finished)
        result = listener.result()
        self.assertKey(result, 2, False)
        self.assertFalse(result.settled)
        self.assertGreaterEqual(result.heard, 6.0)

    def test_confidence_words(self):
        from audio_tower.qtui.keyfind import confidence

        sure = keyfind.KeyResult(3, False, .8, .2, (8, False), .2, False, (8, False), 20.0, True)
        self.assertEqual(confidence(sure)[:2], ("확실함", None))  # no tag: the ring says it
        twin = keyfind.KeyResult(3, False, .8, .2, (0, True), .01, True, (8, False), 20.0, True)
        # The relative is said once, by 같은 음 under the key: the line names the next key
        # with other notes instead.
        self.assertEqual(confidence(twin)[2], f"다음 후보 {keyfind.key_name(8, False)}보다 뚜렷합니다.")
        self.assertNotIn("C단조", confidence(twin)[2])
        unsure = keyfind.KeyResult(3, False, .6, .02, (10, False), .02, False, (10, False))
        words, kind, line = confidence(unsure)
        self.assertEqual((words, kind), ("애매함", "check"))
        self.assertIn("다음 후보: B♭장조", line)
        # Clear now but stopped before it held: 애매함 too, and it says why.
        early = keyfind.KeyResult(3, False, .8, .2, (8, False), .2, False, (8, False), 9.0, False)
        words, kind, line = confidence(early)
        self.assertEqual((words, kind), ("애매함", "check"))
        self.assertIn("확인을 다 마치지 못했습니다", line)


def key(tonic, minor, margin=0.2):
    """A KeyResult as estimate() would give it, margin over the best key with other notes."""
    return keyfind.KeyResult(tonic, minor, .8, margin, keyfind.relative(tonic, minor), .01, True,
                             ((tonic + 7) % 12, minor))


class SettlingTests(unittest.TestCase):
    """The stop rule alone, one frame of music at a time (0.2 s here)."""

    STEP = 0.2

    def feed(self, rule, keys, start=0.0):
        progress = None
        for i, result in enumerate(keys, 1):
            progress = rule.add(round(start + i * self.STEP, 6), result)
            if progress.done:
                return progress
        return progress

    def test_settles_once_the_same_notes_held_after_the_least(self):
        rule = keyfind.Settling(least=4.0, hold=2.0, most=10.0)
        progress = self.feed(rule, [key(3, False)] * 100)
        self.assertTrue(progress.settled and progress.done)
        self.assertAlmostEqual(progress.heard, 4.0)  # the least, though it held from the start
        self.assertAlmostEqual(progress.held, 4.0)
        self.assertEqual(progress.fraction, 1.0)

    def test_the_hold_needs_its_own_time_after_the_least(self):
        rule = keyfind.Settling(least=4.0, hold=2.0, most=10.0)
        # Unclear for 3.6 s (margin under SURE), then clear: settled 2 s after it cleared.
        keys = [key(3, False, margin=keyfind.SURE / 2)] * 18 + [key(3, False)] * 100
        progress = self.feed(rule, keys)
        self.assertTrue(progress.settled)
        self.assertAlmostEqual(progress.heard, 5.6)
        self.assertAlmostEqual(progress.held, 2.0)

    def test_the_relative_key_is_the_same_notes(self):
        rule = keyfind.Settling(least=2.0, hold=2.0, most=10.0)
        keys = [key(3, False), key(0, True)] * 50  # E♭ major and C minor, frame by frame
        progress = self.feed(rule, keys)
        self.assertTrue(progress.settled)
        self.assertAlmostEqual(progress.heard, 2.0)
        self.assertEqual(keyfind.same_notes((3, False)), keyfind.same_notes((0, True)))
        self.assertNotEqual(keyfind.same_notes((3, False)), keyfind.same_notes((3, True)))

    def test_flipping_keys_never_settle_and_stop_at_the_most(self):
        rule = keyfind.Settling(least=2.0, hold=2.0, most=10.0)
        # E♭ major and its parallel minor (other notes) taking turns every 1.6 s.
        keys = ([key(3, False)] * 8 + [key(3, True)] * 8) * 10
        steps = []
        for i, result in enumerate(keys, 1):
            progress = rule.add(round(i * self.STEP, 6), result)
            steps.append(progress)
            if progress.done:
                break
        self.assertFalse(progress.settled)
        self.assertTrue(progress.done)
        self.assertAlmostEqual(progress.heard, 10.0)
        self.assertLess(max(p.held for p in steps), 2.0)
        self.assertLess(max(p.fraction for p in steps), 1.0)
        # The bar falls back when the notes change.
        self.assertLess(steps[8].fraction, steps[7].fraction)

    def test_unclear_frames_and_no_notes_start_the_hold_again(self):
        rule = keyfind.Settling(least=1.0, hold=2.0, most=10.0)
        progress = self.feed(rule, [key(5, True)] * 9)  # 1.8 s held
        self.assertFalse(progress.settled)
        self.assertTrue(progress.clear)
        progress = rule.add(2.0, None)  # a frame with no notes
        self.assertFalse(progress.clear)
        self.assertEqual(progress.held, 0.0)
        progress = self.feed(rule, [key(5, True)] * 9, start=2.0)
        self.assertFalse(progress.settled)
        progress = rule.add(4.0, key(5, True, margin=0.01))  # the margin falls under SURE
        self.assertEqual(progress.held, 0.0)
        progress = self.feed(rule, [key(5, True)] * 10, start=4.0)
        self.assertTrue(progress.settled)
        self.assertAlmostEqual(progress.heard, 6.0)

    def test_fraction_is_the_lesser_of_heard_and_held(self):
        rule = keyfind.Settling(least=8.0, hold=4.0, most=60.0)
        progress = self.feed(rule, [key(0, False)] * 10)  # 2 s heard, 2 s held
        self.assertAlmostEqual(progress.fraction, 2.0 / 8.0)
        progress = rule.add(2.2, key(7, False))  # other notes: held one frame
        self.assertAlmostEqual(progress.fraction, 0.2 / 4.0)
        self.assertEqual(keyfind.Progress().fraction, 0.0)


class ChimeTests(unittest.TestCase):
    def test_a_short_soft_stereo_chime(self):
        pcm = chime.chime_pcm()
        samples = array("h", pcm)
        self.assertEqual(len(samples), 2 * int(chime.LENGTH * chime.RATE))
        self.assertEqual(samples[0::2], samples[1::2])
        peak = max(abs(v) for v in samples)
        self.assertLessEqual(peak, round(chime.PEAK * 32767) + 1)
        self.assertGreater(peak, 0.8 * chime.PEAK * 32767)
        self.assertLess(max(abs(v) for v in samples[-200:]), 200)  # it fades to silence

    def test_plays_on_the_given_device_only(self):
        audio = Mock()
        chime.play(audio, 7, "wasapi").join(5)
        kwargs = audio.RawOutputStream.call_args.kwargs
        self.assertEqual((kwargs["device"], kwargs["samplerate"], kwargs["channels"]), (7, 48000, 2))
        self.assertEqual(kwargs["extra_settings"], "wasapi")
        audio.RawOutputStream.return_value.write.assert_called_once()
        audio.RawOutputStream.return_value.close.assert_called_once()
        failing = Mock()
        failing.RawOutputStream.side_effect = OSError("unplugged")
        chime.play(failing, 1).join(5)  # dropped quietly


class FakeCapture:
    """ChromeCapture's surface: start (OSError without Chrome), read, alive, stop. It hands
    out the PCM in 0.1 s blocks, one every PACE seconds (ten times real time), from the top
    again at the end when it loops (the owner playing the MR again)."""

    PACE = 0.01

    def __init__(self, pcm=b"", missing=False, loop=False):
        self.pcm, self.missing = pcm, missing
        self.loop, self.whole = loop, pcm
        self.started = self.stopped = False
        self.closed_window = False
        self.last = 0.0

    def start(self):
        if self.missing:
            raise OSError("Chrome 창을 먼저 열고 다시 켜세요.")
        self.started = True

    def read(self, max_frames=9600):
        now = time.monotonic()
        if now - self.last < self.PACE:
            return b""
        self.last = now
        block, self.pcm = self.pcm[:19200], self.pcm[19200:]
        if self.loop and not self.pcm:
            self.pcm = self.whole
        return block

    def alive(self):
        return self.started and not self.stopped and not self.closed_window

    def stop(self):
        self.stopped = True


@unittest.skipIf(QApplication is None, "PySide6 required")
class KeyFinderPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from audio_tower.qtui import theme

        cls.qt = QApplication.instance() or QApplication([])
        theme.apply(cls.qt)
        mono = accompaniment(3, False, seconds=10.0, rate=48000, seed=2)
        cls.music = audioop.tostereo(mono, 2, 1, 1)

    def make(self, capture=None, state="idle", engine=True):
        from audio_tower.qtui.keyfind import KeyFinder

        self.chimes = []
        studio = []
        app = SimpleNamespace(state=state, autotune_ready=True, autotune_key=None)
        self.desk = SimpleNamespace(
            app=app, stereo=SimpleNamespace(active=False, tap=None),
            chrome_capture=(lambda: capture) if engine else None,
            chime=lambda: self.chimes.append(True), show_studio=lambda: studio.append(True))
        self.studio = studio
        page = KeyFinder(self.desk)
        self.addCleanup(self.dispose, page)
        page.frame.resize(1100, 700)
        page.frame.show()
        self.pump()
        return page

    def dispose(self, page):
        # A top-level page left alive past QApplication crashes the interpreter's exit.
        page.close()
        page.frame.hide()
        page.frame.deleteLater()
        self.pump()

    def pump(self, seconds=0.05):
        end = time.monotonic() + seconds
        while True:
            self.qt.processEvents()
            if time.monotonic() >= end:
                return
            time.sleep(0.005)

    def finish(self, page):
        deadline = time.monotonic() + 40
        while page.state == "listening" and time.monotonic() < deadline:
            self.pump(0.05)

    def boxes(self, page):
        """Where the fixed parts sit: nothing moves between states."""
        return [w.geometry() for w in (page.ring, page.caption, page.pages, page.title, page.body,
                                       page.progress, page.readout, page.start_button,
                                       page.now_button)]

    def test_idle(self):
        from audio_tower.qtui.keyfind import IDLE_TITLE, START

        page = self.make(FakeCapture(self.music))
        self.assertEqual(page.state, "idle")
        self.assertEqual(page.pages.currentIndex(), 0)
        self.assertEqual(page.title.full(), IDLE_TITLE)
        self.assertEqual(page.start_button.text(), START)
        self.assertTrue(page.start_button.isEnabled())
        self.assertIsNone(page.ring.role)
        self.assertEqual(page.readout.text(), "0.0초 들음")
        # Before any run there is no track and no 0.0초 to read; their row keeps its room.
        self.assertTrue(page.progress.isHidden())
        self.assertTrue(page.readout.isHidden())
        self.assertTrue(page.now_button.isHidden())
        self.assertFalse(page.timer.isActive())

    def test_the_answer_ring_fills_by_how_settled_the_key_is(self):
        """Show before tell: a sure key closes the ring, an unsure one leaves it open where
        the key got to; a level no longer moves it, and the next run reads levels again."""
        from audio_tower.qtui.keyfind import KeyRing

        ring = KeyRing()
        self.addCleanup(ring.deleteLater)
        ring.set_role("chrome")
        ring.set_db(-12.0)
        level = ring.target
        self.assertGreater(level, 0)
        ring.set_answer("E♭장조", 0.4, False)
        self.assertEqual((ring.role, ring.settled, ring.target), ("chrome", 0.4, 0.4))
        self.assertEqual(ring.accessibleName(), "찾은 키")
        self.assertEqual(ring.accessibleDescription(), "E♭장조, 애매함")
        ring.set_db(-3.0)  # a stray level while the answer shows changes nothing
        self.assertEqual(ring.target, 0.4)
        ring.set_answer("E♭장조", 1.0, True)
        self.assertEqual(ring.target, 1.0)
        self.assertEqual(ring.accessibleDescription(), "E♭장조, 확실함")
        ring.set_text("")  # listening again: a level ring with no reading yet
        self.assertIsNone(ring.settled)
        self.assertEqual(ring.target, 0.0)
        ring.set_db(-12.0)
        self.assertEqual(ring.target, level)
        self.assertEqual(ring.accessibleName(), "Chrome 레벨")

    def test_the_music_heard_reads_in_minutes_past_a_minute_and_keeps_its_slot(self):
        from PySide6.QtGui import QFontMetrics

        from audio_tower.qtui.keyfind import MOST, seconds_text

        self.assertEqual(seconds_text(0), "0.0초 들음")
        self.assertEqual(seconds_text(2.3), "2.3초 들음")
        self.assertEqual(seconds_text(59.97), "59.9초 들음")  # never 60.0초
        self.assertEqual(seconds_text(60), "1분 00초 들음")
        self.assertEqual(seconds_text(161.4), "2분 41초 들음")
        self.assertEqual(seconds_text(MOST), "4분 00초 들음")
        self.assertEqual(seconds_text(MOST + 30), "4분 00초 들음")
        page = self.make(FakeCapture(self.music))
        metrics = QFontMetrics(page.readout.font())
        for heard in (88.8, 161.4, MOST):
            self.assertLessEqual(metrics.horizontalAdvance(seconds_text(heard)), page.readout.width())
        self.assertEqual(page.basis_readout.width(), page.readout.width())

    def test_a_screen_reader_hears_the_title_and_the_answer_once_they_hold(self):
        from audio_tower.qtui import kit
        from audio_tower.qtui.keyfind import WAIT_TITLE

        page = self.make(FakeCapture(self.music))
        said = []
        self.addCleanup(setattr, page, "listener", None)
        self.addCleanup(setattr, page, "feed", None)
        with patch.object(kit, "_send", side_effect=lambda widget, text: said.append(text)):
            page.state, page.heard, page.heard_at = "listening", 0.0, time.monotonic()
            page.listener = SimpleNamespace(snapshot=lambda: (0.0, None, (0.0,) * 12))
            page.feed = SimpleNamespace(via_share=False)
            page.update()
            self.assertEqual(said, [])  # not yet: it has to hold
            page.reader.timer.timeout.emit()
            self.assertEqual(said, [WAIT_TITLE])
            page.update()
            self.assertFalse(page.reader.timer.isActive())  # the same words: said once
            self.assertEqual(said, [WAIT_TITLE])
            page.listener = page.feed = None
            page.state = "idle"
            page.leave()
            page.update()
            self.assertFalse(page.reader.timer.isActive())  # away: nothing is read out

    def test_listening_until_the_key_settles_then_done_with_a_chime(self):
        from audio_tower.qtui.keyfind import CANCEL, CHECK_TITLE, seconds_text

        capture = FakeCapture(self.music, loop=True)
        page = self.make(capture)
        before = self.boxes(page)
        page.start()
        self.assertEqual(page.state, "listening")
        self.assertTrue(capture.started)
        self.assertTrue(page.timer.isActive())
        self.assertEqual(page.start_button.text(), CANCEL)
        self.assertFalse(page.now_button.isHidden())
        deadline = time.monotonic() + 10
        while page.heard < 2 and time.monotonic() < deadline:
            self.pump(0.05)
        self.assertEqual(page.title.full(), CHECK_TITLE)  # the key is clear: it checks it holds
        self.assertEqual(page.ring.role, "chrome")
        self.assertGreater(page.progress.fraction, 0)
        self.assertTrue(page.readout.text().endswith("초 들음"))
        self.assertEqual(self.boxes(page), before)
        self.finish(page)
        self.assertEqual(page.state, "done")
        self.assertTrue(capture.stopped, "the capture ends with the listening")
        self.assertEqual(page.result.key, (3, False))
        self.assertTrue(page.result.settled)
        self.assertGreaterEqual(page.result.heard, keyfind.LEAST_SECONDS)
        self.assertEqual(self.chimes, [True])
        self.assertEqual(page.pages.currentIndex(), 1)
        self.assertEqual(page.ring.text, "E♭장조")  # the key is the ring's figure
        self.assertEqual(page.same_label.text, "C단조와 같은 음")
        self.assertTrue(page.tag.isHidden(), "a sure key shows no tag")
        self.assertEqual(page.sure_line.accessibleName(), "확실함")
        self.assertIn("보다 뚜렷합니다", page.sure_line.full())
        self.assertEqual(page.bars.tonic, 3)
        self.assertFalse(page.timer.isActive())
        # The ring holds how settled the key is: a key that held to the end closes it.
        from audio_tower.qtui.keyfind import RING_SETTLED
        self.assertEqual(page.ring.role, "chrome")
        self.assertEqual((page.ring.settled, page.ring.target), (1.0, 1.0))
        self.assertEqual(page.ring.accessibleDescription(), "E♭장조, 확실함")
        self.assertEqual(page.caption.full(), RING_SETTLED)
        self.assertEqual(page.done_label.geometry(), page.title.geometry())  # the title's slot
        from audio_tower.qtui.keyfind import DONE_SURE
        self.assertEqual(page.done_label.full(), DONE_SURE)  # titled by how sure it is
        # What it rests on: the bar it filled, full, where it stood while listening, and the
        # music heard beside it.
        self.assertEqual(page.basis.fraction, 1.0)
        self.assertEqual(page.basis.geometry(), page.progress.geometry())
        self.assertEqual(page.basis_readout.geometry(), page.readout.geometry())
        self.assertEqual(page.basis_readout.text(), seconds_text(page.result.heard))

    def test_waiting_for_chrome_to_play(self):
        from audio_tower.qtui.keyfind import CHART_EMPTY, CHART_WAIT, WAIT_TITLE

        page = self.make(FakeCapture(bytes(48000 * 4 * 2)))  # Chrome open, playing nothing
        page.start()
        self.pump(0.4)
        self.assertEqual(page.state, "listening")
        self.assertEqual(page.title.full(), WAIT_TITLE)
        self.assertEqual(page.title.property("tone"), "amber")
        self.assertEqual(page.readout.text(), "0.0초 들음")
        self.assertFalse(page.now_button.isEnabled(), "nothing heard yet")
        self.assertEqual(page.bars.caption, CHART_WAIT)  # not "press start" while listening
        page.toggle()  # 취소
        self.assertEqual(page.state, "idle")
        self.assertEqual(page.bars.caption, CHART_EMPTY)

    def test_show_now_after_the_early_seconds_marks_the_real_certainty(self):
        from audio_tower.qtui.keyfind import EARLY, NOW_WHY

        capture = FakeCapture(self.music, loop=True)
        page = self.make(capture)
        before = self.boxes(page)
        page.start()
        self.pump(0.1)
        self.assertFalse(page.now_button.isEnabled())
        self.assertEqual(page.now_button.toolTip(), NOW_WHY)
        self.assertFalse(page.show_now(), "not before EARLY seconds of music")
        deadline = time.monotonic() + 20
        while page.heard < EARLY and time.monotonic() < deadline:
            self.pump(0.05)
        self.assertEqual(page.state, "listening")
        self.assertTrue(page.now_button.isEnabled())
        self.assertEqual(self.boxes(page), before)
        page.now_button.click()
        self.assertEqual(page.state, "done")
        self.assertTrue(capture.stopped)
        self.assertEqual(page.result.key, (3, False))
        self.assertFalse(page.result.settled, "stopped before it settled")
        self.assertEqual(page.tag.text(), "애매함")
        self.assertFalse(page.tag.isHidden())
        self.assertEqual(page.tag.kind, "check")
        from audio_tower.qtui.keyfind import DONE_UNSURE
        self.assertEqual(page.done_label.full(), DONE_UNSURE)  # never 찾았습니다 for 애매함
        self.assertEqual(page.done_label.geometry(), page.title.geometry())  # the same slot
        self.assertEqual(page.done_label.text(), DONE_UNSURE)  # whole in it
        self.assertIn("확인을 다 마치지 못했습니다", page.sure_line.full())
        self.assertLess(page.basis.fraction, 1.0, "the bar shows how short of sure it fell")
        # The ring stays open where the key got to: the same fraction as the bar.
        self.assertEqual(page.ring.target, page.basis.fraction)
        self.assertLess(page.ring.target, 1.0)
        self.assertEqual(page.ring.role, "chrome")
        self.assertEqual(page.ring.accessibleDescription(), "E♭장조, 애매함")
        self.assertGreaterEqual(page.result.heard, EARLY)
        self.assertEqual(self.chimes, [], "no 띠링: the owner asked for it")
        self.assertEqual(page.again_button.property("on"), "true")
        self.assertTrue(page.now_button.isHidden() or page.pages.currentIndex() == 1)

    def test_what_the_listening_says(self):
        """Finding a key, checking that it holds, listening on while unsure: the same boxes."""
        from audio_tower.qtui.keyfind import (
            CHECK_TITLE,
            FIND_TITLE,
            MORE_BODY,
            MORE_TITLE,
            WAIT_TITLE,
        )

        page = self.make(FakeCapture(self.music))
        before = self.boxes(page)
        page.state = "listening"
        page.listener = SimpleNamespace(snapshot=lambda: (page.heard, -18.0, (0.0,) * 12))
        page.feed = SimpleNamespace(via_share=False)
        cases = [(3.0, keyfind.Progress(3.0, 0.0, 0.0), FIND_TITLE, False),
                 (6.0, keyfind.Progress(6.0, 4.0, 0.375), CHECK_TITLE, False),
                 (12.0, keyfind.Progress(12.0, 0.0, 0.0), MORE_TITLE, True),
                 (30.0, keyfind.Progress(30.0, 3.0, 0.375), CHECK_TITLE, True)]
        for heard, progress, title, early in cases:
            with self.subTest(heard=heard):
                page.heard, page.heard_at, page.progress_now = heard, time.monotonic(), progress
                page.update()
                self.assertEqual(page.title.full(), title)
                self.assertEqual(page.progress.fraction, progress.fraction)
                self.assertEqual(page.readout.text(), f"{heard:.1f}초 들음")
                self.assertEqual(page.now_button.isEnabled(), early)
                self.assertEqual(self.boxes(page), before)
        self.assertEqual(MORE_BODY.count("4분"), 1)
        page.heard_at = 0.0  # nothing heard for a while: asks for the music again
        page.update()
        self.assertEqual(page.title.full(), WAIT_TITLE)
        page.state, page.listener, page.feed = "idle", None, None
        page.update()

    def test_no_chrome_is_a_state_not_an_error(self):
        from audio_tower.qtui.keyfind import MISSING_TITLE, START

        page = self.make(FakeCapture(missing=True))
        before = self.boxes(page)
        page.start()
        self.assertEqual(page.state, "missing")
        self.assertEqual(page.title.full(), MISSING_TITLE)
        self.assertNotEqual(page.title.property("tone"), "red")
        self.assertEqual(page.start_button.text(), START)
        self.assertTrue(page.start_button.isEnabled())
        self.assertIsNone(page.listener)
        self.assertEqual(self.boxes(page), before)

    def test_chrome_closing_mid_way(self):
        from audio_tower.qtui.keyfind import CLOSED_TITLE

        capture = FakeCapture(self.music)
        page = self.make(capture)
        page.start()
        capture.closed_window = True
        self.pump(0.3)
        self.assertEqual(page.state, "missing")
        self.assertEqual(page.title.full(), CLOSED_TITLE)
        self.assertTrue(capture.stopped)

    def test_cancel_stops_the_capture_and_leaving_does_not(self):
        from audio_tower.qtui.keyfind import CANCELLED

        capture = FakeCapture(self.music)
        page = self.make(capture)
        page.start()
        page.toggle()
        self.assertEqual((page.state, page.note), ("idle", CANCELLED))
        self.assertTrue(capture.stopped)
        self.assertEqual(page.body.text(), CANCELLED)
        self.assertFalse(page.listener)
        second = FakeCapture(self.music)
        self.desk.chrome_capture = lambda: second
        page.start()
        page.leave()  # another page: it listens on, and the answer waits here
        self.assertEqual(page.state, "listening")
        self.assertFalse(second.stopped)
        self.assertTrue(page.timer.isActive())
        page.toggle()
        self.assertTrue(second.stopped)

    def test_an_answer_found_while_away_waits_without_a_chime(self):
        capture = FakeCapture(self.music, loop=True)
        page = self.make(capture)
        page.start()
        self.assertEqual(page.mark(), (None, 0.0))  # on its page: nothing for the sidebar
        page.leave()
        self.pump(0.3)
        kind, fraction = page.mark()  # away: the sidebar row shows it listening
        self.assertEqual(kind, "listening")
        self.assertEqual(fraction, page.progress_now.fraction)
        self.finish(page)
        self.assertEqual(page.state, "done")
        self.assertEqual(self.chimes, [], "no 띠링 on another page")
        self.assertEqual(page.mark(), ("answer", 1.0))  # an answer not seen yet
        page.arrive()
        page.update()
        self.assertEqual(page.mark(), (None, 0.0))  # seen
        page.leave()
        self.assertEqual(page.mark(), (None, 0.0))  # and stays seen
        page.arrive()
        self.assertEqual(page.pages.currentIndex(), 1)  # the answer, waiting
        self.assertFalse(page.away)

    def test_recording_and_a_missing_engine_block_the_start(self):
        from audio_tower.qtui.keyfind import ENGINE_TITLE, RECORDING_TITLE, RECORDING_WHY

        capture = FakeCapture(self.music)
        page = self.make(capture, state="recording")
        self.assertEqual(page.title.full(), RECORDING_TITLE)
        self.assertFalse(page.start_button.isEnabled())
        self.assertEqual(page.start_button.toolTip(), RECORDING_WHY)
        page.start()
        self.assertEqual(page.state, "idle")
        self.assertFalse(capture.started)
        self.desk.app.state = "idle"
        page.update()
        self.assertTrue(page.start_button.isEnabled())
        page = self.make(capture, engine=False)
        self.assertEqual(page.title.full(), ENGINE_TITLE)
        # The cause is the app's own engine, so nothing on the page blames Chrome.
        self.assertNotIn("Chrome", ENGINE_TITLE)
        self.assertNotIn("Chrome", page.start_button.toolTip())
        self.assertIn("튠 엔진", page.start_button.toolTip())
        self.assertFalse(page.start_button.isEnabled())
        # The body names the cause once; no progress row for a run that cannot start.
        self.assertNotIn("Chrome", page.body.text())
        self.assertTrue(page.progress.isHidden())
        self.assertTrue(page.readout.isHidden())

    def test_through_the_chrome_share_then_on_its_own(self):
        own = FakeCapture(b"")
        page = self.make(own)
        self.desk.stereo.active = True
        page.start()
        self.assertTrue(page.feed.via_share)
        self.assertFalse(own.started, "the share already holds the one loopback")
        self.assertIsNotNone(self.desk.stereo.tap)
        self.desk.stereo.tap(b"\x01\x00\x02\x00")
        self.desk.stereo.tap(b"\x03\x00\x04\x00")
        self.assertEqual(page.feed.read(), b"\x01\x00\x02\x00\x03\x00\x04\x00")
        # 모두 중지 turns the share off: the page carries on with its own capture.
        self.desk.stereo.active = False
        self.pump(0.3)
        self.assertEqual(page.state, "listening")
        self.assertFalse(page.feed.via_share)
        self.assertTrue(own.started)
        self.assertIsNone(self.desk.stereo.tap)
        page.toggle()
        self.assertTrue(own.stopped)

    def studio_keys(self, key=None):
        """녹음실's 비트 키 popups on the desk, showing key; returns them and every key chosen
        through them (SongView's handler and controller.key_changed, in short)."""
        from audio_tower.qtui.kit import Combo

        app = self.desk.app
        key_box, scale_box = Combo(), Combo()
        key_box.set_values(["크로매틱", "C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"])
        scale_box.set_values(["단조", "장조"])
        key_box.current(0 if key is None else key[0] + 1)
        scale_box.current(0 if key is None or key[1] else 1)
        app.autotune_key = key
        chosen = []

        def key_changed(_event):
            index = key_box.current()
            picked = None if index <= 0 else (index - 1, scale_box.current() == 0)
            chosen.append(picked)
            app.autotune_key = picked

        key_box.bind("<<ComboboxSelected>>", key_changed)
        app.view = SimpleNamespace(key_box=key_box, scale_box=scale_box)
        return key_box, scale_box, chosen

    def test_start_turns_the_studio_chromatic_and_the_answer_goes_in_by_itself(self):
        from audio_tower.qtui.keyfind import APPLY, OPEN_STUDIO

        page = self.make(FakeCapture(self.music, loop=True))
        key_box, scale_box, chosen = self.studio_keys((4, True))  # the last song's key
        page.start()
        self.assertEqual(chosen, [None], "크로매틱 the moment it starts")
        self.assertEqual(key_box.get(), "크로매틱")
        self.finish(page)
        self.assertEqual(page.state, "applied")
        self.assertEqual(chosen, [None, (3, False)])
        self.assertEqual((key_box.get(), scale_box.get()), ("Eb", "장조"))
        self.assertEqual(self.chimes, [True])
        self.assertEqual(page.applied_line.full(), "녹음실 비트 키를 E♭장조로 바꿨습니다.")
        self.assertEqual(page.apply_button.text(), OPEN_STUDIO)
        before = self.boxes(page)[:3] + [page.apply_button.geometry(), page.again_button.geometry()]
        # 되돌리기: the key from before 분석 시작, not the 크로매틱 in between.
        page.undo_button.click()
        self.assertEqual(self.desk.app.autotune_key, (4, True))
        self.assertEqual((key_box.get(), scale_box.get()), ("E", "단조"))
        self.assertEqual(page.state, "done")
        self.assertEqual(page.apply_button.text(), APPLY)
        page.apply_button.click()  # and in again by hand
        self.assertEqual(self.desk.app.autotune_key, (3, False))
        after = self.boxes(page)[:3] + [page.apply_button.geometry(), page.again_button.geometry()]
        self.assertEqual(after, before)
        page.apply_button.click()
        self.assertEqual(self.studio, [True])
        page.again_button.click()  # 다시 분석: 크로매틱 again
        self.assertEqual(page.state, "listening")
        self.assertIsNone(self.desk.app.autotune_key)
        page.toggle()

    def test_an_answer_found_on_another_page_goes_in_and_waits_to_be_seen(self):
        page = self.make(FakeCapture(self.music, loop=True))
        self.studio_keys()
        page.start()
        page.leave()
        self.finish(page)
        self.assertEqual(page.state, "applied")
        self.assertEqual(self.desk.app.autotune_key, (3, False))
        self.assertEqual(self.chimes, [])
        self.assertEqual(page.mark(), ("answer", 1.0))
        page.arrive()
        self.assertEqual(page.mark(), (None, 0.0))

    def test_a_doubtful_answer_stays_out_until_the_owner_puts_it_in(self):
        page = self.make(FakeCapture(self.music, loop=True))
        _key_box, _scale_box, chosen = self.studio_keys((4, True))
        page.start()
        deadline = time.monotonic() + 20
        while page.heard < keyfind.EARLY_SECONDS and time.monotonic() < deadline:
            self.pump(0.05)
        page.now_button.click()  # 지금 결과 보기, before it settled
        self.assertFalse(page.result.settled)
        self.assertEqual(page.state, "done")
        self.assertEqual(chosen, [None], "still 크로매틱")
        page.apply_button.click()
        self.assertEqual(chosen, [None, (3, False)])
        self.assertEqual(page.state, "applied")

    def test_cancel_puts_the_studio_key_back_and_other_stops_leave_it_chromatic(self):
        from audio_tower.qtui.keyfind import CANCELLED, CANCELLED_BACK

        page = self.make(FakeCapture(self.music))
        key_box, scale_box, _chosen = self.studio_keys((4, False))
        page.start()
        page.toggle()  # 취소
        self.assertEqual(self.desk.app.autotune_key, (4, False))
        self.assertEqual((key_box.get(), scale_box.get()), ("E", "장조"))
        self.assertEqual(page.body.text(), CANCELLED_BACK)
        # A take or the share stopping it: that key was for another song.
        self.desk.chrome_capture = lambda: FakeCapture(self.music)
        page.start()
        page.cancel("녹음이 시작돼 멈췄습니다.")
        self.assertIsNone(self.desk.app.autotune_key)
        # 크로매틱 already: nothing to put back, and nothing said about it.
        page.start()
        page.toggle()
        self.assertIsNone(self.desk.app.autotune_key)
        self.assertEqual(page.body.text(), CANCELLED)

    def test_no_chrome_leaves_the_studio_key_alone(self):
        page = self.make(FakeCapture(missing=True))
        _key_box, _scale_box, chosen = self.studio_keys((4, True))
        page.start()
        self.assertEqual(page.state, "missing")
        self.assertEqual(chosen, [])

    def test_a_key_the_owner_picks_while_it_listens_is_kept(self):
        page = self.make(FakeCapture(self.music, loop=True))
        key_box, _scale_box, _chosen = self.studio_keys((4, True))
        page.start()
        key_box.current(10)  # A, by hand, in 녹음실
        key_box.event_generate("<<ComboboxSelected>>")
        mine = self.desk.app.autotune_key
        self.finish(page)
        self.assertEqual(page.state, "done")
        self.assertEqual(self.desk.app.autotune_key, mine)
        page.start()
        key_box.current(10)
        key_box.event_generate("<<ComboboxSelected>>")
        mine = self.desk.app.autotune_key
        page.toggle()  # 취소 keeps it too
        self.assertEqual(self.desk.app.autotune_key, mine)

    def test_a_take_being_tuned_holds_the_key_until_it_ends(self):
        page = self.make(FakeCapture(self.music, loop=True), state="tuning")
        _key_box, _scale_box, chosen = self.studio_keys((4, True))
        page.start()
        self.assertEqual(chosen, [], "the studio's popups are locked meanwhile")
        self.desk.app.state = "idle"
        self.pump(0.3)
        self.assertEqual(chosen, [None])
        page.toggle()
        self.assertEqual(self.desk.app.autotune_key, (4, True))

    def test_apply_waits_for_the_studio(self):
        from audio_tower.qtui.keyfind import APPLY_WHY_ENGINE, APPLY_WHY_TUNING

        page = self.make(FakeCapture(self.music))
        page.result = keyfind.KeyResult(9, True, .8, .2, (0, False), .1, True, (4, True))
        page.state = "done"
        self.desk.app.state = "tuning"
        page.update()
        self.assertFalse(page.apply_button.isEnabled())
        self.assertEqual(page.apply_button.toolTip(), APPLY_WHY_TUNING)
        self.assertFalse(page.apply())
        self.desk.app.state, self.desk.app.autotune_ready = "idle", False
        page.update()
        self.assertEqual(page.apply_button.toolTip(), APPLY_WHY_ENGINE)

    def test_a_doubtful_key_is_not_the_default(self):
        """Not sure, 다시 분석 is the lit button and 넣기 a plain one; sure, the other way round.
        The lit one is always in the last (rightmost) slot: the two actions trade slots, and
        the slots move and resize nothing."""
        page = self.make(FakeCapture(self.music))
        sure = keyfind.KeyResult(3, False, .8, .2, (8, False), .2, False, (8, False), 20.0, True)
        unsure = keyfind.KeyResult(3, False, .6, .02, (10, False), .02, False, (10, False))
        self.assertTrue(sure.sure)
        self.assertFalse(unsure.sure)
        page.state = "done"
        page.result = sure
        page.update()
        self.pump()
        from audio_tower.qtui.keyfind import AGAIN, APPLY

        slots = [page.undo_button, page.second_button, page.last_button]
        self.assertEqual(page.apply_button.property("on"), "true")
        self.assertEqual(page.again_button.property("on"), "false")
        self.assertIs(page.apply_button, page.last_button)
        self.assertEqual([b.text() for b in slots[1:]], [AGAIN, APPLY])
        before = [b.geometry() for b in slots]
        self.assertLess(before[0].right(), before[1].left())  # 되돌리기's room, then the two
        self.assertEqual({b.width() for b in slots}, {before[1].width()})  # one slot width
        self.assertLess(before[1].right(), before[2].left())
        page.result = unsure
        page.update()
        self.pump()
        self.assertEqual(page.again_button.property("on"), "true")
        self.assertEqual(page.again_button.property("role"), "paper")
        self.assertEqual(page.apply_button.property("on"), "false")
        self.assertIs(page.again_button, page.last_button, "the default is rightmost")
        self.assertEqual([b.text() for b in slots[1:]], [APPLY, AGAIN])
        self.assertTrue(page.apply_button.isEnabled(), "a doubtful key can still be put in")
        self.assertEqual([b.geometry() for b in slots], before)
        pressed = []
        with patch.object(page, "apply_or_open", lambda: pressed.append("넣기")), \
                patch.object(page, "start", lambda: pressed.append("다시 분석")):
            page.second_button.click()
            page.last_button.click()
        self.assertEqual(pressed, ["넣기", "다시 분석"], "each slot runs the words it shows")
        page.result = sure
        page.update()
        self.assertEqual(page.apply_button.property("on"), "true")
        self.assertEqual(page.again_button.property("on"), "false")
        self.assertIs(page.apply_button, page.last_button)


@unittest.skipUnless(sys.platform == "win32", "the console needs Windows")
@unittest.skipIf(QApplication is None, "PySide6 required")
class ConsoleKeyFinderTests(unittest.TestCase):
    def test_ctrl5_page_f1_studio_key_and_the_loopback_hand_over(self):
        import tempfile
        from unittest.mock import patch

        from PySide6.QtGui import QKeySequence, QShortcut
        from test_recorder import FakeAudio

        from audio_tower.qtui import kit, theme
        from audio_tower.ui import controller

        qt = QApplication.instance() or QApplication([])
        theme.apply(qt)
        root = kit.Root()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as folder, \
                patch("audio_tower.platforms.windows.desktop.desktop_folder", return_value=Path(folder)), \
                patch("audio_tower.platforms.windows.desktop.settings_file",
                      side_effect=lambda name: Path(folder) / name), \
                patch("audio_tower.qtui.dialogs.notice"):
            app = controller.RecorderApp(root, FakeAudio())
            desk = app.console
            qt.processEvents()
            self.assertEqual(desk.sidebar.items["keyfind"].toolTip(), "키 찾기 (Ctrl+5)")
            shortcuts = {s.key().toString(): s for s in root.findChildren(QShortcut)}
            shortcuts[QKeySequence("Ctrl+5").toString()].activated.emit()
            self.assertTrue(desk.on_page(desk.keyfind.frame))
            self.assertEqual(desk.toolbar.title.text(), "키 찾기")
            self.assertEqual(desk.tabs["keyfind"].property("on"), "true")
            rows = [key for group in app.shortcut_rows() for key, _ in group]
            self.assertIn("Ctrl+1~5", rows)
            # F1's keys come in three labelled groups.
            self.assertEqual([getattr(g, "title", "") for g in app.shortcut_rows()[1:]],
                             ["앱 전체", "녹음실과 키 찾기", "이동"])
            # F1's 이럴 때 rows: each opens the view whose card or line it names, and marks
            # it there for a moment; from the keyboard, the keyboard lands there too.
            guides = app.help_guides()
            self.assertEqual(len(guides), 4)
            for situation, check, place, action in guides:
                action()
                self.assertEqual(desk.toolbar.title.text(), place, situation)
                self.assertNotIn("·", check)
                flash = {"소리 길": desk.marks, "녹화 소리": getattr(desk.video, "flash", None),
                         "키 찾기": getattr(desk.keyfind, "flash", None)}[place]
                self.assertTrue(flash.active(), situation)
            desk.show_studio()
            guides[2][3](keyed=True)
            self.assertIs(desk.video.chat.window().focusWidget(), desk.video.chat)
            self.assertEqual(desk.video.chat.property("keyfocus"), "true")
            from audio_tower.qtui.dialogs import Sheet

            sheet = Sheet(root, "도움말과 단축키", "단축키", "info", rows=[[("F1", "도움말")]],
                          guides=guides, about=[("장면", "설명")])
            self.addCleanup(sheet.deleteLater)
            from audio_tower.qtui.dialogs import GuideRow

            # The whole F1 sheet fits a window at the app's smallest size (1280x760): its
            # panel, both columns, sits under the toolbar with room to spare.
            groups = app.shortcut_rows()
            full = Sheet(root, "도움말과 단축키", "단축키는 앱 창이 활성화되어 있을 때 쓸 수 "
                         "있습니다.", "info", rows=groups[1:], guides=guides, about=groups[0])
            self.addCleanup(full.deleteLater)
            full.adjustSize()
            self.assertLessEqual(full.panel.sizeHint().height() + desk.toolbar.height() + 16, 760)
            row = sheet.findChildren(GuideRow)[-1]
            desk.show_map()
            row.click()
            self.assertEqual((sheet.answer, sheet.chosen), ("guide", guides[-1][3]))
            page = desk.keyfind
            # FakeAudio is not the sound card: no DLL capture, and the page says so.
            self.assertIsNone(desk.chrome_capture)
            self.assertFalse(page.start_button.isEnabled())
            # A found key goes into the studio's 비트 키 through its own popups and handler.
            app.autotune_ready = True
            page.result = keyfind.KeyResult(4, True, .8, .2, (7, False), .1, True, (11, True))
            page.state = "done"
            page.update()
            with patch.object(app, "apply_preset"):
                self.assertTrue(page.apply())
            self.assertEqual(app.autotune_key, (4, True))
            self.assertEqual((app.view.key_box.get(), app.view.scale_box.get()), ("E", "단조"))
            self.assertEqual(page.state, "applied")
            self.assertFalse(page.undo_button.isHidden())
            # 되돌리기 puts back the key the studio had (크로매틱 here), through the same handler.
            with patch.object(app, "apply_preset"):
                self.assertTrue(page.undo())
            self.assertIsNone(app.autotune_key)
            self.assertEqual(app.view.key_box.current(), 0)
            self.assertEqual(page.state, "done")
            self.assertTrue(page.undo_button.isHidden())
            self.assertIn("크로매틱으로 되돌렸습니다", page.applied_line.full())
            with patch.object(app, "apply_preset"):
                self.assertTrue(page.apply())
            # A take starting takes the loopback back from a listening page.
            page.state = "listening"
            page.listener = page.feed = None
            desk.release_loopback()
            self.assertEqual(page.state, "idle")
            # Leaving the page does not: it listens on, the answer waits for the page.
            page.state = "listening"
            desk.show_studio()
            self.assertEqual(page.state, "listening")
            self.assertTrue(page.away)
            self.assertTrue(desk.on_page(app.view.body))
            # Ctrl+F reaches the page only while it is shown.
            with patch.object(page, "toggle") as toggle:
                app.on_control_shortcut(SimpleNamespace(keycode=70, keysym="f", state=4))
                toggle.assert_not_called()
                desk.show_keyfind()
                self.assertFalse(page.away)
                self.assertEqual(
                    app.on_control_shortcut(SimpleNamespace(keycode=70, keysym="f", state=4)), "break")
                toggle.assert_called_once()
            self.assertIn("Ctrl+F", rows)
            page.cancel()
            app.shutdown()


    def test_the_studio_says_its_key_came_from_key_finder_with_the_way_back(self):
        import tempfile
        from unittest.mock import patch

        from test_recorder import FakeAudio

        from audio_tower.qtui import kit, theme
        from audio_tower.qtui.song import KEY_ANSWER, KEY_PAGE
        from audio_tower.ui import controller

        qt = QApplication.instance() or QApplication([])
        theme.apply(qt)
        root = kit.Root()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as folder, \
                patch("audio_tower.platforms.windows.desktop.desktop_folder", return_value=Path(folder)), \
                patch("audio_tower.platforms.windows.desktop.settings_file",
                      side_effect=lambda name: Path(folder) / name), \
                patch("audio_tower.qtui.dialogs.notice"), \
                patch.object(controller.RecorderApp, "apply_preset"):
            app = controller.RecorderApp(root, FakeAudio())
            desk, view = app.console, app.view
            app.autotune_ready = True
            desk.show_keyfind()
            page = desk.keyfind
            line = (view.key_from, view.key_doubt, view.key_answer)
            self.assertEqual([part.isHidden() for part in line], [True] * 3)
            # A sure answer put in: where it came from, no 애매함, and the way back.
            page.result = keyfind.KeyResult(3, False, .8, .3, (0, True), .02, True, (8, False), 28.8, True)
            page.state = "done"
            self.assertTrue(page.apply())
            self.assertEqual([part.isHidden() for part in line], [False, True, False])
            self.assertEqual(view.key_from.text(), "키 찾기 결과")
            self.assertEqual(view.key_box.accessibleDescription(), "키 찾기 결과")
            self.assertEqual(view.key_answer.toolTip(), KEY_ANSWER)
            # The studio shown: the 비트 키 row is marked once.
            desk.show_studio()
            self.assertTrue(view.marks.active())
            view.marks.clear()
            desk.show_keyfind()
            desk.show_studio()
            self.assertFalse(view.marks.active())
            view.key_answer.click()  # back to the answer
            self.assertTrue(desk.on_page(page.frame))
            # A doubtful answer says 애매함, in yellow, after the words.
            page.result = keyfind.KeyResult(3, False, .6, .01, (8, False), .01, False, (8, False), 60.0, False)
            page.state = "done"
            self.assertTrue(page.apply())
            self.assertEqual([part.isHidden() for part in line], [False, False, False])
            self.assertEqual(view.key_from.text(), "키 찾기 결과,")
            self.assertEqual(view.key_doubt.property("tone"), "amber")
            self.assertEqual(view.key_box.accessibleDescription(), "키 찾기 결과, 애매함")
            self.assertIn("다음 후보", view.key_from.toolTip())
            # The owner picks another key: the key is theirs now, and the line goes.
            view.key_box.current(5)
            view.key_box.event_generate("<<ComboboxSelected>>")
            self.assertEqual([part.isHidden() for part in line], [True] * 3)
            self.assertEqual(view.key_box.accessibleDescription(), "")
            # 되돌리기 on 키 찾기 takes it away too; 다시 분석 leaves the key's line, its glyph
            # opening the page now that the answer is gone.
            self.assertTrue(page.apply())
            self.assertTrue(page.undo())
            self.assertTrue(view.key_from.isHidden())
            self.assertTrue(page.apply())
            view.key_answer_gone()
            self.assertFalse(view.key_from.isHidden())
            self.assertEqual(view.key_answer.toolTip(), KEY_PAGE)
            # Heard while 녹음실 is on screen: 크로매틱 from 분석 시작 on, then the key by itself,
            # its row marked there and then; 되돌리기 brings back the key from before.
            view.key_box.current(5)  # E
            view.key_box.event_generate("<<ComboboxSelected>>")
            mine = app.autotune_key
            settled = keyfind.KeyResult(8, False, .8, .3, (0, True), .02, True, (3, False), 28.8, True)
            page.state, page.studio_key = "listening", None
            page.listener = SimpleNamespace(stop=lambda: None, result=lambda: settled,
                                            chroma=lambda: (0.0,) * 12)
            page._go_chromatic()
            self.assertIsNone(app.autotune_key)
            self.assertEqual(view.key_box.current(), 0)
            self.assertFalse(view.scale_box.isEnabled())
            desk.show_studio()
            view.marks.clear()
            page._finish()
            self.assertEqual(app.autotune_key, (8, False))
            self.assertEqual((view.key_box.get(), view.scale_box.get()), ("Ab", "장조"))
            self.assertEqual([part.isHidden() for part in line], [False, True, False])
            self.assertTrue(view.marks.active())
            self.assertEqual(page.mark(), ("answer", 1.0))
            desk.show_keyfind()
            self.assertTrue(page.undo())
            self.assertEqual(app.autotune_key, mine)
            app.shutdown()

    def test_ctrl_f_from_the_keyboard_and_the_share_switch_stop_the_analysis(self):
        import tempfile
        from unittest.mock import Mock, patch

        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from test_recorder import FakeAudio

        from audio_tower.qtui import kit, theme
        from audio_tower.ui import controller

        qt = QApplication.instance() or QApplication([])
        theme.apply(qt)
        root = kit.Root()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as folder, \
                patch("audio_tower.platforms.windows.desktop.desktop_folder", return_value=Path(folder)), \
                patch("audio_tower.platforms.windows.desktop.settings_file",
                      side_effect=lambda name: Path(folder) / name), \
                patch("audio_tower.qtui.dialogs.notice"):
            app = controller.RecorderApp(root, FakeAudio())
            desk = app.console
            desk.show_keyfind()
            page = desk.keyfind
            qt.processEvents()
            control = Qt.KeyboardModifier.ControlModifier
            with patch.object(page, "toggle") as toggle:
                # A real Ctrl+F through the window, in English and in Korean input mode
                # (the IME hides the letter; Windows' virtual key F, 70, is left).
                for key, text in ((Qt.Key.Key_F, "f"), (Qt.Key.Key_unknown, "ㄹ")):
                    QApplication.sendEvent(page.frame, QKeyEvent(
                        QEvent.Type.KeyPress, key, control, 0, 70, 0, text))
                self.assertEqual(toggle.call_count, 2)
                # Not behind another page.
                desk.show_studio()
                QApplication.sendEvent(app.view.body, QKeyEvent(
                    QEvent.Type.KeyPress, Qt.Key.Key_F, control, 0, 70, 0, "f"))
                self.assertEqual(toggle.call_count, 2)
            # The share switch on 소리 길 stops a running analysis, as a take does. The app's
            # first device scan runs on a thread: the switch only acts once it is idle.
            desk.show_map()
            deadline = time.monotonic() + 5
            while app.state != "idle" and time.monotonic() < deadline:
                qt.processEvents()
                time.sleep(0.01)
            page.state = "listening"
            page.listener = page.feed = None
            desk.cable, app.native_audio = 3, True
            desk.share.setEnabled(True)
            with patch.object(desk.stereo, "start", Mock()) as start:
                desk.share.click()
            start.assert_called_once_with(3)
            self.assertEqual(page.state, "idle")
            self.assertIn("Chrome 공유", page.note)
            self.assertEqual(desk.toolbar.note.full(), "Chrome 공유를 켜려고 키 찾기 분석을 멈췄습니다.")
            # Nothing listening: nothing to say.
            desk.say("")
            with patch.object(desk.stereo, "start", Mock()):
                desk.toggle_share()
            self.assertEqual(desk.toolbar.note.full(), "")
            app.native_audio = False
            app.shutdown()

if __name__ == "__main__":
    unittest.main()
