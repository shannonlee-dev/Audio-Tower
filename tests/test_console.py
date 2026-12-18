import importlib.util
import struct
import sys
import unittest
from unittest.mock import Mock

from audio_tower.platforms.windows.stereo import StereoSend, cable_output


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 required")
class DirectMonitorTests(unittest.TestCase):
    def test_output_meter_rejects_old_reading_after_endpoint_replacement(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from audio_tower.core.routes import Output
        from audio_tower.qtui.console import Console

        desk = Mock(node_devices={}, voice_home="")
        desk.app = Mock(clip_until=0, outputs=[(1, "Phones")], state="idle", autotune_on=False)
        desk.view.local_index = 0
        desk.view.mic.get.return_value = ""
        desk.diagram.active = set()
        row = SimpleNamespace(name="Phones", key="first", capture=False)
        desk.endpoints.items = {"first": row}
        desk.host.state = {"targets": ("first", None), "Local": -21.5}
        live = SimpleNamespace(preview="", local="Phones", voice=False, chrome=False, mirror="")
        snapshot = Mock(live=live, cable=None, sink=None, available=False,
                        devices={"Phones": Output("Phones", "Phones", "이어폰")})
        with patch("audio_tower.qtui.console.polish_tone"):
            Console._render_map(desk, snapshot, [])
            self.assertEqual(desk.diagram.draw.call_args.kwargs["local_db"], -21.5)
            row.key = "replacement"
            desk.endpoints.items = {row.key: row}
            Console._render_map(desk, snapshot, [])
            self.assertEqual(desk.host.targets, ("replacement", None))
            self.assertIsNone(desk.diagram.draw.call_args.kwargs["local_db"])
            desk.endpoints.items.clear()
            snapshot.devices.clear()
            Console._render_map(desk, snapshot, [])
            self.assertEqual(desk.host.targets, (None, None))

    def test_warning_line_says_the_lead_cause_once_in_yellow(self):
        """The cause the system reports first is the page's one warning line, yellow whether
        it is a device to connect or an error; guidance stays secondary."""
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from audio_tower.qtui.console import GUIDE, Console
        from audio_tower.ui.routing import ENGINE_DETAIL, NO_CABLE, NO_OUTPUT

        def render(causes):
            desk = MagicMock(node_devices={}, voice_home="", endpoints=None, host=None)
            desk.app = MagicMock(clip_until=0, outputs=[], state="idle", autotune_on=False,
                                 dual=False)
            desk.app.is_cable.return_value = False
            desk.view.local_index = None
            desk.view.mic.get.return_value = ""
            live = SimpleNamespace(preview="", local="", voice=False, chrome=False, mirror="")
            snapshot = SimpleNamespace(live=live, cable=None, sink=None, available=False,
                                       devices={}, audible=False, music=False, cable_muted=False)
            with patch("audio_tower.qtui.console.polish_tone") as tone:
                Console._render_map(desk, snapshot, [], causes)
            tones = [call.args[1] for call in tone.call_args_list if call.args[0] is desk.explain]
            return desk.explain.configure.call_args.kwargs, tones

        for cause, text, level in (("cable", NO_CABLE, "amber"), ("output", NO_OUTPUT, "red")):
            said, tones = render([(cause, text, level), ("other", "두 번째 원인", "amber")])
            self.assertEqual(said["text"], text)  # the first cause, once
            self.assertEqual(tones, ["amber"])
            self.assertNotEqual(said["tip"], ENGINE_DETAIL)
        said, tones = render([])
        self.assertEqual(said["text"], GUIDE)
        self.assertEqual(tones, ["quiet"])
        self.assertNotIn("·", GUIDE)

    def test_switches_keep_their_cause_and_the_cards_do_not_repeat_it(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from audio_tower.qtui.console import Console
        from audio_tower.ui.routing import NO_CABLE

        desk = MagicMock()
        desk.endpoints = MagicMock(items={})
        desk.app = MagicMock(autotune_ready=True, outputs=[], dual=False, monitor_on=False,
                             local_output="", state="idle", autotune_version=1)
        desk.app.is_cable.return_value = False
        desk.stereo.active = False
        live = SimpleNamespace(local="", voice=False, chrome=False, preview="", mirror="")
        snapshot = SimpleNamespace(live=live, available=False)
        why = {"voice": "", "share": NO_CABLE, "local": "", "virtual": NO_CABLE}
        with patch("audio_tower.qtui.console.blockers", return_value=why):
            Console._render_controls(desk, snapshot, True, [("cable", NO_CABLE, "amber")], "cable")
        self.assertEqual(desk.share.show_state.call_args.kwargs["why"], NO_CABLE)
        self.assertEqual(desk.virtual.show_state.call_args.kwargs["why"], NO_CABLE)
        self.assertFalse(desk.share.show_state.call_args.args[1])  # cannot be pressed
        # The cards' words: the virtual mic says VB-CABLE is missing in its title; its
        # listeners line keeps only the first short sentence of the cause.
        self.assertTrue(NO_CABLE.split(". ")[0].startswith("VB-CABLE"))

    def test_card_short_state_keeps_its_cause_and_an_idle_reading_is_empty(self):
        """A card's short state carries the full cause as its tooltip, and a level readout
        with nothing measured shows an empty value, not a path state."""
        from PySide6.QtWidgets import QApplication
        from audio_tower.qtui.app_mixer import Elided
        from audio_tower.qtui.console import ENGINE_SHARE, ENGINE_SHORT, NO_READING, Readout

        owned = QApplication.instance() is None
        qt = QApplication.instance() or QApplication([])
        if owned:
            self.addCleanup(qt.shutdown)
        notice = Elided()
        readout = Readout()
        self.addCleanup(lambda: (notice.deleteLater(), readout.deleteLater()))
        notice.resize(600, 20)
        notice.configure(text=ENGINE_SHORT, tip=ENGINE_SHARE)
        self.assertEqual(notice.text(), ENGINE_SHORT)
        self.assertEqual(notice.toolTip(), ENGINE_SHARE)
        notice.configure(text="Chrome 전체 탭의 소리", tip="")
        self.assertEqual(notice.toolTip(), "")
        self.assertEqual(readout.text(), NO_READING)
        self.assertGreaterEqual(readout.width(), readout.fontMetrics().horizontalAdvance("-00.0 dB"))

    def test_switch_to_default_keeps_virtual_send_and_ignores_disconnection(self):
        from types import SimpleNamespace
        from audio_tower.qtui.console import Console
        app = Mock(state="idle", monitor_on=True, dual=True, mirror_output="",
                   outputs=[(1, "USB"), (2, "Buds (기본)")])
        app.is_cable.return_value = False
        row = SimpleNamespace(name="Buds", default=True, capture=False)
        desk = SimpleNamespace(app=app, diagram=SimpleNamespace(voice_target="Buds", voice_home="",
                                                                lanes=["USB", "Buds"]), voice_home="",
                               endpoints=SimpleNamespace(items={"id": row}),
                               preview=SimpleNamespace(active=False), render=Mock(), view=Mock())
        Console.toggle_default_monitor(desk)
        app.choose_local.assert_called_once_with("Buds (기본)")
        app.toggle_destination.assert_not_called()
        desk.stereo = SimpleNamespace(active=False)
        app.dual = False
        Console.toggle_default_monitor(desk)
        app.restart_monitor.assert_called_once_with(mirror=2)
        app.mirror_output = "Buds"
        Console.toggle_default_monitor(desk)
        app.restart_monitor.assert_called_with()
        app.mirror_output = ""
        desk.endpoints.items.clear()
        Console.toggle_default_monitor(desk)
        app.choose_local.assert_called_once()
        self.assertEqual(app.restart_monitor.call_count, 2)
        app.toggle_monitor.assert_not_called()

    def test_switch_to_default_is_undone_by_the_map(self):
        """A switch (not a second output) remembers the device it left; the lit default line
        or the dashed line back returns the voice there, and stops a mic the switch started."""
        from types import SimpleNamespace
        from audio_tower.qtui.console import Console
        for mic_was_on in (True, False):
            app = Mock(state="idle", monitor_on=mic_was_on, dual=True, mirror_output="",
                       outputs=[(1, "USB (마이크와 같은 장치)"), (2, "Buds (기본)")])
            app.is_cable.return_value = False
            row = SimpleNamespace(name="Buds", default=True, capture=False)
            desk = SimpleNamespace(app=app, diagram=SimpleNamespace(voice_target="Buds", voice_home="",
                                                                    lanes=["USB", "Buds"]),
                                   voice_home="", voice_home_undo="",
                                   endpoints=SimpleNamespace(items={"id": row}),
                                   preview=SimpleNamespace(active=False), render=Mock(), view=Mock(),
                                   stereo=SimpleNamespace(active=True), toggle_voice=Mock())
            desk.return_home = lambda d=desk: Console.return_home(d)
            Console.toggle_default_monitor(desk)
            app.choose_local.assert_called_once_with("Buds (기본)")
            self.assertEqual(desk.voice_home, "USB")
            self.assertEqual(desk.toggle_voice.call_count, 0 if mic_was_on else 1)
            # The map now draws the switched layout; the lit default line undoes it.
            app.monitor_on = True
            desk.diagram.voice_home = "USB"
            Console.toggle_default_monitor(desk)
            app.choose_local.assert_called_with("USB (마이크와 같은 장치)")
            self.assertEqual(desk.toggle_voice.call_count, 0 if mic_was_on else 2)
            self.assertEqual(desk.voice_home, "")
            app.restart_monitor.assert_not_called()


class StereoTests(unittest.TestCase):
    def test_preview_copies_both_channels_without_gain_and_rejects_feedback(self):
        from audio_tower.platforms.windows.stereo import CablePreview
        audio = Mock()
        audio.query_hostapis.return_value = [{"name": "Windows WASAPI"}]
        audio.query_devices.return_value = [
            dict(name="CABLE Output(VB-Audio)", hostapi=0, max_input_channels=2),
            dict(name="CABLE Input(VB-Audio)", hostapi=0, max_output_channels=2),
            dict(name="MiniFuse", hostapi=0, max_output_channels=2)]
        preview = CablePreview(audio)
        self.assertFalse(preview.active)
        for name in ("CABLE Input(VB-Audio)", "Missing"):
            with self.assertRaises(ValueError):
                preview.start(name)
        audio.RawStream.assert_not_called()
        preview.start("MiniFuse")
        opts = audio.RawStream.call_args.kwargs
        self.assertEqual(opts["device"], (0, 2))
        self.assertEqual(opts["dtype"], "float32")
        pcm = struct.pack("<4f", .123456, -.98765, 0, 1)
        result = bytearray(len(pcm))
        opts["callback"](pcm, result, 2, None, None)
        self.assertEqual(result, pcm)
        preview.stop()
        self.assertFalse(preview.active)
        audio.RawStream.return_value.close.assert_called_once()


    def test_only_standard_wasapi_cable(self):
        audio = Mock()
        audio.query_hostapis.return_value = [{"name": "Windows WASAPI"}]
        audio.query_devices.return_value = [
            dict(name=n, hostapi=0, max_output_channels=2)
            for n in ("CABLE In 16ch", "Speakers", "CABLE Input(VB-Audio Virtual Cable)")
        ]
        self.assertEqual(cable_output(audio), 2)
        audio.query_devices.return_value.pop()
        self.assertIsNone(cable_output(audio))

    def test_stereo_is_off_then_scales_both_channels_and_pads_silence(self):
        capture, audio = Mock(), Mock()
        capture.read.return_value = struct.pack("<hh", 10000, -10000)
        capture.dropped.return_value = 0
        sender = StereoSend(audio, capture)
        self.assertFalse(sender.active)
        capture.start.assert_not_called()
        sender.gain = 0.5
        sender.start(4)
        self.assertTrue(sender.active)
        out = bytearray(8)
        audio.RawOutputStream.call_args.kwargs["callback"](out, 2, None, None)
        self.assertEqual(struct.unpack("<4h", out), (5000, -5000, 0, 0))
        self.assertAlmostEqual(sender.level.db, -19.34, places=1)
        sender.gain = 0
        for _ in range(150):
            sender._render(bytearray(3840), 960, None, None)
        self.assertEqual(sender.level.db, -100)
        sender.stop()
        sender.stop()
        capture.stop.assert_called_once()
        self.assertFalse(sender.active)

    def test_failed_start_releases_loopback(self):
        audio, capture = Mock(), Mock()
        audio.RawOutputStream.return_value.start.side_effect = OSError("busy")
        sender = StereoSend(audio, capture)
        with self.assertRaises(OSError):
            sender.start(1)
        capture.stop.assert_called_once()
        audio.RawOutputStream.return_value.close.assert_called_once()
        self.assertFalse(sender.active)


@unittest.skipUnless(sys.platform == "win32", "Windows audio APIs")
class ConsoleTests(unittest.TestCase):
    def test_missing_playback_endpoint_stops_preview_and_share(self):
        from types import SimpleNamespace

        from audio_tower.qtui.console import Console

        desk = Mock(closed=False, refresh_at=float("inf"), cable=1)
        desk.preview.active = desk.preview.stream.active = True
        desk.preview.target = "Phones"
        desk.stereo.active = True
        desk.stereo.healthy.return_value = True
        desk.app.dual = False
        desk.endpoints.items = {
            "source": SimpleNamespace(name="CABLE Output", capture=True),
            "phones": SimpleNamespace(name="Phones", capture=False),
        }
        Console.tick(desk)
        desk.stop_preview.assert_called_once_with(restore=False)
        desk.stereo.stop.assert_called_once()
        desk.render.assert_called_once()

    def test_device_changes_only_on_apply_and_detached_device_is_rejected(self):
        from unittest.mock import patch

        from audio_tower.platforms.windows.endpoints import Endpoint

        row = Endpoint("USB", False, None, 21)
        with patch("audio_tower.platforms.windows.endpoints.call") as call:
            row.apply(43, True)
            self.assertEqual([args.args[1] for args in call.call_args_list], [7, 14])
            self.assertAlmostEqual(call.call_args_list[0].args[2].value, 0.43)
            row.apply(21, False)  # dragged back before the next sample: still sent
            self.assertEqual([args.args[1] for args in call.call_args_list], [7, 14, 7, 14])
            row.volume = None
            with self.assertRaises(OSError):
                row.apply(80, False)
            self.assertEqual(call.call_count, 4)

    def test_default_endpoint_uses_policy_config_for_console_and_multimedia(self):
        from unittest.mock import patch

        from audio_tower.platforms.windows import endpoints

        with patch.object(endpoints.ole, "CoCreateInstance", return_value=0) as create, \
                patch.object(endpoints, "call") as call, patch.object(endpoints, "release"):
            endpoints.set_default("{0.0.0.00000000}.{abc}")
        clsid, iid = create.call_args.args[0], create.call_args.args[3]
        self.assertEqual(bytes(clsid), bytes(endpoints.guid("870AF99C-171D-4F9E-AF0D-E63DF40C2BC9")))
        self.assertEqual(bytes(iid), bytes(endpoints.guid("F8679F50-850A-41CF-9C72-430F290290C8")))
        self.assertEqual([(a.args[1], a.args[2].value, a.args[3].value) for a in call.call_args_list],
                         [(13, "{0.0.0.00000000}.{abc}", 0), (13, "{0.0.0.00000000}.{abc}", 1)])

    def test_no_browser_never_falls_back_to_system_capture(self):
        from unittest.mock import patch

        from audio_tower.platforms.windows.chrome import ChromeCapture

        with patch("audio_tower.platforms.windows.chrome.chrome_window", side_effect=OSError("closed")), \
                patch("audio_tower.tune.native._load") as lib:
            capture = ChromeCapture()
            with self.assertRaises(OSError):
                capture.start()
            lib.return_value.ta_loopback_start.assert_not_called()
            lib.return_value.ta_loopback_start_process.assert_not_called()


class BoosterControls(unittest.TestCase):
    def test_gain_is_separate_from_session_and_preserves_other_boosts(self):
        from audio_tower.core.meter_text import db_label
        from audio_tower.platforms.windows.booster import Controls

        controls = Controls()
        self.assertIsNone(controls.take()["Settings"])
        controls.session("chrome", percent=36)
        controls.session("chrome", muted=True)
        controls.boost("chrome", 175)
        controls.boost("music", 230)
        payload = controls.take()
        self.assertEqual(payload["Changes"], [{"Key": "chrome", "Percent": 36, "Mute": True}])
        self.assertEqual(payload["Settings"]["Apps"]["chrome"]["Percent"], 175)
        controls.boost("chrome", 100)
        self.assertEqual(list(controls.take()["Settings"]["Apps"]), ["music"])
        self.assertEqual(controls.take()["Changes"], [])
        self.assertEqual(db_label(None), "측정 대기")
        self.assertEqual(db_label(-100), "무음")
        self.assertEqual(db_label(-12.35), "-12.3 dBFS")


class HostPollingTests(unittest.TestCase):
    def test_idle_scan_wait_is_interruptible_by_audio_controls_and_close(self):
        from unittest.mock import patch

        from audio_tower.platforms.windows.booster import AudioHost

        with patch("audio_tower.platforms.windows.booster.threading.Thread"):
            host = AudioHost()
        host.set_active(False)
        self.assertGreater(host.interval, 1)
        for change in (lambda: host.controls.configure("output"),
                       lambda: host.controls.boost("app", 120),
                       lambda: host.controls.session("app", 55),
                       lambda: host.set_active(True), host.close):
            host.wake.clear()
            change()
            self.assertTrue(host.wake.is_set())
        self.assertLess(host.interval, .3)
