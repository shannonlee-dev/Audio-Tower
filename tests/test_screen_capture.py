import sys
import unittest
from contextlib import nullcontext
from unittest.mock import MagicMock, patch

from audio_tower.core.screen_capture import preview


class ScreenCaptureTests(unittest.TestCase):
    def test_capture_excludes_live_voice_without_recording_mic(self):
        rows = preview(False, "off", True, True, "unknown")
        self.assertEqual([s for s, _ in rows], ["포함", "확인 필요", "제외", "제외", "제외"])

    def test_virtual_mic_takes_both_signals_and_not_separate_chat(self):
        rows = preview(False, "cable", True, True, "separate")
        self.assertEqual([s for s, _ in rows], ["포함", "제외", "포함", "포함", "제외"])

    def test_embedded_chat_cannot_be_removed_and_missing_voice_is_clear(self):
        rows = preview(False, "cable", False, True, "same")
        self.assertEqual(rows[1][0], "포함")
        self.assertEqual(rows[2][0], "제외")

    def test_all_can_duplicate_browser_and_record_other_apps(self):
        rows = preview(True, "cable", True, True, "separate")
        self.assertEqual(rows[3][0], "중복 주의")
        self.assertEqual(rows[4][0], "포함 가능")

    def test_raw_mic_and_local_monitor_are_independent(self):
        rows = preview(False, "raw", False, True, "unknown")
        self.assertIn("원본", rows[2][1])
        self.assertEqual(rows[3][0], "제외")
        self.assertEqual(preview(True, "raw", False, False, "unknown", True)[2][0], "중복 주의")

    def test_browser_call_is_included_when_sharing_chrome(self):
        rows = preview(False, "cable", False, True, "browser")
        self.assertEqual(rows[1][0], "포함")

    def test_silent_video_excludes_every_source(self):
        rows = preview(False, "off", True, True, "same", silent=True)
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(state == "제외" for state, _ in rows))

    def test_notes_follow_one_severity_scale(self):
        from audio_tower.ui.routing import BUSY, NO_CABLE, NO_ENGINE, NO_OUTPUT, cause_tone

        self.assertEqual(cause_tone(NO_ENGINE), "red")
        self.assertEqual(cause_tone(NO_CABLE), "amber")
        self.assertEqual(cause_tone(NO_OUTPUT), "amber")
        self.assertEqual(cause_tone(BUSY["recording"]), "quiet")
        self.assertEqual(cause_tone(""), "quiet")


try:
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QFrame, QLabel
except ImportError:  # pragma: no cover - the Windows venv has PySide6
    QApplication = None


def settle(app, rounds=6):
    """Let queued shows and relayouts run, as the event loop would between ticks."""
    for _ in range(rounds):
        app.processEvents()


class QtPage(unittest.TestCase):
    """Builds pages in the run's one QApplication, left alive for the later modules: after
    a shutdown every later stylesheet apply takes about 0.5 s instead of a few ms."""

    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])


def _desk(calls, live=True):
    from types import SimpleNamespace

    class Level:
        def get(self):
            return 80

    view = SimpleNamespace(monitor_output=SimpleNamespace(current=lambda: 1), cable_index=1,
                           monitor_volume=Level(),
                           cable_button=SimpleNamespace(invoke=lambda: calls.append("cable")))
    app = SimpleNamespace(monitor_on=live, dual=False, state="idle", native_audio=True,
                          autotune_ready=True,
                          monitor=SimpleNamespace(using_native=False, holds_mic=False, open_outputs=("CABLE Input",)),
                          toggle_destination=lambda _: calls.append("dest"),
                          show_warning=lambda *a: calls.append("warn"))
    cable = SimpleNamespace(capture=True, name="CABLE Output", muted=False, percent=80)
    return SimpleNamespace(app=app, view=view, root=None, cable=object(),
                           preview=SimpleNamespace(active=False),
                           stereo=SimpleNamespace(active=False, gain=1.0),
                           endpoints=SimpleNamespace(items={"c": cable, "out": SimpleNamespace(
                               capture=False, name="CABLE Input", muted=False, percent=100)}),
                           toggle_share=lambda: calls.append("share"),
                           show_map=lambda: calls.append("map"),
                           stop_voice=lambda: calls.append("stop"),
                           toggle_voice=lambda: calls.append("voice"))


