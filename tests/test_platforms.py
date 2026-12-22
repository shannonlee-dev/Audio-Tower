"""Portable studio contracts. No audio device or user settings required."""
import ast
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]


class PlatformTests(unittest.TestCase):
    def test_common_layers_do_not_import_platform_implementations(self):
        for folder in ("core", "ui", "qtui"):
            for path in (ROOT / "audio_tower" / folder).glob("*.py"):
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    if isinstance(node, ast.ImportFrom):
                        names = (node.module or "").split(".") + [a.name for a in node.names]
                    elif isinstance(node, ast.Import):
                        names = [part for a in node.names for part in a.name.split(".")]
                    else:
                        continue
                    self.assertFalse({"winreg", "winsound", "platforms", "ctypes", "windows"} & set(names),
                                     f"{path}:{node.lineno}")
        self.assertTrue((ROOT / "audio_tower/core/monitor.py").exists())

    def test_core_audio_preserves_device_indices_and_defaults(self):
        from audio_tower.platforms.macos import devices

        audio = Mock()
        audio.query_hostapis.return_value = [dict(name="Core Audio", default_input_device=1,
                                                default_output_device=2)]
        audio.query_devices.return_value = [
            dict(name="BlackHole 2ch", hostapi=0, max_input_channels=2, max_output_channels=2),
            dict(name="Mic", hostapi=0, max_input_channels=1, max_output_channels=0),
            dict(name="Phones", hostapi=0, max_input_channels=0, max_output_channels=2)]
        mics, default = devices.microphone_choices(audio)
        self.assertEqual(default, 1)
        self.assertEqual(mics[0][0], 1)
        outputs, preferred = devices.output_choices(audio, default)
        self.assertEqual(preferred, 2)
        self.assertEqual({i for i, _ in outputs}, {0, 2})
        self.assertEqual(devices.monitor_input(audio, 1), 1)
        self.assertIsNone(devices.stream_settings(audio, 0))
        self.assertTrue(devices.virtual_output("BlackHole 2ch"))
        self.assertFalse(devices.virtual_output("Phones"))

    def test_mac_monitor_asks_for_small_buffers_and_warns_about_speakers(self):
        from audio_tower.platforms.macos import devices as mac
        from audio_tower.platforms.windows import devices as windows

        # PortAudio's "low" is about 120 ms of input on a MacBook: macOS names its request.
        self.assertEqual(mac.monitor_options(), {"latency": (0.005, 0.005), "blocksize": 128})
        self.assertEqual(windows.monitor_options(), {"latency": "low"})
        self.assertTrue(mac.feedback_risk("MacBook Pro Speakers (기본)"))
        self.assertTrue(mac.feedback_risk("MacBook Air 스피커"))
        self.assertFalse(mac.feedback_risk("AirPods Pro"))
        self.assertFalse(mac.feedback_risk("BlackHole 2ch"))
        self.assertFalse(windows.feedback_risk("스피커(Realtek(R) Audio)"))

    def test_shortcuts_are_written_as_the_mac_keyboard_names_them(self):
        from unittest.mock import patch

        from audio_tower.qtui import kit

        with patch.object(kit, "MAC", True):
            self.assertEqual(kit.key_text("녹음 시작 (Ctrl+R)"), "녹음 시작 (⌘R)")
            self.assertEqual(kit.key_text("Alt+1~4"), "⌥1~4")
            self.assertEqual(kit.key_text("Ctrl+Shift+X"), "⇧⌘X")
        with patch.object(kit, "MAC", False):
            self.assertEqual(kit.key_text("녹음 시작 (Ctrl+R)"), "녹음 시작 (Ctrl+R)")

    def test_mac_studio_can_record_and_close_without_windows(self):
        code = """
import sys, time, tempfile, wave
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from test_recorder import FakeAudio
from audio_tower.bootstrap import select_platform
from audio_tower.qtui.kit import Root
from audio_tower.ui.controller import RecorderApp
from audio_tower.qtui import theme
app = QApplication([])
theme.apply(app)
root = Root()
mac = select_platform('darwin')
assert mac.console is None
def wait(condition):
    deadline = time.monotonic()+8
    while not condition():
        app.processEvents()
        time.sleep(.005)
        assert time.monotonic()<deadline
with tempfile.TemporaryDirectory() as tmp, patch.object(mac.desktop, 'desktop_folder', return_value=Path(tmp)), patch.object(mac.desktop, 'settings_file', return_value=Path(tmp)/'settings.json'), patch.object(mac.desktop,'microphone_access_issue',return_value=None), patch('audio_tower.qtui.dialogs.notice') as notice:
    studio = RecorderApp(root,FakeAudio(),platform=mac)
    root.show()
    wait(lambda: studio.state=='idle')
    root.resize(1180, 760)
    app.processEvents()
    row = studio.view.listen_row
    buttons = list(studio.view.preset_buttons.values())
    assert all(row.rect().contains(b.geometry()) for b in buttons)
    assert not any(a.geometry().intersects(b.geometry()) for i, a in enumerate(buttons) for b in buttons[i + 1:])
    assert studio.console is None and not studio.native_audio
    assert not studio.view.both_button.isVisible()
    studio.view.show_level(.9, -21.5, True)
    assert studio.view.voice_db.text() == "목소리 -21.5 dBFS"
    studio.view.show_level(.9, -100, True)
    assert studio.view.voice_db.text() == "목소리 무음"
    studio.view.show_level(0, None, False)
    assert studio.view.voice_db.text() == "목소리 꺼짐"
    studio.start()
    wait(lambda: studio.state=='recording')
    studio.stop()
    wait(lambda: studio.state=='idle')
    assert not notice.called, notice.call_args
    with wave.open(str(studio.last_file),'rb') as wav:
        assert wav.readframes(4).endswith(bytes([222,0]))
    studio.shutdown()
    app.processEvents()
    assert not studio.recorder.thread.is_alive()
if sys.platform != 'win32':
    assert not any(k.startswith('audio_tower.platforms.windows') for k in sys.modules)
"""
        result = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0,'tests')\n"+code],
                                cwd=ROOT, env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
