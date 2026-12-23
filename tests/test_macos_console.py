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
        self.assertNotIn("Game Bar", words.say("Game Bar에서 확인"))
        for written, said in PAIRS:
            for word in ("Windows", "VB-CABLE", "Game Bar", "CABLE Output", "CABLE Input"):
                self.assertNotIn(word, said, written)


if __name__ == "__main__":
    unittest.main()