@unittest.skipIf(QApplication is None, "PySide6 not installed")
class QtScreenCapturePage(QtPage):
    def test_selected_virtual_output_is_not_a_live_send(self):
        from audio_tower.qtui.screen_capture import ScreenCapture

        desk = _desk([])
        desk.app.monitor.open_outputs = ()
        bar = ScreenCapture(desk)
        self.addCleanup(bar.frame.deleteLater)
        bar.mic.current(1)
        bar.update()
        voice_code = bar.line_badges[2]
        self.assertFalse(bar.voice.isChecked())
        self.assertEqual(bar.rows[2][0].text(), "제외")
        self.assertFalse(voice_code.on)  # 제외: the V code is grey
        self.assertFalse(bar.send_badge.on)  # nothing goes to the virtual mic
        desk.app.monitor.open_outputs = ("CABLE Input",)
        bar.update()
        self.assertEqual(bar.rows[2][0].text(), "포함")
        self.assertTrue(voice_code.on)
        self.assertTrue(bar.send_badge.on)
        desk.endpoints.items["c"].muted = True
        bar.update()
        self.assertEqual(bar.rows[2][0].text(), "제외")
        desk.endpoints.items.clear()
        bar.update()
        self.assertFalse(bar.voice.isChecked())

    def test_page_predicts_and_switches_the_voice(self):
        from audio_tower.platforms.windows.console import saved_settings
        from audio_tower.qtui.screen_capture import ScreenCapture

        calls = []
        bar = ScreenCapture(_desk(calls))
        bar.mic.current(1)
        bar.update()
        # The send is a switch showing what runs: my voice goes to the virtual mic.
        self.assertTrue(bar.voice.isChecked())
        self.assertEqual(bar.voice.accessibleName(), "내 목소리를 가상 마이크로 보내기")
        self.assertEqual([s.text() for s, _ in bar.rows], ["포함", "확인 필요", "포함", "제외", "제외"])
        # Each row's tag and lead follow the prediction: tinted with the row's role in the
        # video, yellow to check, grey out of it; a screen reader hears the tag's words on the
        # lead too. A tag keeps one size whatever it says.
        sizes = {state.size().toTuple() for state, _ in bar.rows}
        self.assertEqual(len(sizes), 1)
        for index, kind, on in ((0, "in", True), (1, "check", False), (2, "in", True),
                                (4, "out", False)):
            state = bar.rows[index][0]
            lead = bar.line_badges.get(index) or bar.marks[index]
            self.assertEqual(state.kind, kind)
            self.assertEqual(lead.on, on)
            self.assertEqual(lead.accessibleDescription(), state.text())
        source, other = bar.marks[0].grab().toImage(), bar.marks[4].grab().toImage()
        self.assertNotEqual(source.pixelColor(3, 12), other.pixelColor(3, 12))  # tinted, grey
        bar.saved.configure(text="Windows 설정")
        self.assertEqual(bar.saved.text(), "Windows 설정")
        bar.voice.click()
        bar.chrome.click()
        self.assertEqual(calls, ["stop", "share"])
        bar.mode.current(2)
        bar.update()
        self.assertFalse(bar.mic.isEnabled())
        with patch.dict(sys.modules, {"winreg": MagicMock()}) if sys.platform != "win32" else nullcontext():
            self.assertEqual(len(saved_settings()), 2)
        bar.frame.deleteLater()

    def test_guide_note_is_quiet_unless_the_pick_needs_a_check(self):
        """The note under the screen capture guide is on the notes' severity scale: the default
        test-recording advice and the silent note are guidance (quiet); the virtual mic pick
        and a mic held by Audio Tower are checks (amber)."""
        from audio_tower.qtui.screen_capture import ScreenCapture

        desk = _desk([])
        bar = ScreenCapture(desk)
        self.addCleanup(bar.frame.deleteLater)
        bar.mic.current(0)  # 녹화 마이크: 꺼짐
        bar.update()
        self.assertIn("갤러리", bar.warning.text())
        self.assertEqual(bar.warning.property("tone"), "quiet")
        bar.mic.current(1)  # CABLE Output
        bar.update()
        self.assertIn("CABLE Output", bar.warning.text())
        self.assertEqual(bar.warning.property("tone"), "amber")
        bar.mode.current(2)  # 무음 녹화
        bar.update()
        self.assertEqual(bar.warning.property("tone"), "quiet")
        bar.mode.current(0)
        bar.mic.current(2)  # 실제 마이크, opened exclusively by the monitor
        desk.app.monitor.holds_mic = True
        bar.update()
        self.assertIn("독점", bar.warning.text())
        self.assertEqual(bar.warning.property("tone"), "amber")
        desk.app.monitor.holds_mic = False
        bar.update()
        self.assertEqual(bar.warning.property("tone"), "quiet")

    def test_windows_capture_switches_hold_the_prediction(self):
        """With Windows' sound capture off every row is left out for that reason and the
        guide note turns yellow with the button that opens the setting; with the mic off
        only the mic row is. The button coming and going moves nothing."""
        from audio_tower.qtui.screen_capture import AUDIO_NOTE, MIC_NOTE, ScreenCapture
        from audio_tower.ui.routing import CAPTURE_AUDIO_OFF, CAPTURE_MIC_OFF

        desk = _desk([])
        bar = ScreenCapture(desk)
        self.addCleanup(bar.frame.deleteLater)
        bar.frame.resize(1280, 2000)
        bar.frame.show()
        bar.mic.current(1)
        bar.show_saved("켜짐", "켜짐")
        bar.update()
        settle(self.qt)
        self.assertTrue(bar.capture_help.isHidden())
        self.assertEqual(bar.rows[0][0].text(), "포함")
        groups = [w for w in bar.frame.findChildren(QFrame) if w.objectName() == "Group"]
        before = [(g.mapTo(bar.frame, g.rect().topLeft()).toTuple(), g.size().toTuple())
                  for g in groups]
        bar.show_saved("꺼짐", "켜짐")
        bar.update()
        settle(self.qt)
        self.assertEqual([s.text() for s, _ in bar.rows], ["제외"] * 5)
        self.assertEqual({r.full() for _, r in bar.rows}, {CAPTURE_AUDIO_OFF})
        self.assertFalse(any(lead.on for lead in (*bar.line_badges.values(), *bar.marks.values())))
        self.assertEqual(bar.warning.text(), AUDIO_NOTE)
        self.assertEqual(bar.warning.property("tone"), "amber")
        self.assertFalse(bar.capture_help.isHidden())
        self.assertEqual(bar.capture_help.text(), "Windows 캡처 설정")
        self.assertEqual([(g.mapTo(bar.frame, g.rect().topLeft()).toTuple(), g.size().toTuple())
                          for g in groups], before)
        bar.show_saved("켜짐", "꺼짐")
        bar.update()
        self.assertEqual(bar.rows[0][0].text(), "포함")
        self.assertEqual(bar.rows[2][0].text(), "제외")
        self.assertEqual(bar.rows[2][1].full(), CAPTURE_MIC_OFF)
        self.assertEqual(bar.warning.text(), MIC_NOTE)
        self.assertFalse(bar.capture_help.isHidden())
        bar.mic.current(0)  # no mic picked: nothing for the mic switch to keep out
        bar.update()
        self.assertTrue(bar.capture_help.isHidden())
        self.assertEqual(bar.warning.property("tone"), "quiet")

    def test_saved_reading_keeps_its_room_before_the_next_relayout(self):
        """The page shows before the registry is read: a reading set then, and painted (or
        grabbed) before Qt's next relayout, must not be squeezed to its empty width."""
        from audio_tower.qtui.screen_capture import SAVED_VALUES, ScreenCapture, saved_text

        page = QFrame()
        page.resize(1840, 880)
        bar = ScreenCapture(_desk([]))
        bar.frame.setParent(page)
        bar.frame.resize(1840, 880)
        self.addCleanup(page.deleteLater)
        page.show()
        settle(self.qt)
        for audio in SAVED_VALUES:
            for mic in SAVED_VALUES:
                bar.show_saved(audio, mic)  # no events between setText and the check
                self.assertEqual(bar.saved.text(), saved_text(audio, mic))
                self.assertGreaterEqual(bar.saved.width(), bar.saved.sizeHint().width(),
                                        bar.saved.text())
        self.assertNotIn("  ", bar.saved.text())  # words, not padding, separate the parts

    def test_map_says_the_tune_engine_failed_only_when_the_studio_does(self):
        """The map's red hint and the studio's tune note read one load state (ta_tune.dll):
        a sound card the native paths cannot use is not an engine that failed to load."""
        from types import SimpleNamespace

        from audio_tower.qtui.console import ENGINE_HINT, map_causes

        desk = _desk([], live=False)
        desk.app.devices, desk.app.outputs, desk.host = [object()], [(1, "이어폰")], None
        desk.app.is_cable = lambda name: False
        snapshot = SimpleNamespace(cable_muted=False, available=True)
        desk.app.native_audio = False  # e.g. a test double for the sound card
        self.assertNotIn(ENGINE_HINT, [m for _, m, _ in map_causes(desk, snapshot, False)])
        desk.app.autotune_ready = False  # ta_tune.dll did not load
        self.assertEqual(map_causes(desk, snapshot, False)[0][1], ENGINE_HINT)

    def test_disabled_send_switches_say_what_blocks_them(self):
        from audio_tower.qtui.screen_capture import ScreenCapture
        from audio_tower.ui.routing import BUSY, NO_CABLE, NO_ENGINE

        desk = _desk([], live=False)
        desk.app.monitor.open_outputs = ()
        bar = ScreenCapture(desk)
        self.addCleanup(bar.frame.deleteLater)
        bar.update()
        self.assertTrue(bar.voice.isEnabled())
        self.assertEqual(bar.voice.toolTip(), "")
        desk.endpoints.items.clear()  # Windows lists no CABLE Output / Input
        bar.update()
        self.assertFalse(bar.voice.isEnabled())
        self.assertEqual(bar.voice.toolTip(), NO_CABLE)
        self.assertEqual(bar.chrome.toolTip(), NO_CABLE)
        from PySide6.QtWidgets import QPushButton

        # The note's one recovery is the install guide the map's VB-CABLE station opens.
        self.assertFalse(bar.cable_help.isHidden())
        calls = []
        desk.cable_guide = lambda: calls.append("guide")
        bar.cable_help.findChild(QPushButton).click()
        self.assertEqual(calls, ["guide"])
        desk.app.native_audio = desk.app.autotune_ready = False  # ta_tune.dll did not load
        bar.update()
        self.assertTrue(bar.cable_help.isHidden())  # the engine leads; no guide that cannot help
        self.assertEqual(bar.chrome.toolTip(), NO_ENGINE)
        self.assertEqual(bar.chrome.accessibleDescription(), NO_ENGINE)
        # The note says the cause in plain words; the engine's file is only in its tooltip.
        self.assertNotIn(".dll", bar.send_note.text())
        self.assertIn("ta_tune.dll", bar.send_note.toolTip())
        desk.app.native_audio = desk.app.autotune_ready = True
        desk.endpoints = _desk([]).endpoints
        desk.app.state = "recording"
        bar.update()
        self.assertEqual(bar.voice.toolTip(), BUSY["recording"])
        desk.app.state = "idle"
        bar.update()
        self.assertTrue(bar.voice.isEnabled())
        self.assertEqual(bar.voice.toolTip(), "")
        self.assertEqual(bar.voice.accessibleDescription(), "")

    def test_page_reads_in_one_centred_column(self):
        from audio_tower.qtui.app_mixer import MARGIN, READING
        from audio_tower.qtui.screen_capture import ScreenCapture

        bar = ScreenCapture(_desk([]))
        self.addCleanup(bar.frame.deleteLater)
        bar.frame.show()
        bar.update()
        groups = [w for w in bar.frame.findChildren(QFrame) if w.objectName() == "Group"]
        self.assertEqual(len(groups), 5)
        # Every group shares one column: READING wide and centred once the window has the
        # room, the page width less the margins below that.
        for width in (900, 1220, 1620, 2400):
            bar.frame.resize(width, 900)
            settle(self.qt)
            room = bar.scroller.viewport().width()
            expected = min(READING, room - 2 * MARGIN)
            spans = {(g.mapTo(bar.frame, g.rect().topLeft()).x(), g.width()) for g in groups}
            self.assertEqual(len(spans), 1, width)
            left, span = spans.pop()
            self.assertEqual(span, expected, width)
            self.assertLessEqual(abs(left - (room - span - left)), 1, width)

    def test_state_changes_never_move_or_resize_anything(self):
        """Picks, sends and a missing VB-CABLE change words and tints only: every group,
        row and control keeps its place and size."""
        from audio_tower.qtui.screen_capture import ScreenCapture

        desk = _desk([])
        bar = ScreenCapture(desk)
        self.addCleanup(bar.frame.deleteLater)
        bar.frame.resize(1280, 2000)
        bar.frame.show()
        bar.update()
        settle(self.qt)
        watched = [w for w in bar.frame.findChildren(QFrame) if w.objectName() == "Group"]
        watched += [w for w in bar.frame.findChildren(QLabel) if w.objectName() == "Key"]
        watched += [bar.voice, bar.chrome, bar.mode, bar.mic, bar.chat]

        def places():
            return [(w.mapTo(bar.frame, w.rect().topLeft()).toTuple(), w.size().toTuple())
                    for w in watched]

        before = places()
        self.assertEqual(len(watched), 18)  # five groups, eight keycaps, five controls
        for mode, mic, chat in ((1, 1, 2), (2, 0, 0), (0, 2, 3)):
            bar.mode.current(mode)
            bar.mic.current(mic)
            bar.chat.current(chat)
            bar.update()
            settle(self.qt)
            self.assertEqual(places(), before, (mode, mic, chat))
        desk.endpoints.items.clear()  # no VB-CABLE: the install guide shows beside the note
        bar.update()
        settle(self.qt)
        self.assertFalse(bar.cable_help.isHidden())
        self.assertEqual(places(), before)


