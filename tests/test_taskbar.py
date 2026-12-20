"""The 상태 ring on the taskbar button (qtui.taskbar, platforms/windows/taskbar.py): the badge
mirrors the sidebar's status ring, is only set when it changes, and never troubles the tick."""

import os
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication, QWidget
except ImportError:  # pragma: no cover - the Qt view needs PySide6
    QApplication = None


class FakeTaskbar:
    def __init__(self, ok=True):
        self.calls, self.ok = [], ok

    def icon_size(self, _hwnd):
        return 24

    def overlay(self, hwnd, hicon, words):
        self.calls.append((hicon, words))
        return self.ok


@unittest.skipIf(QApplication is None, "PySide6 required")
class TaskbarBadgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def badge(self, service):
        from audio_tower.qtui.taskbar import TaskbarStatus

        window = QWidget()
        self.addCleanup(window.deleteLater)
        badge = TaskbarStatus(window, service)
        badge.enabled = True  # as on Windows' own platform plugin
        return badge

    def test_the_badge_is_the_status_ring_in_its_colour_on_a_ground_coin(self):
        from PySide6.QtGui import QColor

        from audio_tower.qtui import theme
        from audio_tower.qtui.taskbar import ROLES, overlay_image

        for size in (16, 20, 24, 32):
            for role in ROLES:
                image = overlay_image(role, size)
                self.assertEqual((image.width(), image.height()), (size, size))
                middle = size // 2
                self.assertEqual(QColor(image.pixel(middle, middle)).name(), theme.BG,
                                 "the ring's hole is the window ground")
                ring = QColor(image.pixel(middle, round(size * 2.5 / 16)))  # mid-stroke, top
                self.assertEqual(ring.name(), theme.ROLE_COLORS[role], (role, size))
                self.assertEqual(QColor.fromRgba(image.pixel(0, 0)).alpha(), 0, "round, not square")

    def test_badge_colours_follow_the_status_ring_states(self):
        from audio_tower.qtui.shell import status_ring
        from audio_tower.qtui.taskbar import ROLES

        cases = {(True, True, True, False): "record",   # recording outranks sending
                 (False, True, True, False): "virtual",  # Discord hears my voice
                 (False, False, True, False): "voice",   # I only hear it
                 (False, False, False, True): "listen",  # final listen alone
                 (False, False, False, False): None}     # nothing live: no badge
        for args, role in cases.items():
            self.assertEqual(status_ring(*args)[0], role, args)
            self.assertTrue(role is None or role in ROLES)
        self.assertEqual(status_ring(False, False, False, False, fault=True)[0], "record")

    def test_set_only_when_the_ring_or_its_sentence_changes(self):
        service = FakeTaskbar()
        badge = self.badge(service)
        with patch("audio_tower.qtui.taskbar.icon_handle", side_effect=lambda image: image.width()):
            badge.show(None, "마이크와 공유 꺼짐")
            self.assertEqual(service.calls, [], "nothing live and nothing shown: no call")
            for _ in range(3):  # every tick says the same: one call
                badge.show("virtual", "목소리를 듣고 가상 마이크로 보내는 중")
            self.assertEqual(service.calls, [(24, "목소리를 듣고 가상 마이크로 보내는 중")])
            badge.show("voice", "목소리를 듣는 장치로 듣는 중")
            badge.show("chrome", "not a status role")  # any other role has no badge
            self.assertEqual(service.calls[-1], (0, ""))
            badge.show(None, "마이크와 공유 꺼짐")
            self.assertEqual(len(service.calls), 3)
            badge.show("record", "녹음 중, 목소리를 듣는 장치로 듣는 중")
            badge.close()
            self.assertEqual(service.calls[-1], (0, ""), "closing takes the badge off")

    def test_a_refusing_or_broken_taskbar_is_retried_later_and_never_raises(self):
        from audio_tower.qtui import taskbar

        service = FakeTaskbar(ok=False)
        badge = self.badge(service)
        clock = [100.0]
        with patch("audio_tower.qtui.taskbar.icon_handle", return_value=7), \
                patch.object(taskbar.time, "monotonic", side_effect=lambda: clock[0]):
            badge.show("virtual", "보내는 중")
            badge.show("virtual", "보내는 중")
            self.assertEqual(len(service.calls), 1, "not again before RETRY_S")
            clock[0] += taskbar.RETRY_S
            service.ok = True
            badge.show("virtual", "보내는 중")
            self.assertEqual(len(service.calls), 2)
            self.assertEqual(badge.shown, ("virtual", "보내는 중"))
            service.overlay = lambda *_: 1 / 0  # a taskbar gone wrong mid-way
            clock[0] += taskbar.RETRY_S
            badge.show("record", "녹음 중")  # no exception reaches the tick
            self.assertEqual(badge.shown, ("virtual", "보내는 중"))

    def test_off_windows_or_without_a_taskbar_it_does_nothing(self):
        from audio_tower.qtui.taskbar import TaskbarStatus

        window = QWidget()
        self.addCleanup(window.deleteLater)
        service = FakeTaskbar()
        self.assertFalse(TaskbarStatus(window, None).enabled)
        offscreen = TaskbarStatus(window, service)  # the offscreen plugin has no taskbar
        self.assertFalse(offscreen.enabled)
        offscreen.show("virtual", "보내는 중")
        offscreen.close()
        self.assertEqual(service.calls, [])

    def test_the_console_status_feeds_the_badge(self):
        from types import SimpleNamespace

        from audio_tower.qtui.console import Console

        desk = object.__new__(Console)
        shown = []
        desk.sidebar = SimpleNamespace(show_status=lambda *a: None)
        desk.toolbar = SimpleNamespace(show_status=lambda *a: None)
        desk.badge = SimpleNamespace(show=lambda role, words: shown.append((role, words)))
        desk._status("목소리를 듣고 가상 마이크로 보내는 중\n앱 증폭 중", "virtual", "virtual", .4)
        desk._status("목소리를 듣는 장치로 듣는 중\n녹음 중 00:12", "quiet", "record", .4,
                     more_tone="red")
        desk._status("Windows 장치를 읽지 못했습니다. 연결을 확인하세요", "red")
        self.assertEqual(shown, [("virtual", "목소리를 듣고 가상 마이크로 보내는 중"),
                                 ("record", "녹음 중, 목소리를 듣는 장치로 듣는 중"),
                                 ("record", "Windows 장치를 읽지 못했습니다. 연결을 확인하세요")])


@unittest.skipUnless(sys.platform == "win32", "the Windows taskbar")
class WindowsTaskbarTests(unittest.TestCase):
    def test_calls_never_raise_and_a_missing_taskbar_says_no(self):
        from audio_tower.platforms.windows.taskbar import Taskbar

        taskbar = Taskbar()
        self.addCleanup(taskbar.close)
        self.assertGreaterEqual(taskbar.icon_size(0), 16)
        self.assertIsInstance(taskbar.overlay(0, 0, ""), bool)  # no window: clearing nothing
        gone = Taskbar()
        gone.broken = True  # CoCreateInstance or HrInit failed (no Explorer)
        self.assertFalse(gone.overlay(0, 0, "보내는 중"))


if __name__ == "__main__":
    unittest.main()
