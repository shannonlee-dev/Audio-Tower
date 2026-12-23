"""The macOS console adapters, as far as they can be checked without Core Audio: the names
they read, the gains they ask for, and the words the screens say."""

import json
import tempfile
import unittest
from pathlib import Path

from audio_tower import words
from audio_tower.core import routes
from audio_tower.platforms.macos import apps
from audio_tower.platforms.macos.host import Controls
from audio_tower.platforms.macos.words import PAIRS


class CableNames(unittest.TestCase):
    def test_blackhole_is_both_ends_of_the_cable_once_added(self):
        sinks, sources = list(routes.CABLE_SINKS), list(routes.CABLE_SOURCES)
        self.addCleanup(lambda: (routes.CABLE_SINKS.__setitem__(slice(None), sinks),
                                 routes.CABLE_SOURCES.__setitem__(slice(None), sources)))
        self.assertFalse(routes.is_cable("BlackHole 2ch"))
        routes.add_cable("BlackHole")
        routes.add_cable("blackhole")  # twice changes nothing
        self.assertTrue(routes.is_cable("BlackHole 2ch"))
        self.assertTrue(routes.is_cable_source("BlackHole 2ch"))
        self.assertTrue(routes.is_cable("CABLE Input (VB-Audio Virtual Cable)"))
        self.assertFalse(routes.is_cable_source("CABLE Input (VB-Audio Virtual Cable)"))
        self.assertFalse(routes.is_cable("MacBook Pro Speakers"))


class Apps(unittest.TestCase):
    def test_a_helper_inside_a_bundle_is_its_app(self):
        helper = {"pid": 7, "path": "/Applications/Google Chrome.app/Contents/Frameworks/"
                  "Google Chrome Framework.framework/Helpers/Google Chrome Helper.app/"
                  "Contents/MacOS/Google Chrome Helper"}
        self.assertEqual(apps.app_of(helper), ("chrome", "Google Chrome", "/Applications/Google Chrome.app"))
        self.assertEqual(apps.identify("chrome").path, "/Applications/Google Chrome.app")

    def test_a_bare_tool_and_the_system_sounds(self):
        self.assertEqual(apps.app_of({"pid": 8, "path": "/usr/bin/afplay"})[:2], ("afplay", "afplay"))
        self.assertEqual(apps.app_of({"pid": 9, "path": "/usr/sbin/systemsoundserverd"})[0], apps.SYSTEM_KEY)

    def test_this_process_is_never_an_app_of_the_mixer(self):
        import os
        self.assertTrue(apps.own({"pid": os.getpid(), "path": ""}))
        self.assertFalse(apps.own({"pid": 1, "path": "/usr/bin/afplay"}))


class Gains(unittest.TestCase):
    def test_only_apps_away_from_plain_full_volume_are_tapped(self):
        controls = Controls()
        self.assertEqual(controls.gains(), {})
        controls.session("a", percent=50)
        controls.session("b", muted=True)
        controls.boost("c", 200)
        controls.session("d", percent=100)
        self.assertEqual(controls.gains(), {"a": 0.5, "b": 0.0, "c": 2.0})
        controls.session("a", percent=50, muted=False)
        controls.boost("a", 300)
        self.assertEqual(controls.gains()["a"], 1.5)
        controls.configure(None, reset=True)  # 증폭 모두 해제 keeps the volumes
        self.assertEqual(controls.gains(), {"a": 0.5, "b": 0.0})
        self.assertEqual(controls.volume("b"), (100, True))

    def test_volumes_are_kept_between_runs_and_boosts_are_not(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder) / "sub" / "mixer.json"
            controls = Controls(store=store)
            controls.session("chrome", percent=40)
            controls.session("music", muted=True)
            controls.session("plain", percent=100)
            controls.boost("chrome", 200)
            controls.save()
            self.assertEqual(json.loads(store.read_text(encoding="utf-8")),
                             {"chrome": [40, False], "music": [100, True]})
            again = Controls(store=store)
            self.assertEqual(again.gains(), {"chrome": 0.4, "music": 0.0})
            store.write_text("not json", encoding="utf-8")
            self.assertEqual(Controls(store=store).gains(), {})


class Recording(unittest.TestCase):
    """macOS' screen recording takes one microphone and no app's sound."""

    def tags(self, mic, voice=False, chrome=False, chat="unknown", all_audio=False):
        from audio_tower.ui.routing import MIC_ONLY, record_rows
        return [tag for tag, _ in record_rows(all_audio, mic, voice, chrome, chat,
                                              saved=(MIC_ONLY, "미확인"))]

    def test_only_what_reaches_the_picked_microphone_is_in_the_video(self):
        out = "제외"
        self.assertEqual(self.tags("off", True, True, all_audio=True), [out] * 5)
        self.assertEqual(self.tags("raw", chrome=True), [out, out, "포함", out, out])
        self.assertEqual(self.tags("cable", True, True), [out, out, "포함", "포함", out])
        self.assertEqual(self.tags("cable", True, True, "browser"), [out, "포함", "포함", "포함", out])
        self.assertEqual(self.tags("cable", True, False, "same", True), [out, out, "포함", out, out])