@unittest.skipIf(QApplication is None, "PySide6 not installed")
class QtAppMixerPage(QtPage):
    def test_rows_follow_host_state_and_send_changes(self):
        from types import SimpleNamespace

        from audio_tower.platforms.windows.booster import Controls
        from audio_tower.qtui.app_mixer import AppMixer

        controls = Controls()
        controls.boost("chrome", 150)
        session = {"Key": "chrome", "Name": "Chrome", "Output": "헤드폰", "Percent": 40,
                   "Muted": False, "Playing": True}
        host = SimpleNamespace(controls=controls, mixer=True, state={
            "Output": {"Name": "헤드폰"}, "Sink": {"Name": "스피커"},
            "SinkCandidates": [{"Id": "spk", "Name": "스피커"}],
            "Apps": [{"Key": "chrome", "IsBoosting": True}], "Sessions": [session]})
        mixer = AppMixer(None, host)
        mixer.update()
        row = mixer.rows["chrome"]
        self.assertEqual(row["volume_text"].text(), "40%")
        self.assertEqual(row["boost_text"].text(), "150%")
        self.assertTrue(row["boost"].isEnabled())
        self.assertEqual(mixer.sink["values"], ("자동 (디지털 출력만)", "스피커"))
        mixer.sink.setCurrentIndex(1)
        mixer.sink.event_generate("<<ComboboxSelected>>")
        self.assertEqual(controls.sink, "spk")
        row["volume"].setValue(55)  # a key or a click on the track
        row["mute"].click()
        self.assertEqual(controls.take()["Changes"],
                         [{"Key": "chrome", "Percent": 55, "Mute": True}])
        # Muted, the speaker button names what a click does now, for its app; it stays a
        # plain borderless button (a mute the owner chose is no error), at one size.
        size = row["mute"].size()
        self.assertTrue(row["mute"].muted)
        self.assertEqual(row["mute"].toolTip(), "음소거 해제")
        self.assertEqual(row["mute"].accessibleName(), "Chrome 음소거 해제")
        self.assertNotEqual(row["mute"].property("danger"), "true")
        self.assertEqual(row["mute"].size(), size)
        self.assertFalse(row["badge"].on)  # the code goes grey: the app is not heard
        self.assertEqual(row["badge"].text(), "C")  # Chrome keeps its code
        mixer.reset()
        self.assertEqual(controls.apps, {})
        self.assertEqual(row["boost_text"].text(), "100%")
        # For a while the same pill offers 다시 켜기: the cleared boosts come back as they were.
        self.assertEqual(mixer.reset_button.text(), "다시 켜기")
        self.assertTrue(mixer.undo_timer.isActive())
        mixer.reset_button.click()
        self.assertEqual(controls.apps, {"chrome": {"Enabled": True, "Percent": 150}})
        self.assertEqual(row["boost_text"].text(), "150%")
        self.assertEqual(mixer.reset_button.text(), "증폭 모두 해제")
        mixer.reset()
        mixer.clear_undo()  # the time ran out: the pill clears again
        self.assertEqual(mixer.reset_button.text(), "증폭 모두 해제")
        mixer.reset_button.click()
        self.assertEqual(controls.apps, {})
        self.assertEqual(mixer.reset_button.text(), "증폭 모두 해제")  # nothing was boosted
        host.state = dict(host.state, Sessions=[], Apps=[])
        mixer.update()
        self.assertNotIn("chrome", mixer.rows)
        self.assertFalse(mixer.empty.isHidden())
        mixer.frame.deleteLater()

    def test_a_double_click_takes_back_a_windows_volume_change(self):
        """Windows remembers an app's volume at once: a double click on the slider puts back
        the level from before the last change, and a second one returns to the change."""
        from types import SimpleNamespace

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionSlider

        from audio_tower.platforms.windows.booster import Controls
        from audio_tower.qtui.app_mixer import AppMixer

        session = {"Key": "chrome", "Name": "Chrome", "Output": "헤드폰", "Percent": 40,
                   "Muted": False, "Playing": True}
        controls = Controls()
        host = SimpleNamespace(controls=controls, mixer=True, state={
            "Output": {"Name": "헤드폰"}, "Sink": {"Name": "스피커"},
            "SinkCandidates": [{"Id": "spk", "Name": "스피커"}],
            "Apps": [], "Sessions": [session]})
        mixer = AppMixer(None, host)
        self.addCleanup(mixer.frame.deleteLater)
        mixer.frame.resize(1400, 500)
        mixer.frame.show()
        mixer.update()
        QApplication.processEvents()
        volume = mixer.rows["chrome"]["volume"]
        self.assertEqual(volume.toolTip(), "")  # nothing to take back yet

        def handle():
            option = QStyleOptionSlider()
            volume.initStyleOption(option)
            return volume.style().subControlRect(QStyle.ComplexControl.CC_Slider, option,
                                                 QStyle.SubControl.SC_SliderHandle,
                                                 volume).center()

        QTest.keyClick(volume, Qt.Key.Key_PageUp)  # 40 -> 50: Windows hears it at once
        self.assertEqual(controls.take()["Changes"], [{"Key": "chrome", "Percent": 50}])
        self.assertIn("40%", volume.toolTip())
        QTest.mouseDClick(volume, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                          handle())
        self.assertEqual(volume.amount(), 40)
        self.assertEqual(mixer.rows["chrome"]["volume_text"].text(), "40%")
        self.assertEqual(controls.take()["Changes"], [{"Key": "chrome", "Percent": 40}])
        self.assertIn("50%", volume.toolTip())  # and back again
        # A level changed outside (Windows, another app) forgets the point to go back to.
        mixer.rows["chrome"]["pending"] = 0
        host.state = dict(host.state, Sessions=[dict(session, Percent=70)])
        mixer.update()
        self.assertEqual(volume.amount(), 70)
        self.assertIsNone(volume.before)
        self.assertEqual(volume.toolTip(), "")
        QTest.mouseDClick(volume, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                          handle())
        self.assertEqual(volume.amount(), 70)
        # As Windows sends it: a press and release first, then the double click.
        QTest.keyClick(volume, Qt.Key.Key_PageUp)
        QTest.mouseClick(volume, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         handle())
        QTest.mouseDClick(volume, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                          handle())
        self.assertEqual(volume.amount(), 70)

    def test_first_boost_asks_before_muting_the_spare_device(self):
        from types import SimpleNamespace

        from audio_tower.platforms.windows.booster import Controls
        from audio_tower.qtui import app_mixer
        from audio_tower.qtui.app_mixer import AppMixer

        session = {"Key": "chrome", "Name": "Chrome", "Output": "헤드폰", "Percent": 40,
                   "Muted": False, "Playing": True}
        controls = Controls()
        host = SimpleNamespace(controls=controls, mixer=True, state={
            "Output": {"Name": "헤드폰"}, "Sink": {"Name": "스피커"},
            "SinkCandidates": [{"Id": "spk", "Name": "스피커"}],
            "Apps": [{"Key": "chrome", "IsBoosting": False}], "Sessions": [session]})
        mixer = AppMixer(None, host)
        self.addCleanup(mixer.frame.deleteLater)
        mixer.update()
        boost = mixer.rows["chrome"]["boost"]
        asked = []

        def answer(value):
            def exec_(sheet):
                asked.append(sheet.windowTitle())
                sheet.answer = value
            return exec_

        with patch.object(app_mixer.Sheet, "exec", answer(False)):
            boost.setValue(boost.value() + 1)  # 105%: a key press
        self.assertEqual(asked, ["증폭하면 스피커 장치가 음소거됩니다"])
        self.assertEqual(controls.apps, {})
        self.assertEqual(boost.amount(), 100)
        self.assertEqual(mixer.rows["chrome"]["boost_text"].text(), "100%")
        with patch.object(app_mixer.Sheet, "exec", answer(True)):
            boost.setValue(boost.value() + 2)
            boost.setValue(boost.value() + 1)  # agreed: no second question
        self.assertEqual(len(asked), 2)
        self.assertEqual(controls.apps["chrome"]["Percent"], 115)

    def test_disabled_boost_dims_its_readout_and_says_why(self):
        from types import SimpleNamespace

        from PySide6.QtWidgets import QLabel

        from audio_tower.platforms.windows.booster import Controls
        from audio_tower.qtui.app_mixer import (
            BOOST_OFF,
            BOOST_RULE,
            NOT_LISTED,
            NOT_LISTED_MARK,
            AppMixer,
        )

        session = {"Key": "player", "Name": "Player", "Output": "헤드폰", "Percent": 40,
                   "Muted": False, "Playing": True}
        host = SimpleNamespace(controls=Controls(), mixer=True, state={
            "Output": {"Name": "헤드폰"}, "Sink": {"Name": "스피커"}, "Apps": [],
            "Sessions": [session]})
        mixer = AppMixer(None, host)
        self.addCleanup(mixer.frame.deleteLater)
        mixer.update()
        row = mixer.rows["player"]
        self.assertFalse(row["boost"].isEnabled())
        self.assertEqual(row["boost_text"].property("tone"), "faint")
        self.assertEqual(row["boost"].toolTip(), BOOST_OFF)
        # Off the list, the cell holds a quiet dash in place of a slider that would look stuck;
        # the reason is said once under the list, and stays on hover and for a screen reader.
        self.assertTrue(row["boost"].isHidden())
        self.assertTrue(row["boost_text"].isHidden())
        self.assertFalse(row["unlisted"].isHidden())
        self.assertEqual(row["unlisted"].text(), NOT_LISTED_MARK)
        # Other apps never take a letter: the program's icon (here the neutral tile).
        self.assertEqual(row["badge"].text(), "")
        self.assertIsNotNone(row["badge"].icon)
        self.assertEqual(row["unlisted"].accessibleName(), NOT_LISTED)
        self.assertEqual(row["unlisted"].toolTip(), BOOST_OFF)
        self.assertEqual(row["unlisted"].accessibleDescription(), BOOST_OFF)
        notes = [label.text() for label in mixer.frame.findChildren(QLabel)]
        self.assertEqual(sum(BOOST_RULE in text for text in notes), 1)
        self.assertEqual(row["status"].text(), "재생 중")  # a tag, as 녹화 소리 shows its rows
        # Devices go device first, as 소리 길 names them; Windows' own name on hover.
        session["Output"] = "헤드폰(JBL Tour Pro 3)"
        host.state["Output"] = {"Name": "헤드폰 (MiniFuse 1)"}
        mixer.update()
        self.assertEqual(row["out"].full(), "JBL Tour Pro 3 (헤드폰)")
        self.assertEqual(mixer.route.full(), "MiniFuse 1 (헤드폰)")
        host.state["Apps"] = [{"Key": "player", "IsBoosting": False}]
        mixer.update()
        self.assertTrue(row["boost"].isEnabled())
        self.assertFalse(row["boost"].isHidden())
        self.assertTrue(row["unlisted"].isHidden())
        self.assertEqual(row["boost_text"].property("tone"), "")
        self.assertEqual(row["boost"].toolTip(), "")

    def test_board_ends_after_its_last_app_and_scrolls_when_full(self):
        from types import SimpleNamespace

        from audio_tower.platforms.windows.booster import Controls
        from audio_tower.qtui.app_mixer import AppMixer

        def session(i, name=None):
            return {"Key": f"app{i}", "Name": name or f"App {i}", "Output": "헤드폰",
                    "Percent": 50, "Muted": False, "Playing": False}

        host = SimpleNamespace(controls=Controls(), mixer=True, state={
            "Output": {"Name": "헤드폰"}, "Sink": None, "Apps": [],
            "Sessions": [session(1, "Windows Media Player Legacy " * 6), session(2)]})
        mixer = AppMixer(None, host)
        self.addCleanup(mixer.frame.deleteLater)
        mixer.frame.resize(1400, 900)
        mixer.frame.show()
        mixer.update()
        settle(self.qt)
        board = mixer.board
        self.assertLess(board.geometry().bottom(), 700)  # two rows: no empty group below them
        self.assertEqual(mixer.scroller.verticalScrollBar().maximum(), 0)
        name = mixer.rows["app1"]["name"]
        self.assertTrue(name.text().endswith("…"))
        self.assertEqual(name.toolTip(), name.full())  # the whole name, only when it is cut
        self.assertEqual(mixer.rows["app2"]["name"].toolTip(), "")
        host.state["Sessions"] = [session(i) for i in range(40)]
        mixer.update()
        settle(self.qt)
        self.assertGreater(board.geometry().bottom(), 840)  # past the window: the page scrolls
        self.assertGreater(mixer.scroller.verticalScrollBar().maximum(), 0)

    def test_wide_window_keeps_one_centred_column(self):
        from types import SimpleNamespace

        from audio_tower.platforms.windows.booster import Controls
        from audio_tower.qtui.app_mixer import MARGIN, READING, AppMixer

        host = SimpleNamespace(controls=Controls(), mixer=True, state={
            "Output": {"Name": "헤드폰"}, "Sink": None, "Apps": [],
            "Sessions": [{"Key": "a", "Name": "Chrome", "Output": "헤드폰", "Percent": 50,
                          "Muted": False, "Playing": True}]})
        mixer = AppMixer(None, host)
        self.addCleanup(mixer.frame.deleteLater)
        mixer.frame.show()
        mixer.update()

        def right(widget, inset=0):
            return widget.mapTo(mixer.frame, widget.rect().topRight()).x() + inset

        for width in (900, 1220, 1620, 2400):
            mixer.frame.resize(width, 900)
            settle(self.qt)
            room = mixer.scroller.viewport().width()
            left = mixer.board.mapTo(mixer.frame, mixer.board.rect().topLeft()).x()
            self.assertEqual(mixer.board.width(), min(READING, room - 2 * MARGIN), width)
            self.assertLessEqual(abs(left - (room - right(mixer.board) - 1)), 1, width)
            # The 추가 증폭 group, its heading's button and the state tags share the column.
            self.assertEqual(right(mixer.boost_group), right(mixer.board))
            self.assertEqual(right(mixer.reset_button), right(mixer.board))
            tag = mixer.rows["a"]["status"]
            self.assertEqual(right(tag), right(mixer.sink))

    def test_tab_reads_each_app_then_the_boost_group(self):
        """Rows are made after the 추가 증폭 group under them; Tab still follows the page:
        each app's mute, volume and boost (or the words saying why it has none), then the
        group's button and popup."""
        from types import SimpleNamespace

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        from audio_tower.platforms.windows.booster import Controls
        from audio_tower.qtui.app_mixer import BOOST_OFF, AppMixer

        def session(key):
            return {"Key": key, "Name": key, "Output": "헤드폰", "Percent": 50, "Muted": False,
                    "Playing": True}

        host = SimpleNamespace(controls=Controls(), mixer=True, state={
            "Output": {"Name": "헤드폰"}, "Sink": {"Name": "스피커"}, "SinkCandidates": [],
            "Apps": [{"Key": "a", "IsBoosting": False}], "Sessions": [session("a"), session("b")]})
        mixer = AppMixer(None, host)
        self.addCleanup(mixer.frame.deleteLater)
        mixer.frame.resize(1280, 800)
        mixer.frame.show()
        mixer.frame.activateWindow()
        mixer.update()
        settle(self.qt)
        a, b = mixer.rows["a"], mixer.rows["b"]
        # The quiet dash (증폭 못 함) is not a stop: its reason is the list's footnote.
        expected = [a["mute"], a["volume"], a["boost"], b["mute"], b["volume"],
                    mixer.reset_button, mixer.sink]
        a["mute"].setFocus(Qt.FocusReason.TabFocusReason)
        seen = [QApplication.focusWidget()]
        for _ in expected[1:]:
            QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
            seen.append(QApplication.focusWidget())
        self.assertEqual(seen, expected)
        self.assertEqual(b["unlisted"].accessibleDescription(), BOOST_OFF)
