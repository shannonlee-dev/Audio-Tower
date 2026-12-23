"""장면: the scene model (names, storage, apply order, missing devices, the tune left alone)
and, on Windows, the toolbar's menu, its name sheet and Ctrl+Shift+1..4."""

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from audio_tower import config
from audio_tower.core import scenes as model
from audio_tower.core.scenes import Scene, Setup
from audio_tower.ui import scenes

SESSION = Setup(mic="MiniFuse 1 마이크", voice="both", local="헤드폰(MiniFuse 1)", share=True,
             record=("game", "cable", "separate"))
COVER = Setup(mic="MiniFuse 1 마이크", voice="local", local="헤드폰(MiniFuse 1)",
              mirror="JBL Tour Pro 3", record=("none", "off", "unknown"))


class ModelTests(unittest.TestCase):
    def test_names_are_one_line_unique_and_short(self):
        self.assertEqual(model.clean("  합창 \n 밤 "), "합창 밤")
        self.assertEqual(model.name_problem("", []), "이름을 입력하세요.")
        self.assertEqual(model.name_problem("   ", []), "이름을 입력하세요.")
        self.assertIn("20자", model.name_problem("가" * 21, []))
        self.assertEqual(model.name_problem("가" * 20, []), "")
        self.assertIn("같은 이름", model.name_problem("Session", ["session"]))
        self.assertIn("같은 이름", model.name_problem(" 합창 ", ["합창"]))
        # A scene being renamed may keep its name or change its case only.
        self.assertEqual(model.name_problem("SESSION", ["session"], keep="session"), "")
        self.assertIn("같은 이름", model.name_problem("커버", ["session", "커버"], keep="session"))

    def test_four_slots_have_shortcuts(self):
        self.assertEqual([model.shortcut(i) for i in range(6)],
                         ["", "Ctrl+Shift+1", "Ctrl+Shift+2", "Ctrl+Shift+3", "Ctrl+Shift+4", ""])
        # The menu's order: the numbered ones by number, then the rest as they were saved.
        loose = [Scene("c", SESSION), Scene("b", SESSION, 3), Scene("a", SESSION, 1), Scene("d", SESSION)]
        self.assertEqual([s.name for s in model.ordered(loose)], ["a", "b", "c", "d"])

    def test_voice_routes_go_line_by_line_as_clicks(self):
        def walk(start, target):
            steps, now = [], start
            for _ in range(4):
                step = model.voice_step(now, target)
                if step is None:
                    return steps
                steps.append(step)
                now = FakeDesk.CLICK[step](now)
            self.fail("no route")

        self.assertEqual(walk("off", "both"), ["local", "virtual"])
        self.assertEqual(walk("local", "cable"), ["virtual", "local"])
        self.assertEqual(walk("cable", "local"), ["local", "virtual"])
        self.assertEqual(walk("both", "off"), ["stop"])
        self.assertEqual(walk("both", "both"), [])
        for start in model.VOICE:
            for target in model.VOICE:
                self.assertLessEqual(len(walk(start, target)), 3)

    def test_left_out_parts(self):
        self.assertEqual(SESSION.without("local").voice, "cable")
        self.assertEqual(SESSION.without("cable").voice, "local")
        self.assertFalse(SESSION.without("cable").share)
        self.assertEqual(COVER.without("local").voice, "off")
        self.assertEqual(COVER.without("local").mirror, "")
        self.assertEqual(COVER.without("mirror").mirror, "")
        self.assertEqual(COVER.without(), COVER)
        # 동시 듣기 never runs beside the share (the virtual mic holds the second output).
        self.assertEqual(Setup(voice="local", mirror="X", share=True).without().mirror, "")

    def test_round_trip_and_a_hand_edited_file(self):
        saved = [Scene("합창", SESSION, 1), Scene("커버 녹음", COVER, 3), Scene("밤", COVER)]
        data = json.loads(json.dumps(model.to_data(saved)))
        self.assertEqual(model.from_data(data), saved)
        self.assertFalse(model.unslotted(data))
        self.assertNotIn("tune", json.dumps(data))  # no tune is ever stored
        broken = data + ["x", {"name": "합창"}, {"name": "가" * 30}, {"name": ""},
                         {"name": "새 장면", "voice": "loud", "share": "yes", "record": {"audio": 3}},
                         {"name": "같은 번호", "slot": 1}, {"name": "큰 번호", "slot": 9},
                         {"name": "글자 번호", "slot": "2"}]
        loaded = model.from_data(broken)
        # Numbered first; a slot taken, out of range or not a number leaves it with none.
        self.assertEqual([(s.name, s.slot) for s in loaded],
                         [("합창", 1), ("커버 녹음", 3), ("밤", 0), ("새 장면", 0), ("같은 번호", 0),
                          ("큰 번호", 0), ("글자 번호", 0)])
        self.assertEqual(loaded[3].setup, Setup())
        self.assertEqual(model.from_data({"scenes": 1}), [])

    def test_a_file_from_before_the_slots_keeps_every_scene(self):
        old = [{"name": n, "voice": "local"} for n in ("합창", "커버", "방송", "연습", "밤", "아침")]
        self.assertTrue(model.unslotted(old))
        loaded = model.from_data(old)
        self.assertEqual([(s.name, s.slot) for s in loaded],
                         [("합창", 1), ("커버", 2), ("방송", 3), ("연습", 4), ("밤", 0), ("아침", 0)])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "song-settings.json"
            path.write_text(json.dumps({"mix": False, "scenes": old}), encoding="utf-8")
            book = scenes.SceneBook(path)
            self.assertEqual([s.slot for s in book.scenes], [1, 2, 3, 4, 0, 0])
            # Written back once with the slots, the other settings kept.
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual([(s["name"], s["slot"]) for s in stored["scenes"]],
                             [("합창", 1), ("커버", 2), ("방송", 3), ("연습", 4), ("밤", 0), ("아침", 0)])
            self.assertFalse(stored["mix"])
            self.assertEqual(scenes.SceneBook(path).scenes, book.scenes)

    def test_config_keeps_the_other_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "song-settings.json"
            self.assertEqual(config.load_scenes(path), [])
            config.save_mix(path, False)
            config.save_scenes(path, model.to_data([Scene("합창", SESSION, 1)]))
            self.assertFalse(config.load_mix(path))
            self.assertEqual(model.from_data(config.load_scenes(path)), [Scene("합창", SESSION, 1)])
            path.write_text('{"scenes": "no"}', encoding="utf-8")
            self.assertEqual(config.load_scenes(path), [])


class Combo:
    """The studio's popups as the scene code uses them (kit.Combo's Tk words)."""

    def __init__(self, values, index=0, on_pick=None):
        self.values, self.index, self.on_pick = list(values), index, on_pick

    def __getitem__(self, option):
        return tuple(self.values)

    def get(self):
        return self.values[self.index] if 0 <= self.index < len(self.values) else ""

    def current(self, index=None):
        if index is None:
            return self.index
        self.index = index
        return None

    def event_generate(self, _sequence):
        if self.on_pick:
            self.on_pick()


class FakeDesk:
    """The console and controller as a scene sees them: each click changes what it would
    change in the app, and every click is logged in order."""

    CLICK = {"local": lambda v: {"off": "local", "local": "off", "cable": "both", "both": "cable"}[v],
             "virtual": lambda v: {"off": "cable", "cable": "off", "local": "both", "both": "local"}[v],
             "stop": lambda v: "off"}

    def __init__(self, outputs=("헤드폰(MiniFuse 1) (마이크와 같은 장치)", "JBL Tour Pro 3",
                                "CABLE Input(VB-Audio Virtual Cable)"),
                 mics=("MiniFuse 1 마이크 (기본)", "노트북 마이크")):
        self.calls = []
        self.route = "off"
        self.mirror = ""
        self.picks = model.RECORD_DEFAULT
        self.listening = False  # 키 찾기
        self.default = ""  # 앱 소리 출력 (the Windows default output); "" before the list is read
        names = list(outputs)
        cable = next((i for i, n in enumerate(names) if n.startswith("CABLE")), None)
        self.app = SimpleNamespace(
            state="idle", local_output=names[0], outputs=list(enumerate(names)),
            is_cable=lambda name: name.startswith("CABLE"),
            choose_local=self.choose_local, restart_monitor=self.restart_monitor,
            # The tune, which no scene may touch.
            autotune_version=5, autotune_on=True, autotune_key=(4, True), mix=False,
            out_of_key=True)
        self.view = SimpleNamespace(
            mic=Combo(mics, 1, lambda: self.calls.append(("mic", self.view.mic.get()))),
            monitor_output=Combo(names, 0), cable_index=cable,
            local_index=0)
        self.stereo = SimpleNamespace(active=False)

    def sync(self):
        app = self.app
        app.monitor_on = self.route != "off"
        app.dual = self.route == "both"
        index = self.view.cable_index if self.route == "cable" else 0
        self.view.monitor_output.current(index)
        app.mirror_output = self.mirror if self.route == "local" else ""

    def record_picks(self):
        return self.picks

    def windows_outputs(self):
        # Windows lists the same devices as the monitor popup, without its marks or the cable.
        return [n.removesuffix(" (마이크와 같은 장치)") for _, n in self.app.outputs
                if not n.startswith("CABLE")]

    def windows_default(self):
        return self.default

    def make_default(self, name):
        self.calls.append(("default", name))
        if name in self.windows_outputs():
            self.default = name

    def set_record(self, picks):
        self.calls.append(("record", tuple(picks)))
        self.picks = tuple(picks)

    def choose_local(self, label):
        self.calls.append(("local", label))
        self.app.local_output = label

    def restart_monitor(self, mirror=None):
        self.calls.append(("mirror", mirror))
        self.mirror = "" if mirror is None else self.app.outputs[mirror][1]
        self.sync()

    def toggle_edge(self, key):
        self.calls.append(("edge", key))
        if key == "virtual" and self.view.cable_index is None:
            return
        self.route = self.CLICK[key](self.route)
        self.mirror = ""
        self.sync()

    def stop_voice(self):
        self.calls.append(("stop",))
        self.route, self.mirror = "off", ""
        self.sync()

    def toggle_share(self):
        self.calls.append(("share", not self.stereo.active))
        if self.view.cable_index is not None:
            self.stereo.active = not self.stereo.active

    def release_loopback(self):
        self.calls.append(("release",))
        was, self.listening = self.listening, False
        return was


def desk():
    d = FakeDesk()
    d.sync()
    return d