class FakeStream:
    def __init__(self, **options):
        self.options, self.active = options, False

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    close = stop


class SecondOutput(unittest.TestCase):
    """core.monitor.Mirror: the voice on a second output, block sizes and clocks apart."""

    def mirror(self, channels=2, source=1):
        from types import SimpleNamespace

        from audio_tower.core.monitor import Mirror
        audio = SimpleNamespace(query_devices=lambda: [{"max_output_channels": channels}],
                                RawOutputStream=lambda **options: FakeStream(**options))
        return Mirror(audio, 0, 48000, source, None, {"latency": (0.005, 0.006), "blocksize": 128})

    def pull(self, mirror, frames):
        out = bytearray(frames * 2 * mirror.channels)
        mirror._render(memoryview(out), frames, None, None)
        return bytes(out)

    def test_waits_for_its_cushion_then_plays_every_sample_in_order(self):
        from array import array
        mirror = self.mirror()
        self.assertEqual(mirror.stream.options["latency"], 0.006)
        sent = array("h", range(1, 4801))
        heard = b""
        for start in range(0, 4800, 128):
            mirror.push(sent[start:start + 128].tobytes())
            heard += self.pull(mirror, 128)
        samples = [v for v in memoryview(heard).cast("h")[::2]]
        first = samples.index(1)
        self.assertGreaterEqual(first, 960)
        self.assertEqual(samples[first:], list(range(1, len(samples) - first + 1)))

    def test_what_piles_up_is_dropped_and_a_dry_queue_is_silent(self):
        mirror = self.mirror()
        for _ in range(100):
            mirror.push(b"\1\0" * 480)
        self.assertLessEqual(len(mirror.data), 4 * mirror.cushion)
        while mirror.data:
            self.pull(mirror, 480)
        self.assertEqual(self.pull(mirror, 480), bytes(480 * 4))
        self.assertFalse(mirror.primed)


class Share(unittest.TestCase):
    def test_level_and_gain_of_what_is_sent(self):
        from unittest.mock import patch

        from audio_tower.platforms.macos import stereo

        class Source:
            gain, now, running = 0.0, 0, False

            def set_gain(self, gain):
                self.gain = gain

            def start(self):
                self.running = True

            def stop(self):
                self.running = False

            def alive(self):
                return self.running

            def meter(self):  # a constant half scale
                return 1, 0.5, 0.25 * self.now, self.now

        source = Source()
        send = stereo.StereoSend(source, None)
        send.gain = 0.5
        with patch.object(stereo, "_uid", return_value=None), self.assertRaises(OSError):
            send.start(1)
        self.assertFalse(send.active)
        clock = [100.0]
        with patch.object(stereo, "_uid", return_value="BlackHole2ch_UID"), \
                patch.object(stereo.time, "monotonic", side_effect=lambda: clock[0]):
            send.start(1)
            self.assertEqual((source.uid, source.gain), ("BlackHole2ch_UID", 0.5))
            self.assertTrue(send.healthy())
            for _ in range(5):
                self.assertEqual(send.peak, 0.25)
                clock[0] += 1
                source.now += 96000
            self.assertAlmostEqual(send.level.db, -12.04, 1)
        send.stop()
        self.assertFalse(send.active or source.running)


class Words(unittest.TestCase):
    def setUp(self):
        self.addCleanup(words.use, [])

    def test_windows_build_says_its_text_as_written(self):
        self.assertEqual(words.say("Windows 소리 설정"), "Windows 소리 설정")

    def test_macos_names_its_own_system_and_cable(self):
        words.use(PAIRS)
        self.assertEqual(words.say("Windows 소리 설정 열기"), "macOS 사운드 설정 열기")
        self.assertEqual(words.say("VB-CABLE을 찾지 못했습니다."), "BlackHole을 찾지 못했습니다.")
        self.assertEqual(words.say("받는 앱의 입력을 CABLE Output으로 고르세요."),
                         "받는 앱의 입력을 BlackHole로 고르세요.")
        self.assertEqual(words.say("녹음 종료 (Ctrl+S, Ctrl+Shift+X)"), "녹음 종료 (⌘S, ⇧⌘X)")
        self.assertNotIn("Game Bar", words.say("Game Bar에서 확인"))
        for written, said in PAIRS:
            for word in ("Windows", "VB-CABLE", "Game Bar", "CABLE Output", "CABLE Input"):
                self.assertNotIn(word, said, written)


if __name__ == "__main__":
    unittest.main()