class RecallTests(unittest.TestCase):
    def tune(self, d):
        a = d.app
        return a.autotune_version, a.autotune_on, a.autotune_key, a.mix, a.out_of_key

    def test_capture_and_recall_round_trip_in_click_order(self):
        d = desk()
        before = self.tune(d)
        outcome = scenes.recall(d, SESSION)
        self.assertEqual(outcome, scenes.Outcome())
        self.assertEqual(scenes.capture(d), SESSION)
        self.assertEqual(d.calls, [("mic", "MiniFuse 1 마이크 (기본)"), ("edge", "local"),
                                   ("edge", "virtual"), ("release",), ("share", True),
                                   ("record", ("game", "cable", "separate"))])
        # From the session to the cover: the share off first (it frees the second output),
        # then local only, then 동시 듣기, then 녹화 소리.
        d.calls.clear()
        self.assertEqual(scenes.recall(d, COVER), scenes.Outcome())
        self.assertEqual(scenes.capture(d), COVER)
        self.assertEqual(d.calls, [("share", False), ("edge", "virtual"), ("mirror", 1),
                                   ("record", ("none", "off", "unknown"))])
        self.assertEqual(self.tune(d), before)  # the tune is exactly as it was
        # Recalling the scene the app is in changes nothing.
        d.calls.clear()
        scenes.recall(d, COVER)
        self.assertEqual(d.calls, [])

    def test_a_missing_device_leaves_out_only_what_needs_it(self):
        d = FakeDesk(outputs=("헤드폰(MiniFuse 1)", "CABLE Input(VB-Audio Virtual Cable)"))
        d.sync()
        outcome = scenes.recall(d, COVER)
        self.assertEqual(outcome.gone, ("JBL Tour Pro 3",))
        self.assertEqual(outcome.failed, ())
        now = scenes.capture(d)
        self.assertEqual((now.voice, now.mirror, now.record), ("local", "", COVER.record))
        text = scenes.recalled_text(outcome)
        self.assertEqual(text, "JBL Tour Pro 3 빼고 불러왔습니다.")
        # My voice is never moved to a device the scene does not name: with its device gone,
        # the session sends only to the virtual mic.
        d = FakeDesk(outputs=("JBL Tour Pro 3", "CABLE Input(VB-Audio Virtual Cable)"))
        d.sync()
        outcome = scenes.recall(d, SESSION)
        self.assertEqual(outcome.gone, ("헤드폰(MiniFuse 1)",))
        self.assertEqual(scenes.capture(d).voice, "cable")
        self.assertTrue(d.stereo.active)
        self.assertEqual(d.app.local_output, "JBL Tour Pro 3")

    def test_a_missing_mic_or_cable(self):
        d = FakeDesk(mics=("노트북 마이크",))
        d.sync()
        outcome = scenes.recall(d, SESSION)
        self.assertEqual(outcome.gone, ("MiniFuse 1 마이크",))
        self.assertEqual(scenes.capture(d).voice, "both")  # the rest still applies
        d = FakeDesk(outputs=("헤드폰(MiniFuse 1)", "JBL Tour Pro 3"))
        d.sync()
        outcome = scenes.recall(d, SESSION)
        self.assertEqual(outcome.gone, ("가상 마이크",))
        self.assertEqual((scenes.capture(d).voice, d.stereo.active), ("local", False))
        self.assertEqual(scenes.recalled_text(outcome), "가상 마이크 빼고 불러왔습니다.")

    def test_a_click_that_cannot_run_is_named(self):
        d = desk()
        d.toggle_share = lambda: d.calls.append(("share", "failed"))  # its own alert says why
        outcome = scenes.recall(d, SESSION)
        self.assertEqual(outcome.failed, ("share",))
        self.assertEqual(scenes.recalled_text(outcome), "Chrome 공유를 바꾸지 못하고 나머지를 불러왔습니다.")
        # Where the whole does not fit beside the status, the point first: 만 keeps that the
        # rest came in.
        self.assertEqual(scenes.recalled_text(outcome).brief[0], "Chrome 공유만 못 바꿨습니다.")
        three = scenes.Outcome(failed=("voice", "share", "record"))
        self.assertEqual(scenes.recalled_text(three, "되돌렸습니다").brief,
                         ("목소리 송출 외 2개만 못 되돌렸습니다.", "3가지만 못 되돌렸습니다."))
        two = scenes.Outcome(gone=("JBL Tour Pro 3", "AirPods Pro"))
        self.assertEqual(scenes.recalled_text(two).brief,
                         ("JBL Tour Pro 3, AirPods Pro만 빼고 불러왔습니다.", "장치 2개만 빼고 불러왔습니다."))

    def test_key_finding_stops_for_the_share_and_says_so(self):
        d = desk()
        d.listening = True
        outcome = scenes.recall(d, SESSION)
        self.assertTrue(outcome.keyfind)
        self.assertLess(d.calls.index(("release",)), d.calls.index(("share", True)))
        self.assertEqual(scenes.recalled_text(outcome), "Chrome 공유를 켜려고 키 찾기 분석을 멈췄습니다.")
        # A scene without the share leaves 키 찾기 listening.
        d = desk()
        d.listening = True
        scenes.recall(d, COVER)
        self.assertTrue(d.listening)
        self.assertNotIn(("release",), d.calls)

    def test_book_saves_recalls_and_refuses_during_a_take(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "song-settings.json"
            book = scenes.SceneBook(path)
            d = desk()
            self.assertEqual(book.state(d), ("", False))
            self.assertEqual(book.recall_slot(d, 1), "Ctrl+Shift+1에 저장된 장면이 없습니다.")
            self.assertEqual(book.add(" 합창 ", SESSION), "")
            self.assertEqual(book.add("커버 녹음", COVER), "")
            with self.assertRaises(ValueError):
                book.add("합창", COVER)
            for name in ("셋", "넷", "다섯"):
                book.add(name, Setup())
            self.assertEqual(book.names(), ["합창", "커버 녹음", "셋", "넷", "다섯"])
            self.assertEqual(scenes.SceneBook(path).names(), book.names())  # stored in order
            self.assertEqual(book.state(d), ("다섯", False))
            self.assertEqual(book.recall_slot(d, 1), "")
            self.assertEqual(book.state(d), ("합창", True))
            d.picks = ("all", "cable", "separate")  # changed by hand on 녹화 소리
            self.assertEqual(book.state(d), ("합창", False))
            d.app.state = "recording"
            d.calls.clear()
            self.assertEqual(book.recall(d, "커버 녹음"), "녹음 중이라 ‘커버 녹음’을 불러오지 않았습니다.")
            self.assertEqual(d.calls, [])
            self.assertEqual(book.state(d), ("합창", False))
            d.app.state = "idle"
            book.rename("합창", "합창 밤")
            self.assertEqual(book.state(d), ("합창 밤", False))
            book.overwrite("합창 밤", scenes.capture(d))
            self.assertEqual(book.state(d), ("합창 밤", True))
            book.delete("합창 밤")
            self.assertEqual(book.state(d), ("", False))
            self.assertEqual(scenes.SceneBook(path).names(), ["커버 녹음", "셋", "넷", "다섯"])
            # Its slot stays empty: the others keep their numbers.
            self.assertEqual([s.slot for s in scenes.SceneBook(path).scenes], [2, 3, 4, 0])
            # A file that cannot be written keeps the scenes for this run and says so.
            stuck = scenes.SceneBook(Path(folder))  # a folder, not a file
            self.assertEqual(stuck.add("합창", SESSION), scenes.UNSAVED)
            self.assertEqual(stuck.names(), ["합창"])

    def test_a_partial_recall_is_its_own_state_not_a_change_by_hand(self):
        with tempfile.TemporaryDirectory() as folder:
            book = scenes.SceneBook(Path(folder) / "song-settings.json")
            book.add("커버 녹음", COVER)
            d = FakeDesk(outputs=("헤드폰(MiniFuse 1)", "CABLE Input(VB-Audio Virtual Cable)"))
            d.sync()
            self.assertIn("JBL Tour Pro 3", book.recall(d, "커버 녹음"))
            # The app is in the scene as far as it could go: not "changed by hand".
            self.assertEqual(book.state(d), ("커버 녹음", True))
            self.assertEqual(book.missing(d), [("JBL Tour Pro 3", False)])
            self.assertIsNone(book.finish(d))  # nothing is back yet
            # The device comes back: said to be back until the scene is finished.
            d.app.outputs.append((2, "JBL Tour Pro 3"))
            self.assertEqual(book.missing(d), [("JBL Tour Pro 3", True)])
            # Finished by itself through the same clicks: all of it, nothing missing.
            d.calls.clear()
            done = book.finish(d)
            self.assertEqual(done.text, "JBL Tour Pro 3이 연결되어 ‘커버 녹음’을 마저 불러왔습니다.")
            self.assertEqual(done.text.brief, ("‘커버 녹음’을 마저 불러왔습니다.", "장면을 마저 불러왔습니다."))
            self.assertEqual((done.name, done.back, done.after), ("커버 녹음", ("JBL Tour Pro 3",), COVER))
            self.assertEqual(d.calls, [("mirror", 2)])  # 동시 듣기, as its click brings it in
            self.assertEqual(scenes.capture(d), COVER)
            self.assertEqual((book.state(d), book.missing(d), book.partial), (("커버 녹음", True), [], None))
            self.assertIsNone(book.finish(d))  # once
            # A change by hand after a partial recall is a change by hand.
            d = FakeDesk(outputs=("헤드폰(MiniFuse 1)", "CABLE Input(VB-Audio Virtual Cable)"))
            d.sync()
            book.recall(d, "커버 녹음")
            d.picks = ("all", "raw", "same")
            self.assertEqual((book.state(d), book.missing(d)), (("커버 녹음", False), []))
            # The device coming back then leaves the scene as it is, and says it is back.
            d.app.outputs.append((2, "JBL Tour Pro 3"))
            d.calls.clear()
            self.assertIsNone(book.finish(d))
            self.assertEqual(d.calls, [])
            self.assertEqual(book.returned(d), ["JBL Tour Pro 3"])
            # Saving over it makes the scene whole again.
            book.overwrite("커버 녹음", scenes.capture(d))
            self.assertIsNone(book.partial)

    def test_a_recall_can_be_taken_back_until_something_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            book = scenes.SceneBook(Path(folder) / "song-settings.json")
            book.add("합창", SESSION)
            book.add("커버 녹음", COVER)
            d = desk()
            start = scenes.capture(d)
            book.recall(d, "합창")
            self.assertEqual(book.undoable(d), "합창")
            book.recall(d, "커버 녹음")
            self.assertEqual(book.undoable(d), "커버 녹음")
            d.calls.clear()
            self.assertEqual(book.take_back(d), "")
            # Through the same clicks, back to the session, which is the active scene again.
            self.assertEqual(scenes.capture(d), SESSION)
            self.assertIn(("share", True), d.calls)
            self.assertEqual(book.state(d), ("합창", True))
            self.assertEqual(book.undoable(d), "")  # once
            # A change by hand ends it for good, even when it is put back.
            book.recall(d, "커버 녹음")
            picks = d.picks
            d.picks = ("all", "raw", "same")
            self.assertEqual(book.undoable(d), "")
            d.picks = picks
            self.assertEqual(book.undoable(d), "")
            # Never during a take; and a recall that changed nothing has nothing to take back.
            book.recall(d, "합창")
            d.app.state = "recording"
            self.assertEqual(book.take_back(d), "녹음 중이라 되돌리지 않았습니다.")
            self.assertEqual(scenes.capture(d), SESSION)
            d.app.state = "idle"
            book.recall(d, "합창")
            self.assertEqual(book.undoable(d), "")
            # From nothing recalled: back to no scene at all.
            d = desk()
            book.active = ""
            book.recall(d, "합창")
            book.take_back(d)
            self.assertEqual((scenes.capture(d), book.state(d)), (start, ("", False)))
            # Taking back to a device gone since leaves it out and says so.
            book.recall(d, "커버 녹음")
            book.recall(d, "합창")
            d.app.outputs = [o for o in d.app.outputs if o[1] != "JBL Tour Pro 3"]
            self.assertEqual(book.take_back(d),
                             "JBL Tour Pro 3 빼고 되돌렸습니다.")
            # Deleting the scene it would name, or bring back, ends it.
            book.recall(d, "커버 녹음")
            book.delete("커버 녹음")
            self.assertIsNone(book.undo)

    def test_a_partial_scene_waits_for_a_take_and_keeps_its_take_back(self):
        with tempfile.TemporaryDirectory() as folder:
            book = scenes.SceneBook(Path(folder) / "song-settings.json")
            book.add("커버 녹음", COVER)
            d = FakeDesk(outputs=("헤드폰(MiniFuse 1)", "CABLE Input(VB-Audio Virtual Cable)"))
            d.sync()
            start = scenes.capture(d)
            book.recall(d, "커버 녹음")
            self.assertEqual(book.undoable(d), "커버 녹음")
            d.app.outputs.append((2, "JBL Tour Pro 3"))
            # Never during a take: it waits, still listed as back.
            for state in ("starting", "recording", "saving"):
                d.app.state = state
                d.calls.clear()
                self.assertIsNone(book.finish(d))
                self.assertEqual(d.calls, [])
                self.assertEqual(book.missing(d), [("JBL Tour Pro 3", True)])
                self.assertIn(state, scenes.WAIT)
            d.app.state = "idle"
            self.assertIsNotNone(book.finish(d))
            # 불러오기 전으로 되돌리기 still goes back to before the first, partial load.
            self.assertEqual(book.undoable(d), "커버 녹음")
            book.take_back(d)
            self.assertEqual(scenes.capture(d), start)
            # Two devices gone, one back: that part comes in, the other is still left out.
            setup = replace_setup(COVER, local="헤드폰(MiniFuse 1)", mirror="JBL Tour Pro 3",
                                  mic="노트북 마이크 2")
            book.overwrite("커버 녹음", setup)
            d = FakeDesk(outputs=("헤드폰(MiniFuse 1)", "CABLE Input(VB-Audio Virtual Cable)"))
            d.sync()
            book.recall(d, "커버 녹음")
            self.assertEqual(book.partial.gone, ("노트북 마이크 2", "JBL Tour Pro 3"))
            d.app.outputs.append((2, "JBL Tour Pro 3"))
            done = book.finish(d)
            self.assertEqual(done.text, "JBL Tour Pro 3이 연결되어 ‘커버 녹음’의 그 부분을 불러왔습니다.")
            self.assertEqual(book.partial.gone, ("노트북 마이크 2",))

    def test_slots_stay_and_a_new_scene_takes_the_first_empty_one(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "song-settings.json"
            book = scenes.SceneBook(path)
            for name in ("합창", "커버 녹음", "셋", "넷", "다섯"):
                book.add(name, Setup())
            self.assertEqual([(s.name, s.slot) for s in book.scenes],
                             [("합창", 1), ("커버 녹음", 2), ("셋", 3), ("넷", 4), ("다섯", 0)])
            self.assertEqual(book.free_slot(), 0)
            # Deleting the second: no other scene changes number; its slot stays empty.
            book.delete("커버 녹음")
            self.assertEqual([s.name if s else None for s in book.slots()], ["합창", None, "셋", "넷"])
            self.assertEqual(book.in_slot(2), "")
            d = desk()
            self.assertEqual(book.recall_slot(d, 2), "Ctrl+Shift+2에 저장된 장면이 없습니다.")
            self.assertEqual(book.recall_slot(d, 3), "")
            self.assertEqual(book.active, "셋")
            # A scene with no number does not move up into it by itself.
            self.assertEqual([(s.name, s.slot) for s in scenes.SceneBook(path).scenes],
                             [("합창", 1), ("셋", 3), ("넷", 4), ("다섯", 0)])
            # A new scene takes the first empty slot.
            self.assertEqual(book.free_slot(), 2)
            book.add("여섯", Setup())
            self.assertEqual(book.in_slot(2), "여섯")
            book.add("일곱", Setup())
            self.assertEqual(book.scene("일곱").slot, 0)
            self.assertEqual(book.names(), ["합창", "여섯", "셋", "넷", "다섯", "일곱"])
            # New slots from the 단축키 sheet: every scene once.
            book.arrange(["다섯", None, "합창", "셋"], ["넷", "일곱", "여섯"])
            self.assertEqual([(s.name, s.slot) for s in scenes.SceneBook(path).scenes],
                             [("다섯", 1), ("합창", 3), ("셋", 4), ("넷", 0), ("일곱", 0), ("여섯", 0)])
            self.assertEqual(book.active, "일곱")  # new slots never change what is active
            with self.assertRaises(ValueError):
                book.arrange(["다섯", None, None, None], [])

    def test_delete_and_overwrite_at_once_and_put_back_exactly(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "song-settings.json"
            book = scenes.SceneBook(path)
            for name, setup in (("합창", SESSION), ("커버 녹음", COVER), ("셋", Setup())):
                book.add(name, setup)
            d = desk()
            book.recall(d, "커버 녹음")
            kept = book.scene("커버 녹음")
            # 삭제: gone at once, its slot empty; 되돌리기 puts it back as it was.
            self.assertEqual(book.delete("커버 녹음"), "")
            self.assertEqual((book.active, book.undo), ("", None))
            self.assertEqual(book.removed.kind, "delete")
            self.assertEqual(book.restore(), "")
            self.assertEqual(book.scene("커버 녹음"), kept)  # name, setup and slot
            self.assertEqual(book.names(), ["합창", "커버 녹음", "셋"])
            self.assertEqual((book.active, book.undoable(d)), ("커버 녹음", "커버 녹음"))
            self.assertEqual(scenes.SceneBook(path).scenes, book.scenes)
            self.assertIsNone(book.removed)
            self.assertEqual(book.restore(), "")  # once
            # 덮어쓰기: the setup now; 되돌리기 puts the old setup back in the same slot.
            old = book.scene("합창")
            book.overwrite("합창", Setup(voice="local"))
            self.assertEqual(book.scene("합창").setup, Setup(voice="local"))
            self.assertEqual(book.active, "합창")
            book.restore()
            self.assertEqual(book.scene("합창"), old)
            self.assertEqual(book.active, "커버 녹음")
            self.assertEqual(scenes.SceneBook(path).scene("합창"), old)
            # Any other change to the scenes ends the offer, so a name or slot is never taken twice.
            for change in (lambda: book.add("넷", Setup()), lambda: book.rename("셋", "삼"),
                           lambda: book.arrange([s.name if s else None for s in book.slots()],
                                                [s.name for s in book.scenes if not s.slot])):
                book.delete("합창")
                change()
                self.assertIsNone(book.removed)
                self.assertIsNone(book.scene("합창"))
                book.add("합창", SESSION)

    def test_a_scene_says_what_it_would_change_now(self):
        d = desk()
        scenes.recall(d, SESSION)
        # The session itself: nothing would change.
        self.assertEqual(scenes.would_change(d, SESSION), [])
        # The cover from the session: my voice leaves the virtual mic (who hears it there is
        # named, and it leads, in yellow), the share goes off, 동시 듣기 comes in, 녹화 소리.
        rows = scenes.would_change(d, COVER, receivers=["Teams"])
        self.assertEqual(rows[0], ("Teams로 가는 목소리 꺼짐", True))
        words = [w for w, _ in rows]
        self.assertIn("Chrome 공유 꺼짐", words)
        self.assertIn("동시 듣기 JBL Tour Pro 3으로", words)
        self.assertIn("녹음할 오디오: 없음", words)
        self.assertNotIn("내 목소리 듣기 켜짐", words)  # heard already in the session
        self.assertFalse(any(risky for w, risky in rows[1:]))
        # A device that is not connected is said, in yellow, as the part left out.
        d = FakeDesk(outputs=("헤드폰(MiniFuse 1)", "CABLE Input(VB-Audio Virtual Cable)"))
        d.sync()
        rows = scenes.would_change(d, COVER)
        self.assertIn(("JBL Tour Pro 3이 없어 일부 빠짐", True), rows)
        self.assertNotIn("동시 듣기 JBL Tour Pro 3으로", [w for w, _ in rows])
        for words, _ in rows:
            self.assertNotIn("·", words)

    def test_a_change_by_hand_is_named_against_the_scene(self):
        d = desk()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        book = scenes.SceneBook(Path(folder.name) / "song-settings.json")
        scenes.recall(d, SESSION)
        book.add("합창", scenes.capture(d))
        self.assertEqual(book.drift(d), [])
        d.toggle_share()
        d.set_record(("all", "cable", "separate"))
        self.assertEqual(book.drift(d), ["Chrome 공유: 장면은 켜짐, 지금 꺼짐",
                                         "녹음할 오디오: 장면은 선택한 앱만, 지금 모두"])

    def test_described_in_the_owners_words(self):
        rows = dict(scenes.describe(COVER))
        self.assertEqual(rows["듣는 장치"], "헤드폰(MiniFuse 1), 동시 듣기 JBL Tour Pro 3")
        self.assertEqual(rows["녹화 소리"], "없음 (무음 영상)")
        self.assertEqual(dict(scenes.describe(SESSION))["내 목소리"], "듣고 가상 마이크로 보내기")
        for _, words in scenes.describe(SESSION):
            self.assertNotIn("·", words)
        # The mic is not off when the voice only goes nowhere; the 녹화 소리 parts keep the
        # page's own names.
        quiet = Setup(mic="MiniFuse 1 마이크", voice="off", record=("game", "off", "unknown"))
        rows = dict(scenes.describe(quiet))
        self.assertEqual(rows["내 목소리"], "듣지도 보내지도 않음")
        self.assertEqual(rows["녹화 소리"], "선택한 앱만, 녹화 마이크 꺼짐, 상대방 목소리 출처 모름")


class AppOutputTests(unittest.TestCase):
    """앱 소리 출력 (the Windows default output) in a scene: saved, recalled through its
    popup after my voice and before the share, left as it is by a scene that does not name
    it, left out while its device is gone, taken back, and named when changed by hand."""

    JBL = "JBL Tour Pro 3"
    PHONES = "헤드폰(MiniFuse 1)"

    def book(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return scenes.SceneBook(Path(folder.name) / "song-settings.json")

    def test_saved_with_the_scene_and_an_old_scene_reads_as_leaving_it(self):
        d = desk()
        d.default = self.PHONES
        self.assertEqual(scenes.capture(d).app_output, self.PHONES)
        saved = [Scene("합창", replace_setup(SESSION, app_output=self.JBL), 1)]
        data = json.loads(json.dumps(model.to_data(saved)))
        self.assertEqual(data[0]["app_output"], self.JBL)
        self.assertEqual(model.from_data(data), saved)
        # A scene saved before 앱 소리 출력 was kept: it leaves the default output as it is.
        del data[0]["app_output"]
        self.assertEqual(model.from_data(data)[0].setup.app_output, "")
        self.assertEqual(dict(scenes.describe(model.from_data(data)[0].setup))["앱 소리 출력"],
                         "바꾸지 않음")
        self.assertEqual(dict(scenes.describe(saved[0].setup))["앱 소리 출력"], self.JBL)

    def test_recalled_after_my_voice_and_before_the_share(self):
        d = desk()
        d.default = self.PHONES
        session = replace_setup(SESSION, app_output=self.JBL)
        self.assertEqual(scenes.recall(d, session), scenes.Outcome())
        self.assertEqual(scenes.capture(d), session)
        self.assertEqual(d.calls, [("mic", "MiniFuse 1 마이크 (기본)"), ("edge", "local"),
                                   ("edge", "virtual"), ("default", self.JBL), ("release",),
                                   ("share", True), ("record", ("game", "cable", "separate"))])
        # My voice stays on the devices the scene names: only the apps' sound moved.
        self.assertEqual((d.app.local_output, scenes.capture(d).voice),
                         ("헤드폰(MiniFuse 1) (마이크와 같은 장치)", "both"))
        # Already there: no click.
        d.calls.clear()
        scenes.recall(d, session)
        self.assertEqual(d.calls, [])
        # 동시 듣기 on the device that becomes the default comes in before it.
        d.calls.clear()
        cover = replace_setup(COVER, app_output=self.PHONES)
        scenes.recall(d, cover)
        self.assertEqual(scenes.capture(d), cover)
        self.assertLess(d.calls.index(("mirror", 1)), d.calls.index(("default", self.PHONES)))

    def test_an_old_scene_leaves_the_default_output_as_it_is(self):
        book = self.book()
        book.add("커버 녹음", COVER)  # names no 앱 소리 출력
        d = desk()
        d.default = self.JBL
        self.assertEqual(book.recall(d, "커버 녹음"), "")
        self.assertNotIn("default", [c[0] for c in d.calls])
        self.assertEqual(d.default, self.JBL)
        self.assertEqual(book.state(d), ("커버 녹음", True))
        # Changing it by hand is no change from that scene.
        d.make_default(self.PHONES)
        self.assertEqual((book.state(d), book.drift(d)), (("커버 녹음", True), []))
        self.assertEqual(scenes.would_change(d, COVER), [])

    def test_a_missing_device_is_left_out_and_set_once_it_is_back(self):
        book = self.book()
        session = replace_setup(SESSION, app_output=self.JBL)
        book.add("합창", session)
        d = FakeDesk(outputs=(self.PHONES, "CABLE Input(VB-Audio Virtual Cable)"))
        d.sync()
        d.default = self.PHONES
        self.assertEqual(book.recall(d, "합창"), "JBL Tour Pro 3 빼고 불러왔습니다.")
        self.assertNotIn("default", [c[0] for c in d.calls])
        self.assertEqual(d.default, self.PHONES)
        now = scenes.capture(d)
        self.assertEqual((now.voice, now.share), ("both", True))  # the rest came in
        self.assertEqual(book.state(d), ("합창", True))
        self.assertEqual(book.missing(d), [(self.JBL, False)])
        self.assertIn(("JBL Tour Pro 3이 없어 일부 빠짐", True), scenes.would_change(d, session))
        # Back: finished by itself, only 앱 소리 출력 left to set.
        d.app.outputs.append((2, self.JBL))
        self.assertEqual(book.missing(d), [(self.JBL, True)])
        d.calls.clear()
        done = book.finish(d)
        self.assertEqual(done.text, "JBL Tour Pro 3이 연결되어 ‘합창’을 마저 불러왔습니다.")
        self.assertEqual(d.calls, [("default", self.JBL)])
        self.assertEqual((scenes.capture(d), book.partial), (session, None))
        # My device and 앱 소리 출력 on one missing device: named once.
        both = replace_setup(COVER, local=self.JBL, mirror="", app_output=self.JBL)
        book.add("JBL", both)
        d = FakeDesk(outputs=(self.PHONES, "CABLE Input(VB-Audio Virtual Cable)"))
        d.sync()
        d.default = self.PHONES
        self.assertEqual(book.recall(d, "JBL"), "JBL Tour Pro 3 빼고 불러왔습니다.")
        self.assertEqual(book.partial.gone, (self.JBL,))
        # Windows makes the headphones its default output as they connect: that is no change
        # by hand, and the rest still comes in by itself.
        d.app.outputs.append((2, self.JBL))
        d.default = self.JBL
        self.assertEqual((book.state(d), book.drift(d)), (("JBL", True), []))
        self.assertEqual(book.missing(d), [(self.JBL, True)])
        d.calls.clear()
        self.assertIsNotNone(book.finish(d))
        self.assertEqual(d.calls, [("local", self.JBL), ("edge", "local")])  # no default call
        self.assertEqual((scenes.capture(d), book.partial), (both, None))
        # Another default chosen by hand while it waits is a change by hand.
        d = FakeDesk(outputs=(self.PHONES, "CABLE Input(VB-Audio Virtual Cable)"))
        d.sync()
        d.default = self.PHONES
        book.recall(d, "JBL")
        d.app.outputs.append((2, "AirPods Pro"))
        d.make_default("AirPods Pro")
        self.assertEqual(book.state(d), ("JBL", False))
        self.assertEqual(book.drift(d), ["앱 소리: 장면은 헤드폰(MiniFuse 1), 지금 AirPods Pro"])

    def test_a_default_that_does_not_change_is_named(self):
        d = desk()
        d.default = self.PHONES
        d.make_default = lambda name: d.calls.append(("default", "failed"))  # its alert says why
        outcome = scenes.recall(d, replace_setup(COVER, app_output=self.JBL))
        self.assertEqual(outcome.failed, ("app_output",))
        text = scenes.recalled_text(outcome)
        self.assertEqual(text, "앱 소리 출력을 바꾸지 못하고 나머지를 불러왔습니다.")
        self.assertEqual(text.brief[0], "앱 소리 출력만 못 바꿨습니다.")

    def test_taken_back_to_the_default_output_before(self):
        book = self.book()
        book.add("합창", replace_setup(SESSION, app_output=self.JBL))
        d = desk()
        d.default = self.PHONES
        start = scenes.capture(d)
        book.active = ""
        book.recall(d, "합창")
        self.assertEqual((d.default, book.undoable(d)), (self.JBL, "합창"))
        d.calls.clear()
        self.assertEqual(book.take_back(d), "")
        self.assertEqual((scenes.capture(d), d.default), (start, self.PHONES))
        self.assertIn(("default", self.PHONES), d.calls)
        # A recall that changed only 앱 소리 출력 can be taken back too.
        book.add("앱만", replace_setup(start, app_output=self.JBL))
        book.recall(d, "앱만")
        self.assertEqual(book.undoable(d), "앱만")
        book.take_back(d)
        self.assertEqual(d.default, self.PHONES)
        # Changed by hand after a recall: nothing to take back.
        book.recall(d, "앱만")
        d.make_default(self.PHONES)
        self.assertEqual(book.undoable(d), "")

    def test_changed_by_hand_and_what_a_scene_would_change(self):
        book = self.book()
        d = desk()
        d.default = self.JBL
        scenes.recall(d, SESSION)
        book.add("합창", scenes.capture(d))
        self.assertEqual(book.scene("합창").setup.app_output, self.JBL)
        d.make_default(self.PHONES)
        self.assertEqual(book.state(d), ("합창", False))
        self.assertEqual(book.drift(d), ["앱 소리: 장면은 JBL Tour Pro 3, 지금 헤드폰(MiniFuse 1)"])
        # Going back would set it: said in the owner's words, after what my voice does.
        self.assertEqual(scenes.would_change(d, book.scene("합창").setup), [("앱 소리: JBL Tour Pro 3", False)])
        rows = scenes.would_change(d, replace_setup(COVER, app_output=self.JBL), receivers=["Teams"])
        words = [w for w, _ in rows]
        self.assertEqual(rows[0], ("Teams로 가는 목소리 꺼짐", True))
        self.assertLess(words.index("동시 듣기 JBL Tour Pro 3으로"), words.index("앱 소리: JBL Tour Pro 3"))
        self.assertLess(words.index("앱 소리: JBL Tour Pro 3"), words.index("녹음할 오디오: 없음"))
        # Put back by hand: the scene again.
        d.make_default(self.JBL)
        self.assertEqual((book.state(d), book.drift(d)), (("합창", True), []))


try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
except ImportError:  # pragma: no cover - the Windows venv has PySide6
    QApplication = None


@unittest.skipUnless(sys.platform == "win32", "the console needs Windows")
@unittest.skipIf(QApplication is None, "PySide6 required")
class ConsoleSceneTests(unittest.TestCase):
    def setUp(self):
        from audio_tower.qtui import kit, theme

        self.qt = QApplication.instance() or QApplication([])
        theme.apply(self.qt)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        folder = Path(self.folder.name)
        self.asked = []
        for item in (
            patch("audio_tower.platforms.windows.desktop.desktop_folder", return_value=folder),
            patch("audio_tower.platforms.windows.desktop.settings_file",
                  side_effect=lambda name: folder / name),
            patch("audio_tower.qtui.dialogs.notice"),
            patch("audio_tower.qtui.dialogs.ask", side_effect=lambda *a, **k: self.asked.append(a) or True),
        ):
            item.start()
            self.addCleanup(item.stop)
        self.root = kit.Root()
        self.addCleanup(self.root.destroy)

    def pump(self, seconds=0.05):
        end = time.monotonic() + seconds
        while True:
            self.qt.processEvents()
            if time.monotonic() >= end:
                return
            time.sleep(0.005)

    def dispose(self, sheet):
        # A top-level sheet left alive past QApplication crashes the interpreter's exit.
        sheet.hide()
        sheet.deleteLater()
        self.pump()

    def start(self):
        from test_recorder import FakeAudio

        from audio_tower.ui import controller

        app = controller.RecorderApp(self.root, FakeAudio())
        self.addCleanup(app.shutdown)
        deadline = time.monotonic() + 5
        while app.state != "idle" and time.monotonic() < deadline:
            self.pump()
        return app, app.console

    def save(self, desk, name):
        sheet = desk.save_scene()
        sheet.field.setText(name)
        ok = sheet.done_button.isEnabled()
        if ok:
            sheet.done_button.click()
        problem = sheet.problem.text()
        self.dispose(sheet)
        return ok, problem

    def texts(self, menu):
        return [a.text() for a in menu.actions() if not a.isSeparator()]

    def test_menu_sheet_shortcuts_and_the_active_scene(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        app, desk = self.start()
        # Empty: the menu says so and offers to save the state now.
        self.assertEqual(self.texts(desk.fill_scene_menu()), ["저장된 장면 없음", "현재 상태를 장면으로 저장…"])
        self.assertEqual(desk.scene_button.words(), "장면")
        self.assertIn(desk.scene_button, desk.toolbar.findChildren(type(desk.scene_button)))
        width = desk.scene_button.width()
        # The name sheet: an empty name waits, a duplicate says why, a long one is cut.
        sheet = desk.save_scene()
        self.assertFalse(sheet.done_button.isEnabled())
        self.assertEqual(sheet.problem.text(), "")
        self.assertIn("튠은 저장하지 않으며", "".join(w.text() for w in sheet.findChildren(type(sheet.problem))))
        sheet.field.setText("가" * 30)
        self.assertEqual(sheet.field.text(), "가" * 20)
        self.dispose(sheet)
        self.assertEqual(self.save(desk, "합창"), (True, ""))
        self.assertEqual(desk.scene_button.words(), "합창")
        self.assertEqual(self.save(desk, "  합창 "), (False, "같은 이름의 장면이 있습니다. 다른 이름을 쓰세요."))
        for name in ("커버 녹음", "셋", "넷", "아주 긴 이름의 다섯 번째 장면이에요 정말로"):
            self.assertEqual(self.save(desk, name)[0], True)
        self.assertEqual(desk.scenes.names()[-1], "아주 긴 이름의 다섯 번째 장면이에요")  # 20 characters
        texts = self.texts(desk.fill_scene_menu())
        self.assertEqual(texts[:5], ["합창\tCtrl+Shift+1", "커버 녹음\tCtrl+Shift+2", "셋\tCtrl+Shift+3",
                                     "넷\tCtrl+Shift+4", "아주 긴 이름의 다섯 번째 장면이에요"])
        self.assertEqual(texts[5:], ["현재 상태를 장면으로 저장…", "현재 상태로 덮어쓰기", "이름 바꾸기",
                                     "삭제", "단축키 바꾸기…"])
        checked = [a.text() for a in desk.scene_menu.actions() if a.isChecked()]
        self.assertEqual(checked, ["아주 긴 이름의 다섯 번째 장면이에요"])
        self.assertEqual(desk.scene_button.width(), width)  # one width whatever it says
        # 녹화 소리 changed by hand: the button says the setup left the scene, and what.
        desk.set_record(("all", "raw", "same"))
        desk.render()
        self.assertTrue(desk.scene_button.changed)
        self.assertTrue(desk.scene_button.words().endswith("에서 바뀜"))
        self.assertIn("녹음할 오디오: 장면은 선택한 앱만, 지금 모두", desk.scene_button.toolTip())
        # The menu puts going back and overwriting first; each scene row says what it would
        # change now (the active one: what changed by hand).
        texts = self.texts(desk.fill_scene_menu())
        last = "아주 긴 이름의 다섯 번째 장면이에요"
        self.assertEqual(texts[:2], [f"‘{last}’로 돌아가기", f"현재 상태로 ‘{last}’ 덮어쓰기"])
        back = desk.scene_menu.actions()[0]
        self.assertIn("녹음할 오디오: 선택한 앱만", back.toolTip())
        row = next(a for a in desk.scene_menu.actions() if a.text() == last)
        self.assertEqual(row.toolTip(), back.toolTip())
        # It would do just what going back does: its line says so instead of the list again.
        self.assertEqual(row.defaultWidget().line(), "돌아가기와 같음")
        self.assertEqual(row.defaultWidget().accessibleDescription(), back.toolTip())
        back.trigger()
        self.assertEqual(desk.scene_button.words(), last)
        self.assertIn("지금과 같아", next(a for a in desk.fill_scene_menu().actions()
                                       if a.text() == last).toolTip())
        desk.set_record(("all", "raw", "same"))
        desk.render()
        # Ctrl+Shift+2 (and the symbol Shift makes of 2) recall by slot, as clicking would.
        QTest.keyClick(self.root, Qt.Key.Key_2,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        self.pump()
        self.assertEqual(desk.scenes.active, "커버 녹음")
        self.assertEqual(desk.record_picks(), model.RECORD_DEFAULT)
        self.assertEqual(desk.scene_button.words(), "커버 녹음")
        QTest.keyClick(self.root, Qt.Key.Key_Exclam,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        self.pump()
        self.assertEqual(desk.scenes.active, "합창")
        # The tune never moves with a scene.
        app.autotune_version, app.autotune_key = 5, (4, True)
        QTest.keyClick(self.root, Qt.Key.Key_2,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        self.pump()
        self.assertEqual((app.autotune_version, app.autotune_key), (5, (4, True)))
        # 녹화 소리's page, built later, shows the picks the scene made.
        desk.scene_key(1)
        desk.set_record(("all", "cable", "browser"))
        desk.show_video()
        self.assertEqual((desk.video.mode.current(), desk.video.mic.current(), desk.video.chat.current()),
                         (1, 1, 3))
        desk.scene_key(2)
        self.assertEqual(desk.record_picks(), model.RECORD_DEFAULT)
        self.assertEqual(desk.video.mode.current(), 0)
        # A deleted scene leaves its slot empty: the menu keeps the number, the key says so,
        # and the scene with no number does not take it.
        desk.delete_scene("셋")
        desk.clear_scene_undo()
        texts = [t for t in self.texts(desk.fill_scene_menu()) if not t.endswith("되돌리기")]
        self.assertEqual(texts[:5], ["합창\tCtrl+Shift+1", "커버 녹음\tCtrl+Shift+2",
                                     "비어 있음\tCtrl+Shift+3", "넷\tCtrl+Shift+4", last])
        empty = next(a for a in desk.scene_menu.actions() if a.text().startswith("비어 있음"))
        self.assertFalse(empty.isEnabled())
        desk.scene_key(3)
        self.assertEqual(desk.toolbar.note.full(), "Ctrl+Shift+3에 저장된 장면이 없습니다.")
        desk.scene_key(4)
        self.assertEqual(desk.scenes.active, "넷")
        # The save sheet names the slot a new scene takes: the empty one.
        sheet = desk.save_scene()
        self.assertIn("Ctrl+Shift+3", [w.text() for w in sheet.findChildren(type(sheet.problem))])
        self.dispose(sheet)
        self.save(desk, "셋 다시")
        self.assertEqual(desk.scenes.in_slot(3), "셋 다시")
        # All four taken: the sheet says a new one gets no number, and where to give it one.
        sheet = desk.save_scene()
        self.assertTrue(any(w.text().startswith("없음 (네 번호가 모두 쓰이고 있습니다")
                            for w in sheet.findChildren(type(sheet.problem))))
        self.dispose(sheet)
        # Trailing empty slots are not listed: nothing comes after them.
        for name in ("넷", last, "셋 다시"):
            desk.scenes.delete(name)
        self.assertEqual(self.texts(desk.fill_scene_menu())[:2],
                         ["합창\tCtrl+Shift+1", "커버 녹음\tCtrl+Shift+2"])
        self.assertFalse(any(t.startswith("비어 있음") for t in self.texts(desk.scene_menu)))
        # During a take a scene is refused, and the menu says why.
        app.state = "recording"
        desk.scene_key(1)
        self.assertEqual(desk.toolbar.note.full(), "녹음 중이라 ‘합창’을 불러오지 않았습니다.")
        actions = desk.fill_scene_menu().actions()
        self.assertEqual(actions[0].text(), "녹음 중이라 장면을 불러올 수 없습니다")
        self.assertFalse(any(a.isEnabled() for a in actions if "\t" in a.text()))
        app.state = "idle"
        # Rename through the menu's own list.
        rename = next(a for a in desk.fill_scene_menu().actions() if a.text() == "이름 바꾸기").menu()
        self.assertEqual([a.text() for a in rename.actions()], ["합창…", "커버 녹음…"])
        rename.actions()[0].trigger()
        sheet = next(s for s in desk.root.findChildren(type(sheet)) if s.isVisible())
        self.assertEqual(sheet.field.text(), "합창")
        sheet.field.setText("합창 밤")
        sheet.done_button.click()
        self.dispose(sheet)
        self.assertEqual(desk.scenes.names(), ["합창 밤", "커버 녹음"])
        self.assertEqual(desk.scenes.in_slot(1), "합창 밤")  # a new name keeps its number
        # The F1 sheet lists the keys, and the file keeps the scenes for the next run.
        rows = [key for group in app.shortcut_rows() for key, _ in group]
        self.assertIn("Ctrl+Shift+1~4", rows)
        self.assertIn("장면", rows)
        stored = json.loads(app.config.read_text(encoding="utf-8"))["scenes"]
        self.assertEqual([(s["name"], s["slot"]) for s in stored], [("합창 밤", 1), ("커버 녹음", 2)])
        self.assertEqual(self.asked, [])  # nothing asked a question

    def test_delete_and_overwrite_at_once_with_undo_beside_the_notice(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from audio_tower.qtui import kit

        app, desk = self.start()
        for name in ("합창", "커버 녹음", "셋"):
            self.save(desk, name)
        undo = desk.scene_undo
        self.assertTrue(undo.isHidden())
        before = desk.scene_button.geometry()
        kept = desk.scenes.scene("커버 녹음")
        # 삭제 from the menu: no question, gone at once, 되돌리기 beside its notice.
        delete = next(a for a in desk.fill_scene_menu().actions() if a.text() == "삭제").menu()
        delete.actions()[1].trigger()
        self.assertEqual(self.asked, [])
        self.assertEqual(desk.scenes.names(), ["합창", "셋"])
        self.assertFalse(undo.isHidden())
        self.assertEqual(desk.toolbar.note.full(), "‘커버 녹음’을 삭제했습니다.")
        self.assertIn(undo, desk.toolbar.findChildren(type(undo)))
        self.assertEqual(desk.scene_button.geometry().right(), before.right())  # the controls stay
        # A notice timer running out does not take the offer's words away.
        desk.say("")
        self.assertEqual(desk.toolbar.note.full(), "‘커버 녹음’을 삭제했습니다.")
        undo.click()
        self.assertEqual(desk.scenes.scene("커버 녹음"), kept)  # name, setup, slot
        self.assertEqual(desk.scenes.in_slot(2), "커버 녹음")
        self.assertTrue(undo.isHidden())
        self.assertEqual(desk.toolbar.note.full(), "‘커버 녹음’ 삭제를 되돌렸습니다.")
        stored = json.loads(app.config.read_text(encoding="utf-8"))["scenes"]
        self.assertEqual([(s["name"], s["slot"]) for s in stored], [("합창", 1), ("커버 녹음", 2), ("셋", 3)])
        # 덮어쓰기 at once too; 되돌리기 puts the old setup back.
        old = desk.scenes.scene("합창")
        desk.set_record(("all", "raw", "same"))
        desk.render()
        over = next(a for a in desk.fill_scene_menu().actions() if a.text() == "현재 상태로 덮어쓰기").menu()
        over.actions()[0].trigger()
        self.assertEqual(self.asked, [])
        self.assertEqual(desk.scenes.scene("합창").setup.record, ("all", "raw", "same"))
        self.assertEqual(desk.toolbar.note.full(), "‘합창’을 현재 상태로 덮어썼습니다.")
        self.assertFalse(undo.isHidden())
        # From the keyboard: the keyboard is on 되돌리기, and Space takes it back.
        undo.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(undo, Qt.Key.Key_Space)
        self.pump()
        self.assertEqual(desk.scenes.scene("합창"), old)
        # Chosen from the keyboard (the 장면 button had the keyboard's ring), the keyboard
        # follows to 되돌리기; the offer lasts UNDO_MS, then 되돌리기 and its notice go
        # together and the keyboard comes back to 장면.
        with patch("audio_tower.qtui.console.key_focus", return_value=True), \
                patch.object(undo, "setFocus") as focused:
            desk.delete_scene("셋")
        focused.assert_called_once_with(Qt.FocusReason.TabFocusReason)
        self.assertEqual(desk.root._timers[desk.scene_undo_id].interval(), kit.UNDO_MS)
        with patch.object(undo, "hasFocus", return_value=True), \
                patch.object(desk.scene_button, "setFocus") as back:
            desk.root._timers[desk.scene_undo_id].timeout.emit()
        back.assert_called_once_with(Qt.FocusReason.TabFocusReason)
        self.assertTrue(undo.isHidden())
        self.assertEqual(desk.toolbar.note.full(), "")
        self.assertIsNone(desk.scenes.removed)
        self.assertIsNone(desk.scenes.scene("셋"))
        # Another notice ends an offer (its words would not say what 되돌리기 undoes).
        desk.delete_scene("합창")
        desk.scene_key(4)
        self.assertTrue(undo.isHidden())
        self.assertEqual(desk.toolbar.note.full(), "Ctrl+Shift+4에 저장된 장면이 없습니다.")

    def test_the_slot_sheet_moves_scenes_between_numbers(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from audio_tower.qtui.console import Sheet

        app, desk = self.start()
        for name in ("합창", "커버 녹음", "셋", "넷", "다섯"):
            self.save(desk, name)
        desk.scenes.delete("셋")
        desk.scene_key(2)
        order = next(a for a in desk.fill_scene_menu().actions() if a.text() == "단축키 바꾸기…")
        order.trigger()
        sheet = next(s for s in desk.root.findChildren(Sheet) if s.isVisible())
        rows = sheet.list
        self.assertEqual(rows.arrangement(), (["합창", "커버 녹음", None, "넷"], ["다섯"]))
        self.assertEqual(rows.currentItem().text(), "커버 녹음")  # the active scene is chosen
        # Up and Down walk the scenes only; Alt+Down trades with the empty slot under it.
        QTest.keyClick(rows, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
        self.assertEqual(rows.arrangement(), (["합창", None, "커버 녹음", "넷"], ["다섯"]))
        sheet.down_button.click()  # onto 넷's slot: 넷 takes slot 3
        self.assertEqual(rows.arrangement(), (["합창", None, "넷", "커버 녹음"], ["다섯"]))
        sheet.down_button.click()  # past slot 4: no number; 다섯 takes 4
        self.assertEqual(rows.arrangement(), (["합창", None, "넷", "다섯"], ["커버 녹음"]))
        self.assertFalse(sheet.down_button.isEnabled())  # the last place
        self.assertTrue(sheet.up_button.isEnabled())
        # A drag onto the empty slot takes it; onto the heading loses the number.
        rows.drop(rows.row(rows.findItems("커버 녹음", Qt.MatchFlag.MatchExactly)[0]), 1)
        self.assertEqual(rows.arrangement(), (["합창", "커버 녹음", "넷", "다섯"], []))
        rows.drop(0, 4)
        self.assertEqual(rows.arrangement(), ([None, "커버 녹음", "넷", "다섯"], ["합창"]))
        rows.drop(rows.count() - 1, 3)  # 합창 onto 다섯: they trade places
        self.assertEqual(rows.arrangement(), ([None, "커버 녹음", "넷", "합창"], ["다섯"]))
        texts = [rows.item(r).text() for r in range(rows.count())]
        self.assertEqual(texts, ["비어 있음", "커버 녹음", "넷", "합창", "", "다섯"])
        sheet.reject()  # 취소 keeps the slots
        self.dispose(sheet)
        self.assertEqual(desk.scenes.in_slot(1), "합창")
        desk.order_scenes()
        sheet = next(s for s in desk.root.findChildren(Sheet) if s.isVisible())
        sheet.list.drop(0, 2)  # 합창 onto the empty slot 3
        sheet.done_button.click()
        self.dispose(sheet)
        self.assertEqual([(s.name, s.slot) for s in desk.scenes.scenes],
                         [("커버 녹음", 2), ("합창", 3), ("넷", 4), ("다섯", 0)])
        desk.scene_key(3)
        self.assertEqual(desk.scenes.active, "합창")
        stored = json.loads(app.config.read_text(encoding="utf-8"))["scenes"]
        self.assertEqual([(s["name"], s["slot"]) for s in stored],
                         [("커버 녹음", 2), ("합창", 3), ("넷", 4), ("다섯", 0)])

    def test_take_back_from_the_top_of_the_menu(self):
        app, desk = self.start()
        for name in ("합창", "커버 녹음"):
            self.save(desk, name)
        desk.set_record(("all", "raw", "same"))
        desk.render()
        desk.scene_key(1)
        self.assertEqual(desk.record_picks(), model.RECORD_DEFAULT)
        first = desk.fill_scene_menu().actions()[0]
        self.assertEqual(first.text(), "‘합창’ 불러오기 전으로 되돌리기")
        self.assertIn("녹화 소리: 모두", first.toolTip())
        first.trigger()
        self.assertEqual(desk.record_picks(), ("all", "raw", "same"))
        self.assertEqual(desk.scene_button.words(), "커버 녹음에서 바뀜")  # the scene active before
        self.assertNotIn("되돌리기", self.texts(desk.fill_scene_menu())[0])

    def test_a_keyboard_recall_offers_undo_with_the_keyboard_on_it(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from audio_tower.qtui import kit

        app, desk = self.start()
        for name in ("합창", "커버 녹음"):
            self.save(desk, name)
        desk.scenes.overwrite("합창", replace_setup(desk.scenes.scene("합창").setup,
                                                  record=("all", "raw", "same")))
        desk.clear_scene_undo()
        desk.scenes.active = "커버 녹음"  # the app is in it (saved last, as it is now)
        self.root.resize(1280, 760)
        self.root.show()
        self.addCleanup(self.root.hide)
        self.pump(.1)
        undo, button = desk.scene_undo, desk.scene_button
        place = button.geometry()
        # The keyboard was on the help button (from Tab) when Ctrl+Shift+1 was pressed.
        desk.keys_button.setFocus(Qt.FocusReason.TabFocusReason)
        self.assertIs(QApplication.focusWidget(), desk.keys_button)
        QTest.keyClick(self.root, Qt.Key.Key_1,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        self.pump()
        self.assertEqual(desk.record_picks(), ("all", "raw", "same"))
        # It says what it did, 되돌리기 stands beside it for UNDO_MS, and the keyboard is
        # on it with the ring; the controls right of it never move.
        self.assertEqual(desk.toolbar.note.full(), "‘합창’을 불러왔습니다.")
        self.assertFalse(undo.isHidden())
        self.assertIs(QApplication.focusWidget(), undo)
        self.assertTrue(kit.key_focus(undo))
        self.assertEqual(desk.root._timers[desk.scene_undo_id].interval(), kit.UNDO_MS)
        self.assertEqual(button.geometry(), place)
        # The menu keeps its take-back line too.
        self.assertEqual(desk.fill_scene_menu().actions()[0].text(), "‘합창’ 불러오기 전으로 되돌리기")
        # Space takes it back: the setup before, the scene active before, a notice that
        # says so, and the keyboard back where it was.
        QTest.keyClick(undo, Qt.Key.Key_Space)
        self.pump()
        self.assertEqual(desk.record_picks(), model.RECORD_DEFAULT)
        self.assertEqual(desk.scenes.active, "커버 녹음")
        self.assertTrue(undo.isHidden())
        self.assertEqual(desk.toolbar.note.full(), "‘합창’ 불러오기를 되돌렸습니다.")
        self.assertIs(QApplication.focusWidget(), desk.keys_button)
        self.assertTrue(kit.key_focus(desk.keys_button))
        self.assertNotIn("되돌리기", self.texts(desk.fill_scene_menu())[0])
        # Enter takes it back as well.
        desk.scene_key(1)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
        self.pump()
        self.assertEqual(desk.record_picks(), model.RECORD_DEFAULT)
        # A change by hand ends the offer (it would no longer take back the recall alone).
        desk.scene_key(1)
        self.assertFalse(undo.isHidden())
        desk.set_record(("game", "off", "unknown"))
        desk.render()
        self.assertTrue(undo.isHidden())
        self.assertEqual(desk.toolbar.note.full(), "")
        # Running out: 되돌리기 and its notice go together, the keyboard goes back, and the
        # menu's line stays until something changes.
        desk.scene_key(2)
        desk.scene_key(1)
        self.assertFalse(undo.isHidden())
        desk.root._timers[desk.scene_undo_id].timeout.emit()
        self.assertTrue(undo.isHidden())
        self.assertEqual(desk.toolbar.note.full(), "")
        self.assertEqual(desk.fill_scene_menu().actions()[0].text(), "‘합창’ 불러오기 전으로 되돌리기")
        # A recall that changes nothing, an empty slot and a refusal offer nothing.
        desk.scene_key(1)
        self.assertTrue(undo.isHidden())
        desk.scene_key(3)
        self.assertTrue(undo.isHidden())
        self.assertEqual(desk.toolbar.note.full(), "Ctrl+Shift+3에 저장된 장면이 없습니다.")
        app.state = "recording"
        desk.scene_key(2)
        self.assertTrue(undo.isHidden())
        app.state = "idle"
        # From the menu, a full load still has no sentence and no 되돌리기 beside it.
        desk.say("")
        desk.recall_scene("커버 녹음")
        self.assertTrue(undo.isHidden())
        self.assertEqual(desk.toolbar.note.full(), "")

    def test_the_scene_button_shows_its_key_in_a_slot_of_its_own(self):
        app, desk = self.start()
        button = desk.scene_button
        width = button.width()
        self.assertEqual(button.key, "")
        for name in ("합창", "커버 녹음", "셋", "넷", "다섯 번째"):
            self.save(desk, name)
            desk.render()
            self.assertEqual(button.width(), width)  # the key's slot is always kept
        self.assertEqual(button.key, "")  # past slot 4: no key, nothing shown
        self.assertEqual(button.accessibleDescription(), "다섯 번째")
        desk.scene_key(2)
        desk.render()
        self.assertEqual(button.key, "Ctrl+Shift+2")
        self.assertEqual(button.toolTip(), "장면: 커버 녹음 (Ctrl+Shift+2)")
        self.assertEqual(button.accessibleDescription(), "커버 녹음, Ctrl+Shift+2")
        button.grab()  # paints the key without raising
        desk.set_record(("all", "raw", "same"))
        desk.render()
        self.assertTrue(button.changed)
        self.assertEqual(button.key, "Ctrl+Shift+2")  # the key still goes back to it
        self.assertEqual(button.width(), width)

    def test_a_partial_recall_reads_as_one_on_the_button_and_finishes_by_itself(self):
        app, desk = self.start()
        self.save(desk, "커버 녹음")
        book = desk.scenes
        # A scene whose 녹화 소리 differs and whose device is not connected (saved elsewhere).
        book.overwrite("커버 녹음", replace_setup(book.scenes[0].setup, local="JBL Tour Pro 3",
                                               record=("all", "raw", "same")))
        desk.clear_scene_undo()
        desk.scene_key(1)
        self.assertIn("JBL Tour Pro 3", desk.toolbar.note.full())
        desk.render()
        button = desk.scene_button
        self.assertEqual(button.words(), "커버 녹음, 일부 빠짐")
        self.assertFalse(button.changed)
        self.assertIn("JBL Tour Pro 3이 연결되어 있지 않습니다", button.toolTip())
        checked = [a.text() for a in desk.fill_scene_menu().actions() if a.isChecked()]
        self.assertEqual(checked, ["커버 녹음\tCtrl+Shift+1"])
        width = button.width()
        button.grab()  # paints the name and the yellow words without raising
        # The device comes back during a take: it waits, and the tooltip says so.
        app.outputs.append((len(app.outputs), "JBL Tour Pro 3"))
        app.state = "recording"
        desk.render()
        self.assertEqual(button.words(), "커버 녹음, 일부 빠짐")
        self.assertIn("녹음이 끝나면 마저 불러옵니다", button.toolTip())
        # The take ends: the rest comes in by itself, with a notice; the button is the name.
        app.state = "idle"
        with patch.object(desk, "mark_scene") as marked:
            desk.render()
        self.assertEqual(desk.toolbar.note.full(), "JBL Tour Pro 3이 연결되어 ‘커버 녹음’을 마저 불러왔습니다.")
        self.assertEqual(button.words(), "커버 녹음")
        self.assertIsNone(book.partial)
        marked.assert_called_once()  # the board marks what it changed, as for a load
        self.assertEqual(button.width(), width)
        # Changed by hand after a partial load: the device coming back changes nothing, and
        # the tooltip says it is back.
        book.overwrite("커버 녹음", replace_setup(book.scenes[0].setup, local="AirPods Pro"))
        desk.clear_scene_undo()
        desk.set_record(("game", "off", "unknown"))
        desk.scene_key(1)
        self.assertEqual(book.partial.gone, ("AirPods Pro",))
        desk.set_record(("none", "off", "unknown"))
        app.outputs.append((len(app.outputs), "AirPods Pro"))
        desk.render()
        self.assertEqual(button.words(), "커버 녹음에서 바뀜")
        self.assertEqual(desk.record_picks(), ("none", "off", "unknown"))
        self.assertIn("AirPods Pro가 다시 연결되었습니다", button.toolTip())

    def test_a_load_marks_what_it_changed_on_the_board(self):
        from audio_tower.qtui import kit, theme

        app, desk = self.start()
        self.save(desk, "합창")
        book = desk.scenes
        book.overwrite("합창", replace_setup(book.scenes[0].setup, record=("all", "raw", "same")))
        desk.clear_scene_undo()
        before, seen = capture_of(desk), desk.shown()
        picks = ("all", "raw", "same")
        meant = replace_setup(before, share=True, record=picks)
        # The board after the load: the share's switch on, the 녹화 part's picks changed.
        now = {**seen, (desk.chrome_card, None): ("", True), (desk.summary, 2): (picks, False)}
        marks = desk.scene_marks(before, meant, seen, now)
        self.assertEqual(marks, {(desk.chrome_card, None): theme.VIRTUAL, (desk.summary, 2): None})
        self.assertEqual(desk.scene_marks(before, before, seen, seen), {})
        # What the load set out to change but the board does not show (the share and my voice
        # could not start: their switches stay off) gets no mark; the notice names it.
        failed = replace_setup(before, share=True, voice="both", record=picks)
        marks = desk.scene_marks(before, failed, seen, {**seen, (desk.summary, 2): (picks, False)})
        self.assertEqual(marks, {(desk.summary, 2): None})
        # A 듣는 장치 row with no switch (출력 장치 없음) is never marked as heard.
        row = desk.output_card.rows[0]
        row.show_switch(False)
        desk.local.setChecked(True)
        self.assertFalse(desk.shown()[(desk.output_card, 0)][1])
        row.show_switch(True)
        desk.render()
        # Without animation effects: the marks hold steady, then go at once; the frame clock
        # never runs for them.
        with patch.object(theme, "motion", return_value=False):
            desk.scene_key(1)
        self.assertEqual(desk.summary.flashes, {2: (None, 1.0)})
        self.assertFalse(desk.marks.motion.isActive())
        self.assertTrue(desk.marks.timer.isActive())
        self.assertEqual(desk.marks.timer.interval(), kit.Marks.STEADY_MS)
        desk.marks.timer.timeout.emit()
        self.assertEqual(desk.summary.flashes, {})
        # Loaded on another page: the marks wait for 소리 길, a few seconds at most.
        desk.take_back_scene()
        desk.show_studio()
        desk.scene_key(1)
        self.assertFalse(desk.marks.active())
        self.assertIsNotNone(desk.pending_marks)
        with patch.object(theme, "motion", return_value=False):
            desk.show_map()
        self.assertTrue(desk.marks.active())
        desk.marks.clear()
        desk.take_back_scene()
        desk.show_studio()
        desk.scene_key(1)
        desk.pending_marks = (desk.pending_marks[0], time.monotonic() - 60)
        desk.show_map()
        self.assertFalse(desk.marks.active())  # too long ago: the board just shows it
        # With motion, on screen: they hold, then fade on the shared clock and stop it.
        self.root.resize(1280, 800)
        self.root.show()
        self.addCleanup(self.root.hide)
        self.pump(.2)
        desk.marks.page = desk.home
        with patch.object(theme, "motion", return_value=True):
            desk.marks.play({(desk.summary, 2): None})
            self.assertTrue(desk.marks.motion.isActive())
            desk.marks.began -= kit.Marks.HOLD_S + kit.Marks.FADE_S / 2
            desk.marks._step()
            strength = desk.summary.flashes[2][1]
            self.assertTrue(0 < strength < 1)
            desk.marks.began -= kit.Marks.FADE_S
            desk.marks._step()
        self.assertFalse(desk.marks.motion.isActive())
        self.assertEqual(desk.summary.flashes, {})


    def test_a_load_of_only_the_record_picks_marks_the_summary(self):
        """The real path, with 녹화 소리's page built (its popups hold the picks): a scene
        that differs only in 녹화 소리 marks the summary band's 녹화 part, loaded on 소리 길
        or on the 녹화 page."""
        from audio_tower.qtui import theme

        app, desk = self.start()
        desk.show_video()
        desk.show_map()
        self.assertIsNotNone(desk.video)
        self.save(desk, "녹화만")
        book = desk.scenes
        picks = ("all", "raw", "separate")
        self.assertNotEqual(desk.record_picks(), picks)
        book.overwrite("녹화만", replace_setup(book.scenes[0].setup, record=picks))
        desk.clear_scene_undo()
        desk.render()
        with patch.object(theme, "motion", return_value=False):
            desk.scene_key(1)
        self.assertEqual(desk.record_picks(), picks)
        self.assertEqual(desk.summary.flashes, {2: (None, 1.0)})
        desk.marks.timer.timeout.emit()
        desk.take_back_scene()
        self.assertNotEqual(desk.record_picks(), picks)
        desk.marks.clear()
        # Loaded on the 녹화 page itself: the mark waits for 소리 길.
        desk.show_video()
        desk.scene_key(1)
        self.assertIsNotNone(desk.pending_marks)
        with patch.object(theme, "motion", return_value=False):
            desk.show_map()
        self.assertEqual(desk.summary.flashes, {2: (None, 1.0)})


    def windows_list(self, desk, default):
        """Windows' own device list on the console, as the endpoint scan leaves it: two
        outputs (default the default output) and the microphone; set_default is recorded."""
        from audio_tower.platforms.windows.endpoints import Endpoint

        rows = [Endpoint("스피커(Realtek(R) Audio)", False, None, None, key="speakers",
                         description="스피커", hardware="Realtek(R) Audio"),
                Endpoint("JBL Tour Pro 3", False, None, None, key="jbl", description="헤드폰",
                         hardware="JBL Tour Pro 3"),
                Endpoint("마이크(Test microphone)", True, None, None, key="mic")]
        for row in rows:
            row.default = row.name == default
        desk.endpoints = SimpleNamespace(items={r.key: r for r in rows}, refresh=lambda: None,
                                         sample=lambda: None, close=lambda: None)
        made = []
        item = patch.object(desk.services, "set_default", side_effect=made.append)
        item.start()
        self.addCleanup(item.stop)
        return made

    def test_a_scene_sets_app_output_and_marks_its_card(self):
        from audio_tower.qtui import theme

        speakers, jbl = "스피커(Realtek(R) Audio)", "JBL Tour Pro 3"
        app, desk = self.start()
        made = self.windows_list(desk, speakers)
        desk.render()
        self.assertEqual(desk.default_output.get(), speakers)
        self.save(desk, "합창")
        book = desk.scenes
        self.assertEqual(book.scene("합창").setup.app_output, speakers)  # saved with it
        self.save(desk, "밤")
        here = book.scene("밤").setup
        book.overwrite("밤", replace_setup(here, app_output=jbl, record=("all", "off", "unknown")))
        self.save(desk, "없는")
        book.overwrite("없는", replace_setup(here, local="AirPods Pro", app_output=jbl))
        desk.clear_scene_undo()
        book.active = "합창"
        desk.render()
        # The menu: 앱 소리 in the owner's words before the 녹화 소리 picks; a missing
        # device, in yellow, still leads.
        menu = desk.fill_scene_menu()
        lines = {a.text(): a.defaultWidget().line() for a in menu.actions()
                 if a.text().split("\t")[0] in ("밤", "없는")}
        self.assertEqual(lines["밤\tCtrl+Shift+2"], "앱 소리: JBL Tour Pro 3 외 1개")
        self.assertEqual(lines["없는\tCtrl+Shift+3"], "AirPods Pro가 없어 일부 빠짐 외 1개")
        night = next(a for a in menu.actions() if a.text() == "밤\tCtrl+Shift+2")
        self.assertIn("앱 소리: JBL Tour Pro 3", night.toolTip().splitlines())
        # The load: Windows' default output through the popup's own call, the card marked in
        # the apps' blue, with the 녹화 part; the switch of 튠 → 기본 출력 is over.
        desk.voice_home, desk.voice_home_undo = "Old phones", ""
        with patch.object(theme, "motion", return_value=False):
            desk.scene_key(2)
        self.assertEqual((made, desk.windows_default()), (["jbl"], jbl))
        self.assertEqual(desk.default_output.get(), jbl)
        self.assertEqual(desk.windows_card.flashes, {None: (theme.CHROME, 1.0)})
        self.assertEqual(desk.summary.flashes, {2: (None, 1.0)})
        self.assertEqual(desk.voice_home, "")
        desk.marks.timer.timeout.emit()
        # Changed by hand: the button says so and its tooltip names it.
        desk.default_output.set(speakers)
        desk.make_default()
        desk.render()
        self.assertEqual(desk.scene_button.words(), "밤에서 바뀜")
        self.assertIn("앱 소리: 장면은 JBL Tour Pro 3", desk.scene_button.toolTip())
        desk.default_output.set(jbl)
        desk.make_default()
        desk.render()
        self.assertEqual(desk.scene_button.words(), "밤")
        # 되돌리기 after a key: the default output before, marked the same way.
        made.clear()
        book.overwrite("밤", replace_setup(book.scene("밤").setup, app_output=speakers))
        desk.clear_scene_undo()
        with patch.object(theme, "motion", return_value=False):
            desk.scene_key(2)
        self.assertEqual(made, ["speakers"])
        desk.marks.timer.timeout.emit()
        with patch.object(theme, "motion", return_value=False):
            desk.undo_scene()
        self.assertEqual((made, desk.windows_default()), (["speakers", "jbl"], jbl))
        self.assertEqual(desk.windows_card.flashes, {None: (theme.CHROME, 1.0)})
        desk.marks.timer.timeout.emit()
        # A load that leaves 앱 소리 출력 as it is never marks its card.
        book.overwrite("합창", replace_setup(book.scene("합창").setup, app_output="",
                                           record=("none", "raw", "same")))
        desk.clear_scene_undo()
        made.clear()
        with patch.object(theme, "motion", return_value=False):
            desk.scene_key(1)
        self.assertEqual((made, desk.windows_card.flashes), ([], {}))
        self.assertEqual(desk.summary.flashes, {2: (None, 1.0)})

    def test_every_scene_notice_shows_its_point_at_1280(self):
        """At 1280 the notice has about 260 px (less beside 되돌리기): each scene notice
        shows whole or as one of its short forms, never cut with …; the whole is the
        tooltip and what a screen reader hears."""
        from audio_tower.ui import scenes as ui_scenes

        app, desk = self.start()
        self.root.resize(1280, 760)
        self.root.show()
        self.addCleanup(self.root.hide)
        long = "아주 긴 이름의 다섯 번째 장면이에요"
        outcomes = [ui_scenes.Outcome(failed=("voice",)), ui_scenes.Outcome(failed=("share", "record")),
                    ui_scenes.Outcome(failed=("mic", "voice", "local", "share")),
                    ui_scenes.Outcome(failed=("app_output",)),
                    ui_scenes.Outcome(failed=("app_output", "share")),
                    ui_scenes.Outcome(gone=("JBL Tour Pro 3",)), ui_scenes.Outcome(keyfind=True)]
        texts = [ui_scenes.recalled_text(o, done) for o in outcomes
                 for done in ("불러왔습니다", "되돌렸습니다")]
        texts += [ui_scenes.UNSAVED, ui_scenes.KEYFIND_STOPPED,
                  ui_scenes.Notice(f"JBL Tour Pro 3이 연결되어 ‘{long}’를 마저 불러왔습니다.",
                                   f"‘{long}’를 마저 불러왔습니다.", "장면을 마저 불러왔습니다.")]
        note = desk.toolbar.note
        for page in (desk.show_map, desk.show_video, desk.show_studio):
            page()
            for text in texts:
                for undo in (False, True):
                    if undo:
                        desk.offer_scene_undo(text)
                    else:
                        desk.say(text)
                    self.pump(0.02)
                    shown = note.text()
                    with self.subTest(page=page.__name__, text=text, undo=undo):
                        self.assertNotIn("…", shown)
                        self.assertIn(shown, (text, *text.brief))
                        if shown != text:
                            self.assertEqual(note.toolTip(), text)
                        self.assertEqual(note.accessibleDescription(), text)
                    desk.clear_scene_undo()
                    desk.say("")
        # Each of the console's own: a long name gives way to 장면.
        for name in ("합창", long):
            self.save(desk, name)
        desk.show_map()
        desk.delete_scene(long)
        self.pump(0.02)
        self.assertEqual(note.full(), f"‘{long}’를 삭제했습니다.")
        self.assertEqual(note.text(), "장면을 삭제했습니다.")
        desk.restore_scene()
        self.pump(0.02)
        self.assertNotIn("…", note.text())
        desk.overwrite_scene(long)
        self.pump(0.02)
        self.assertNotIn("…", note.text())


def capture_of(desk):
    return scenes.capture(desk)


def replace_setup(setup, **parts):
    from dataclasses import replace

    return replace(setup, **parts)


@unittest.skipIf(QApplication is None, "PySide6 required")
class SceneRowTests(unittest.TestCase):
    """A 장면 menu row's changes run to MAX_LINE, then on to a second line broken between
    two changes; only what two lines cannot hold is cut."""

    def row(self, changes):
        from PySide6.QtWidgets import QMenu, QWidgetAction

        from audio_tower.qtui import theme
        from audio_tower.qtui.shell import SceneRow

        qt = QApplication.instance() or QApplication([])
        theme.apply(qt)
        menu = QMenu()
        self.addCleanup(menu.deleteLater)
        return SceneRow(menu, QWidgetAction(menu), "연습", "Ctrl+Shift+4", changes)

    @staticmethod
    def text(line):
        return "".join(words for words, _ in line)

    def test_a_short_line_stays_one_line(self):
        row = self.row([("Chrome 공유 켜짐", False)])
        self.assertEqual(len(row.lines), 1)
        self.assertEqual(self.text(row.lines[0]), "Chrome 공유 켜짐")

    def test_a_long_line_wraps_between_changes_before_anything_is_cut(self):
        changes = [("JBL Tour Pro 3이 없어 일부 빠짐", True), ("가상 마이크가 없어 일부 빠짐", True),
                   ("녹음할 오디오: 모두", False), ("녹화 마이크: 가상 마이크", False),
                   ("상대방 목소리 출처: 공유하는 Chrome 탭", False)]
        row = self.row(changes)
        tall = self.row([("지금과 같음", False)]).height()
        self.assertEqual(len(row.lines), 2)
        self.assertGreater(row.height(), tall)  # room for the second line
        words = [w.strip(", ") for line in row.lines for w, _ in line]
        self.assertEqual(words, [w for w, _ in changes])  # every change whole, none cut
        self.assertNotIn("…", "".join(words))
        # Each change keeps its tone; the menu asks for no more than MAX_LINE.
        self.assertEqual([r for line in row.lines for _, r in line], [r for _, r in changes])
        self.assertLessEqual(row.sizeHint().width(), row.LEFT + row.MAX_LINE + row.RIGHT)

    def test_what_two_lines_cannot_hold_is_cut(self):
        row = self.row([(f"녹화 마이크: 가상 마이크 {n}", False) for n in range(20)])
        self.assertEqual(len(row.lines), 2)
        self.assertTrue(self.text(row.lines[1]).endswith("…"))

    def test_a_row_leads_with_one_change_and_counts_the_rest(self):
        from PySide6.QtWidgets import QMenu, QWidgetAction

        from audio_tower.qtui.console import SAME_AS_BACK, scene_line
        from audio_tower.qtui.shell import SceneRow

        drift = [("녹음할 오디오: 선택한 앱만", False), ("녹화 마이크: 꺼짐", False), ("상대방 목소리 출처: 잘 모름", False)]
        session = [("JBL Tour Pro 3이 없어 일부 빠짐", True), ("녹음할 오디오: 선택한 앱만", False),
                ("상대방 목소리 출처: 앱 소리에 섞임", False)]
        line, more = scene_line(session)
        self.assertEqual((line, more), ([session[0]], 2))  # the yellow cut leads
        menu = QMenu()
        self.addCleanup(menu.deleteLater)
        row = SceneRow(menu, QWidgetAction(menu), "합창", "Ctrl+Shift+1", line, more=more)
        self.assertEqual(len(row.lines), 1)
        self.assertEqual(self.text(row.lines[0]), "JBL Tour Pro 3이 없어 일부 빠짐 외 2개")
        self.assertEqual([r for _, r in row.lines[0]], [True, False])  # 외 2개 is quiet
        # Changed by hand: a scene that does just what going back does says so; a change
        # every scene makes never leads a scene's line (going back names it).
        fold = (drift, {"녹음할 오디오: 선택한 앱만"})
        self.assertEqual(scene_line(list(drift), fold), ([(SAME_AS_BACK, False)], 0))
        self.assertEqual(scene_line(drift[:1] + [("녹화 마이크: 가상 마이크", False)], fold),
                         ([("녹화 마이크: 가상 마이크", False)], 1))
        self.assertEqual(scene_line(session, fold), ([session[0]], 2))  # yellow is never folded
        self.assertEqual(scene_line([], fold), ([], 0))

if __name__ == "__main__":
    unittest.main()
