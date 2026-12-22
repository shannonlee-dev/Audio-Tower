"""Shared Qt pieces: the focus ring shows only when focus came from the keyboard."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget
except ImportError:  # pragma: no cover - the Windows venv has PySide6
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 required")
class FocusRingTests(unittest.TestCase):
    def setUp(self):
        from audio_tower.qtui import theme
        from audio_tower.qtui.kit import Combo, Root, pill

        self.qt = QApplication.instance() or QApplication([])
        theme.apply(self.qt)
        self.root = Root()
        self.addCleanup(self.root.destroy)
        body = QWidget()
        row = QHBoxLayout(body)
        self.tab, self.other, self.combo = pill("소리 길"), pill("앱별 믹서"), Combo()
        for widget in (self.tab, self.other, self.combo):
            row.addWidget(widget)
        self.root.setCentralWidget(body)

    def focus(self, widget, kind, reason):
        """Deliver a focus event as Qt does: through the application's event filters."""
        QApplication.sendEvent(widget, QFocusEvent(kind, reason))

    def test_only_keyboard_focus_draws_the_ring(self):
        from audio_tower.qtui.kit import key_focus

        In, Out = QEvent.Type.FocusIn, QEvent.Type.FocusOut
        R = Qt.FocusReason
        # Showing the window focuses the first tab: no ring, or it would look selected.
        self.focus(self.tab, In, R.ActiveWindowFocusReason)
        self.assertNotEqual(self.tab.property("keyfocus"), "true")
        self.focus(self.tab, Out, R.TabFocusReason)
        self.focus(self.other, In, R.TabFocusReason)
        self.assertEqual(self.other.property("keyfocus"), "true")
        self.assertEqual(self.tab.property("keyfocus"), "false")
        # Leaving and returning with the window keeps the ring where the keyboard put it.
        self.focus(self.other, Out, R.ActiveWindowFocusReason)
        self.focus(self.other, In, R.ActiveWindowFocusReason)
        self.assertEqual(self.other.property("keyfocus"), "true")
        # A mouse click on the combo takes focus without a ring.
        self.focus(self.other, Out, R.MouseFocusReason)
        self.focus(self.combo, In, R.MouseFocusReason)
        self.assertEqual(self.other.property("keyfocus"), "false")
        self.assertEqual(self.combo.property("keyfocus"), "false")
        self.assertFalse(key_focus(self.combo))

    def test_a_pill_off_for_a_reason_keeps_its_tab_stop(self):
        """Qt skips disabled widgets on Tab: a pill that is off for a reason leaves a stand-in
        in its place that says the reason, and hands focus back once the pill works."""
        from audio_tower.qtui.kit import set_on

        self.root.show()
        for _ in range(5):
            self.qt.processEvents()
        why = "출력 장치를 찾지 못했습니다."
        set_on(self.other, False, enabled=False, why=why)
        self.qt.processEvents()
        stand_in = self.other._reason
        self.assertFalse(stand_in.isHidden())
        self.assertEqual(stand_in.geometry(), self.other.geometry())
        self.assertEqual(stand_in.accessibleName(), "앱별 믹서")
        self.assertEqual(stand_in.accessibleDescription(), why)
        self.assertEqual(self.tab.nextInFocusChain(), self.other)
        self.assertEqual(self.other.nextInFocusChain(), stand_in)
        self.assertTrue(stand_in.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        stand_in.setFocus(Qt.FocusReason.TabFocusReason)
        self.qt.processEvents()
        focused = QApplication.focusWidget() is stand_in
        set_on(self.other, False, enabled=True, why="")
        self.qt.processEvents()
        self.assertTrue(stand_in.isHidden())
        if focused:  # the offscreen platform may give the window no focus
            self.assertIs(QApplication.focusWidget(), self.other)
        # A pill that is off with no reason has nothing to say: no stop of its own.
        set_on(self.other, False, enabled=False, why="")
        self.assertTrue(stand_in.isHidden())

    def test_every_ctrl_letter_the_controller_knows_comes_through_the_window(self):
        """A real key press goes through the window's event filter to the controller: by the
        letter, and (Korean input mode) by the Windows virtual key when the letter is hidden."""
        from PySide6.QtGui import QKeyEvent

        from audio_tower.qtui import kit

        keys = patch.object(kit, "NATIVE_KEYS", kit.WINDOWS_KEYS)
        keys.start()
        self.addCleanup(keys.stop)
        seen = []
        self.root.bind("<Control-KeyPress>", lambda event: seen.append(event.keycode) or "break")
        control = Qt.KeyboardModifier.ControlModifier
        known = {"R": 82, "S": 83, "P": 80, "O": 79, "T": 84, "N": 78, "U": 85, "I": 73, "K": 75,
                 "J": 74, "8": 56, "9": 57, "F": 70}  # ui.controller.on_control_shortcut's table
        for letter, code in known.items():
            seen.clear()
            # As the keyboard sends it in English mode: the letter, and its virtual key.
            press = QKeyEvent(QEvent.Type.KeyPress, getattr(Qt.Key, f"Key_{letter}"), control,
                              0, code, 0, letter.lower())
            self.assertTrue(QApplication.sendEvent(self.tab, press), letter)
            # In Korean mode the IME hides the letter (ㄹ for F); only the virtual key is left.
            hidden = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_unknown, control, 0, code, 0, "ㄹ")
            self.assertTrue(QApplication.sendEvent(self.tab, hidden), letter)
            self.assertEqual(seen, [code, code], letter)
        # Ctrl+Shift and AltGr (Ctrl+Alt) letters are not these shortcuts.
        seen.clear()
        for mods in (control | Qt.KeyboardModifier.ShiftModifier, control | Qt.KeyboardModifier.AltModifier):
            QApplication.sendEvent(self.tab, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F, mods, 0, 70, 0, "f"))
        self.assertEqual(seen, [])

    def test_alt_digits_reach_their_binding_by_the_digit_row_only(self):
        """Alt+digit (the tune presets): by the digit row's virtual key, so the Korean IME
        cannot hide it, or by the key itself when synthesized; not with Ctrl or Shift, and
        not from the number pad (Windows' Alt character entry)."""
        from PySide6.QtGui import QKeyEvent

        from audio_tower.qtui import kit

        keys = patch.object(kit, "NATIVE_KEYS", kit.WINDOWS_KEYS)
        keys.start()
        self.addCleanup(keys.stop)
        seen = []
        for n in (1, 7):
            self.root.bind(f"<Alt-Key-{n}>", lambda event, n=n: seen.append(n) or "break")
        alt = Qt.KeyboardModifier.AltModifier
        press = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_7, alt, 0, 0x37, 0, "7")
        self.assertTrue(QApplication.sendEvent(self.tab, press))
        hidden = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_unknown, alt, 0, 0x31, 0, "")
        self.assertTrue(QApplication.sendEvent(self.tab, hidden))
        synthesized = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_1, alt, "1")
        self.assertTrue(QApplication.sendEvent(self.tab, synthesized))
        self.assertEqual(seen, [7, 1, 1])
        for mods, code, key in ((alt | Qt.KeyboardModifier.ControlModifier, 0x31, Qt.Key.Key_1),
                                (alt | Qt.KeyboardModifier.ShiftModifier, 0x31, Qt.Key.Key_1),
                                (alt | Qt.KeyboardModifier.KeypadModifier, 0x61, Qt.Key.Key_1),
                                (alt, 0x32, Qt.Key.Key_2)):  # bound to nothing
            QApplication.sendEvent(self.tab, QKeyEvent(QEvent.Type.KeyPress, key, mods, 0, code, 0, ""))
        self.assertEqual(seen, [7, 1, 1])

    def test_mac_key_codes_are_not_read_as_windows_virtual_keys(self):
        """macOS sends keyboard position codes: Command+R is 0x0F and Option+1 is 0x12, while
        82 (Windows' R) is the number pad's 0 and 0x31 (Windows' 1) the space bar."""
        from PySide6.QtGui import QKeyEvent

        from audio_tower.qtui import kit

        keys = patch.object(kit, "NATIVE_KEYS", kit.MAC_KEYS)
        keys.start()
        self.addCleanup(keys.stop)
        letters, digits = [], []
        self.root.bind("<Control-KeyPress>", lambda event: letters.append(event.keycode) or "break")
        for n in (1, 7):
            self.root.bind(f"<Alt-Key-{n}>", lambda event, n=n: digits.append(n) or "break")
        control, alt = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier

        def send(key, mods, code, text=""):
            return QApplication.sendEvent(
                self.tab, QKeyEvent(QEvent.Type.KeyPress, key, mods, 0, code, 0, text))

        # 두벌식 hides the letter: the position code still finds R and S.
        self.assertTrue(send(Qt.Key.Key_unknown, control, 0x0F, "ㄱ"))
        self.assertTrue(send(Qt.Key.Key_unknown, control, 0x01, "ㄴ"))
        send(Qt.Key.Key_0, control | Qt.KeyboardModifier.KeypadModifier, 82, "0")  # pad 0
        self.assertEqual(letters, [82, 83])
        # Option+1 types ¡ and Option+7 ¶: the digit row's position names the preset.
        self.assertTrue(send(Qt.Key.Key_exclamdown, alt, 0x12, "¡"))
        self.assertTrue(send(Qt.Key.Key_paragraph, alt, 0x1A, "¶"))
        send(Qt.Key.Key_Space, alt, 0x31, " ")  # the space bar, Windows' code for 1
        send(Qt.Key.Key_Tab, alt, 0x30)
        self.assertEqual(digits, [1, 7])

    def test_enter_presses_a_button_moved_onto_as_space_does(self):
        from PySide6.QtTest import QTest

        from audio_tower.qtui import kit

        pressed = []
        button = kit.press_on_enter(kit.pill("되돌리기", lambda: pressed.append(1), parent=self.root))
        QTest.keyClick(button, Qt.Key.Key_Return)
        QTest.keyClick(button, Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier)
        QTest.keyClick(button, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(pressed, [1, 1])

    def test_a_mouse_press_puts_the_keyboard_ring_away(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QMouseEvent

        self.root.show()
        self.root.activateWindow()
        for _ in range(5):
            self.qt.processEvents()
        self.other.setFocus(Qt.FocusReason.TabFocusReason)
        self.qt.processEvents()
        if QApplication.focusWidget() is not self.other:
            self.skipTest("the offscreen platform gave the window no focus")
        self.assertEqual(self.other.property("keyfocus"), "true")
        # Clicking a pill does not move focus off the tab the keyboard reached.
        press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(4, 4), QPointF(4, 4),
                            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                            Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(self.tab, press)
        self.assertEqual(self.other.property("keyfocus"), "false")



@unittest.skipIf(QApplication is None, "PySide6 required")
class EmptyAndErrorTests(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])

    def test_an_empty_list_names_itself(self):
        from audio_tower.qtui.kit import Combo

        combo = Combo()
        self.addCleanup(combo.deleteLater)
        combo.set_empty("출력 장치 없음")
        combo.configure(values=[], state="disabled")
        self.assertEqual(combo.accessibleDescription(), "출력 장치 없음")
        combo.resize(240, 36)
        combo.grab()  # paints the placeholder without raising
        combo.configure(values=["Headphones"], state="readonly")
        self.assertEqual(combo.accessibleDescription(), "")
        self.assertEqual(combo.get(), "")

    def test_errors_read_as_cause_and_action_with_the_raw_text_as_detail(self):
        import wave

        from audio_tower.qtui.dialogs import explain

        action = "장치 연결을 확인하고 다시 시도하세요."
        text, detail = explain(OSError("Windows Audio 0x88890004"), action, log=False)
        self.assertEqual(text, "장치가 분리되었거나 꺼졌습니다.\n" + action)
        self.assertEqual(detail, "Windows Audio 0x88890004")
        text, _ = explain(PermissionError(13, "Access is denied"), action, log=False)
        self.assertIn("권한", text)
        text, _ = explain(wave.Error("file does not start with RIFF id"), action, log=False)
        self.assertIn("WAV", text)
        # The app's own messages are already written for the user.
        text, detail = explain(OSError("Chrome 창을 먼저 열고 다시 켜세요."), action, log=False)
        self.assertEqual((text, detail), ("Chrome 창을 먼저 열고 다시 켜세요.", ""))
        text, detail = explain(OSError("저지연 모니터를 시작할 수 없습니다.\nWASAPI: busy"), action, log=False)
        self.assertEqual((text, detail), ("저지연 모니터를 시작할 수 없습니다.", "WASAPI: busy"))
        text, detail = explain(RuntimeError("boom"), action, log=False)
        self.assertTrue(text.endswith(action))
        self.assertEqual(detail, "boom")

if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(QApplication is None, "PySide6 required")
class ViewShortcutTests(unittest.TestCase):
    def test_ctrl_number_binds_a_window_shortcut(self):
        from PySide6.QtGui import QKeySequence, QShortcut

        from audio_tower.qtui.kit import Root

        QApplication.instance() or QApplication([])
        root = Root()
        self.addCleanup(root.destroy)
        shown = []
        for n in range(1, 5):
            root.bind(f"<Control-Key-{n}>", lambda _, n=n: shown.append(n))
        keys = {s.key().toString(): s for s in root.findChildren(QShortcut)}
        for n in range(1, 5):
            keys[QKeySequence(f"Ctrl+{n}").toString()].activated.emit()
        self.assertEqual(shown, [1, 2, 3, 4])

    def test_stop_button_is_quiet_idle_and_red_while_busy(self):
        from audio_tower.qtui.console import stop_look
        from audio_tower.qtui.kit import pill

        QApplication.instance() or QApplication([])
        button = pill("모두 중지")
        stop_look(button, busy=False, undo=False)
        self.assertEqual(button.property("quiet"), "true")
        stop_look(button, busy=True, undo=False)
        self.assertEqual((button.property("danger"), button.property("on")), ("true", "true"))
        self.assertEqual(button.property("quiet"), "false")
        stop_look(button, busy=False, undo=True)  # 다시 켜기 stays a plain bordered button
        self.assertEqual(button.property("on"), "false")
        self.assertEqual(button.property("quiet"), "false")


@unittest.skipIf(QApplication is None, "PySide6 required")
class ElidedTests(unittest.TestCase):
    """A device name keeps the end that tells two devices apart; a sentence keeps its start."""

    def setUp(self):
        from audio_tower.qtui import theme

        self.qt = QApplication.instance() or QApplication([])
        theme.apply(self.qt)

    def label(self, text, **options):
        from audio_tower.qtui.app_mixer import Elided

        label = Elided(**options)
        self.addCleanup(label.deleteLater)
        label.resize(110, 20)
        label.configure(text=text)
        return label

    def test_device_names_are_cut_in_the_middle(self):
        name = "CABLE Input (VB-Audio Virtual Cable)"
        label = self.label(name, mode=Qt.TextElideMode.ElideMiddle)
        shown = label.text()
        self.assertIn("…", shown)
        self.assertTrue(shown.startswith("CABLE"), shown)
        self.assertTrue(shown.endswith("Cable)"), shown)
        self.assertEqual(label.toolTip(), name)  # the whole name when cut

    def test_sentences_still_end_in_an_ellipsis(self):
        label = self.label("마이크를 켜면 선택한 곳으로 보냅니다. 녹음실에서 음정 효과를 바꿀 수 있습니다.")
        self.assertTrue(label.text().endswith("…"), label.text())

    def test_a_name_that_fits_has_no_tooltip(self):
        label = self.label("스피커", mode=Qt.TextElideMode.ElideMiddle)
        self.assertEqual((label.text(), label.toolTip()), ("스피커", ""))

    def test_a_list_too_long_is_summed_up_instead_of_cut(self):
        whole = "내 목소리, Chrome, Spotify, Discord"
        label = self.label(whole)
        label.configure(brief="앱 3개")
        self.assertEqual((label.text(), label.toolTip()), ("앱 3개", whole))
        from audio_tower.qtui.app_mixer import Elided

        wide = Elided()  # room for the whole list: the list itself
        self.addCleanup(wide.deleteLater)
        wide.resize(600, 20)
        wide.configure(text=whole, brief="앱 3개")
        self.assertEqual((wide.text(), wide.toolTip()), (whole, ""))


class IdleKnobTests(unittest.TestCase):
    def test_a_disabled_switch_draws_the_bundled_idle_ring(self):
        from pathlib import Path

        from audio_tower.qtui import theme

        for on, cx in ((True, 27), (False, 11)):
            path = Path(theme.idle_knob(on))
            # Shipped beside knob-on.svg (AudioTower.spec bundles assets/icons/*.svg).
            self.assertEqual(path.parent, theme.asset("icons"))
            svg = path.read_text(encoding="utf-8")
            self.assertIn(f'cx="{cx}"', svg)
            self.assertIn(f'fill="{theme.IDLE_RING}"', svg)
            self.assertIn(path.as_posix(), theme.stylesheet())

    def test_a_disabled_combo_draws_the_faint_chevron(self):
        from audio_tower.qtui import theme

        # Same geometry as chevron.svg, in FAINT like the disabled combo's text, and shipped
        # beside it (AudioTower.spec bundles assets/icons/*.svg).
        path = theme.CHEVRON_DISABLED
        self.assertEqual(path.parent, theme.CHEVRON.parent)
        svg = path.read_text(encoding="utf-8")
        self.assertIn(f'stroke="{theme.FAINT}"', svg)
        self.assertEqual(svg.replace(theme.FAINT, theme.QUIET),
                         theme.CHEVRON.read_text(encoding="utf-8"))
        self.assertIn(f'QComboBox::down-arrow:disabled {{ image: url("{path.as_posix()}"); }}',
                      theme.stylesheet())

    def test_disabled_buttons_keep_their_box_on_a_card(self):
        from audio_tower.qtui import theme

        # One recipe for push and popup buttons (the presets draw the same alphas): white at
        # a low alpha, so the box dims relative to its surface and never melts into a card.
        off = (f"background: {theme.rgba(theme.WHITE, theme.DISABLED_FILL)}; "
               f"border-color: {theme.rgba(theme.WHITE, theme.DISABLED_EDGE)};")
        sheet = theme.stylesheet()
        for rule in ("QPushButton:disabled", 'QPushButton[on="true"]:disabled', "QComboBox:disabled"):
            self.assertIn(f"{rule} {{ color: {theme.FAINT}; {off} }}", sheet)

        def level(alpha, ground):
            return int(theme.mix(ground, theme.WHITE, alpha)[1:3], 16)

        card, raised = int(theme.CARD[1:3], 16), int(theme.RAISED[1:3], 16)
        fill, edge = level(theme.DISABLED_FILL, theme.CARD), level(theme.DISABLED_EDGE, theme.CARD)
        self.assertLess(card, fill)        # a step over the card ...
        self.assertLess(fill, raised)      # ... and under the control at rest
        self.assertGreaterEqual(edge - card, 12)  # the edge reads, as a card's EDGE on BG


@unittest.skipIf(QApplication is None, "PySide6 required")
class MacPartsTests(unittest.TestCase):
    """The Mac world's shared parts: one dB scale for every ring, three ring sizes, a switch
    that shows the model rather than the last click, a sidebar that folds."""

    def setUp(self):
        from audio_tower.qtui import theme

        self.qt = QApplication.instance() or QApplication([])
        theme.apply(self.qt)

    def test_every_ring_reads_one_db_scale_at_three_sizes(self):
        from audio_tower.qtui.kit import RING_FLOOR, Ring, peak_fraction, ring_fraction

        self.assertEqual(ring_fraction(None), 0.0)
        self.assertEqual(ring_fraction(RING_FLOOR - 10), 0.0)
        self.assertEqual(ring_fraction(0), 1.0)
        self.assertAlmostEqual(ring_fraction(-30), 0.5)
        self.assertAlmostEqual(peak_fraction(10 ** (-30 / 20)), 0.5)
        for size in (14, 44, 220):
            ring = Ring(size, "voice", name="내 목소리 레벨", label=True)
            self.addCleanup(ring.deleteLater)
            ring.set_db(-18)
            self.assertEqual(ring.size, size)
            self.assertAlmostEqual(ring.fraction, ring_fraction(-18))
            self.assertEqual(ring.accessibleDescription(), "-18 dB")
            ring.grab()  # paints without raising
        with self.assertRaises(ValueError):
            Ring(30)

    def test_a_switch_with_an_action_waits_for_the_model(self):
        from audio_tower.qtui.kit import Switch

        pressed = []
        switch = Switch("최종 입력 듣기", lambda: pressed.append(True))
        self.addCleanup(switch.deleteLater)
        switch.click()
        self.assertEqual(pressed, [True])
        self.assertFalse(switch.isChecked())  # nothing started yet: the knob stays
        switch.show_state(True)
        self.assertTrue(switch.isChecked())
        switch.show_state(False, enabled=False, why="VB-CABLE이 없습니다.")
        self.assertEqual(switch.toolTip(), "VB-CABLE이 없습니다.")

    def test_the_sidebar_names_each_view_and_folds_to_glyphs(self):
        from types import SimpleNamespace

        from audio_tower.qtui import theme
        from audio_tower.qtui.shell import COMPACT, Sidebar

        shown = []
        owner = SimpleNamespace(**{name: (lambda n=name: shown.append(n)) for name in
                                   ("show_map", "show_mixer", "show_video", "show_studio")})
        views = (("map", "소리 길", "show_map"), ("mixer", "앱별 믹서", "show_mixer"),
                 ("video", "녹화 소리", "show_video"), ("studio", "녹음실", "show_studio"))
        bar = Sidebar(views, owner)
        self.addCleanup(bar.deleteLater)
        self.assertEqual(bar.width(), theme.SIDEBAR_WIDTH)
        self.assertEqual(bar.items["map"].toolTip(), "소리 길 (Ctrl+1)")
        bar.items["studio"].click()
        self.assertEqual(shown, ["show_studio"])
        bar.show_status("목소리를 듣고 가상 마이크로 보내는 중\n앱 증폭 중", "virtual", "virtual", .5)
        self.assertEqual((bar.status.text(), bar.more.full()),
                         ("목소리를 듣고 가상 마이크로 보내는 중", "앱 증폭 중"))
        self.assertEqual(bar.ring.role, "virtual")
        # The footer keeps its height whatever it says: a second line never moves 상태.
        height = bar.words.height()
        bar.show_status("마이크와 공유 꺼짐", "quiet")
        self.assertEqual(bar.words.height(), height)
        self.assertEqual(bar.more.full(), "")
        bar.show_status("목소리를 듣고 Chrome과 함께 보내는 중\n녹음 중 00:02", "virtual", "record", .5,
                        more_tone="red")
        self.assertEqual(bar.words.height(), height)
        self.assertEqual(bar.more.property("tone"), "red")
        self.assertNotEqual(bar.status.property("tone"), "red")
        bar.set_compact(True)
        self.assertEqual(bar.width(), COMPACT)
        self.assertTrue(bar.status.isHidden())
        self.assertEqual(bar.items["map"].accessibleName(), "소리 길")  # still named
        self.assertIn("녹음 중 00:02", bar.ring.toolTip())

    def test_key_finding_off_its_page_shows_on_its_row(self):
        """키 찾기 listening on another page, or its answer not seen yet: a 14 px apps-blue
        ring on its row (in the glyph's place on the rail), said in the status's
        description; nothing in the row moves."""
        from types import SimpleNamespace

        from audio_tower.qtui.shell import Sidebar

        owner = SimpleNamespace(show_map=lambda: None, show_keyfind=lambda: None)
        bar = Sidebar((("map", "소리 길", "show_map"), ("keyfind", "키 찾기", "show_keyfind")), owner)
        self.addCleanup(bar.deleteLater)
        bar.resize(bar.width(), 600)
        bar.show()
        QApplication.processEvents()
        row = bar.items["keyfind"]
        ring = row.busy_ring
        place = row.geometry()
        self.assertTrue(ring.isHidden())
        bar.show_status("마이크와 공유 꺼짐", "quiet")
        bar.set_finding("listening", .4)
        self.assertFalse(ring.isHidden())
        self.assertEqual((ring.size, ring.role, ring.target), (14, "chrome", .4))
        self.assertEqual(ring.geometry().right(), row.width() - 11)  # at the row's end
        self.assertEqual(row.accessibleDescription(), "키 찾는 중")
        self.assertIn("키 찾는 중", row.toolTip())
        self.assertEqual(bar.ring.accessibleDescription(), "마이크와 공유 꺼짐\n키 찾는 중")
        bar.set_finding("answer")
        self.assertEqual(ring.target, 1.0)  # closed: an answer waits
        self.assertEqual(bar.status.accessibleDescription(), "마이크와 공유 꺼짐\n키 찾기 결과 있음")
        bar.set_compact(True)
        QApplication.processEvents()
        self.assertEqual(ring.geometry().center().x(), row.rect().center().x())  # the glyph's place
        bar.set_finding(None)
        self.assertTrue(ring.isHidden())
        self.assertEqual((row.accessibleDescription(), row.toolTip()), ("", "키 찾기 (Ctrl+2)"))
        self.assertEqual(bar.ring.accessibleDescription(), "마이크와 공유 꺼짐")
        bar.set_compact(False)
        QApplication.processEvents()
        self.assertEqual(row.geometry(), place)


@unittest.skipIf(QApplication is None, "PySide6 required")
class MotionTests(unittest.TestCase):
    """Rings sweep to their level on the shared frame clock (quick up, slow down) and stop
    asking for frames once there; without motion, or off screen, they are set at once. A
    switch's knob slides; an alert's default button is the rightmost."""

    def setUp(self):
        from unittest.mock import patch

        from audio_tower.qtui import kit, theme

        self.qt = QApplication.instance() or QApplication([])
        theme.apply(self.qt)
        self.kit = kit
        self.now = [1000.0]
        for patcher in (patch.object(kit.time, "monotonic", lambda: self.now[0]),
                        patch("audio_tower.qtui.theme.motion", return_value=True)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.window = QWidget()
        self.window.resize(300, 300)
        self.window.show()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)

    def frames(self, seconds, frame=0.016):
        """Run the shared clock's frames over a stretch of (fake) time."""
        end = self.now[0] + seconds
        while self.now[0] < end - 1e-9:
            self.now[0] += frame
            self.kit.clock().frame()

    def ring(self, size=44, role="voice"):
        ring = self.kit.Ring(size, role, parent=self.window)
        ring.show()
        return ring

    def test_a_ring_eases_to_its_level_and_settles(self):
        ring = self.ring()
        ring.set_fraction(.8)
        self.assertEqual(ring.fraction, 0.0)  # nothing jumps
        self.assertTrue(ring.motion.isActive())
        self.assertTrue(self.kit.clock().timer.isActive())
        self.frames(.016)
        self.assertGreater(ring.fraction, 0.0)
        self.assertLess(ring.fraction, .8)
        self.frames(.084)
        self.assertGreater(ring.fraction, .8 * .95)  # attack: there in about 80 ms
        self.frames(.1)
        self.assertEqual(ring.fraction, .8)
        self.assertFalse(ring.motion.isActive())  # settled: no more frames
        self.assertFalse(self.kit.clock().timer.isActive())
        # The fall is slower than the rise, and settles too.
        ring.set_fraction(0.0)
        self.frames(.1)
        self.assertGreater(ring.fraction, .25)
        self.frames(.6)
        self.assertEqual(ring.fraction, 0.0)
        self.assertFalse(ring.motion.isActive())
        self.assertFalse(self.kit.clock().timer.isActive())

    def test_the_record_ring_sweeps_in_once(self):
        ring = self.ring(220, "record")
        ring.set_fraction(1.0, sweep=True)
        self.frames(.176)
        self.assertGreater(ring.fraction, .8)  # cubic ease-out: most of it early
        self.assertLess(ring.fraction, .95)
        ring.set_fraction(1.0, sweep=True)  # the frame timer asks again: the sweep goes on
        self.frames(.2)
        self.assertEqual(ring.fraction, 1.0)
        self.assertFalse(ring.motion.isActive())

    def test_reduced_motion_and_hidden_rings_are_set_at_once(self):
        from unittest.mock import patch

        ring = self.ring()
        with patch("audio_tower.qtui.theme.motion", return_value=False):
            ring.set_fraction(.6)
            self.assertEqual(ring.fraction, .6)
            ring.set_fraction(1.0, sweep=True)
            self.assertEqual(ring.fraction, 1.0)
            self.assertFalse(ring.motion.isActive())
        ring.set_fraction(.2)
        self.assertTrue(ring.motion.isActive())
        ring.hide()  # leaving the screen mid-way: it is simply there
        self.assertEqual(ring.fraction, .2)
        self.assertFalse(ring.motion.isActive())
        ring.set_fraction(.7)
        self.assertEqual(ring.fraction, .7)

    def test_the_ready_track_reads_apart_from_the_idle_one(self):
        from PySide6.QtGui import QColor

        from audio_tower.qtui import theme

        ready, idle = QColor(self.kit.READY_TRACK), QColor(theme.TRACK)
        disabled = QColor(self.kit.DISABLED_TRACK)
        self.assertGreater(ready.lightness(), idle.lightness() + 12)
        self.assertGreater(idle.lightness(), disabled.lightness() + 12)
        self.assertLess(ready.lightness(), QColor(theme.IDLE_RING).lightness())
        ring = self.ring(220, theme.TEXT)
        ring.set_track(self.kit.READY_TRACK)
        ring.grab()  # paints without raising
        # The record ring ready reads as my voice (a green track), apart from the grey one
        # that cannot record.
        voice, off = QColor(self.kit.VOICE_TRACK), QColor(self.kit.DISABLED_TRACK)
        self.assertGreater(voice.green() - voice.red(), 25)
        self.assertLess(abs(off.green() - off.red()), 6)
        self.assertGreater(QColor(self.kit.VOICE_TRACK_HOVER).lightness(), voice.lightness())

    def test_a_switch_knob_slides_to_the_state(self):
        switch = self.kit.Switch("", None, parent=self.window)
        switch.show()
        self.assertEqual(switch.knob, 0.0)
        switch.blockSignals(True)  # the studio's Check follows its Var this way
        switch.setChecked(True)
        switch.blockSignals(False)
        switch.grab()  # the paint notices the new state and starts the slide
        self.assertTrue(switch.motion.isActive())
        self.frames(.064)
        self.assertGreater(switch.knob, 0.0)
        self.assertLess(switch.knob, 1.0)
        self.frames(.12)
        self.assertEqual(switch.knob, 1.0)
        self.assertFalse(switch.motion.isActive())

    def test_an_alert_puts_its_default_button_rightmost(self):
        from PySide6.QtWidgets import QPushButton

        from audio_tower.qtui.dialogs import Sheet

        def order(sheet):
            row = sheet.row
            return [row.itemAt(i).widget().text() for i in range(row.count())
                    if isinstance(row.itemAt(i).widget(), QPushButton)]

        for primary_first in (True, False):
            sheet = Sheet(self.window, "테이크 삭제", "이 테이크를 휴지통으로 보내시겠습니까?", "warning")
            self.addCleanup(sheet.deleteLater)
            if primary_first:  # the delete question: 취소 is the default
                no = sheet.add("취소", False, primary=True)
                sheet.add("휴지통으로 보내기", True, danger=True)
            else:
                sheet.add("휴지통으로 보내기", True, danger=True)
                no = sheet.add("취소", False, primary=True)
            self.assertEqual(order(sheet), ["휴지통으로 보내기", "취소"])
            self.assertTrue(no.isDefault())
            self.assertIs(sheet.buttons[-1], no)
        sheet = Sheet(self.window, "저장", "저장할까요?", "question", detail="raw")
        self.addCleanup(sheet.deleteLater)
        sheet.add("취소", None)
        sheet.add("아니요", False)
        sheet.add("예", True, primary=True)
        self.assertEqual(order(sheet), ["자세히 보기", "취소", "아니요", "예"])
        width = sheet.more.width()
        sheet._toggle_detail()  # the label names the way back; the button keeps its box
        self.assertEqual(sheet.more.text(), "간단히 보기")
        self.assertEqual(sheet.more.width(), width)

    def test_a_delete_question_defaults_to_no_on_the_right(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QPushButton

        from audio_tower.ui.dialogs import messagebox

        seen = []

        def answer(key):
            sheet = QApplication.activeModalWidget()
            row = sheet.row
            seen.append([(row.itemAt(i).widget().text(), row.itemAt(i).widget().isDefault())
                         for i in range(row.count())
                         if isinstance(row.itemAt(i).widget(), QPushButton)])
            QTest.keyClick(sheet, key)

        for key, expected in ((Qt.Key.Key_Return, False), (Qt.Key.Key_Escape, False)):
            QTimer.singleShot(50, lambda key=key: answer(key))
            self.assertIs(messagebox.askyesno("테이크 삭제", "이 테이크를 휴지통으로 보내시겠습니까?",
                                              parent=self.window, icon="warning", default="no",
                                              yes="휴지통으로 보내기", no="취소"),
                          expected)
        # Named by their actions: the destructive one in red on the left, 취소 the default
        # on the right (Enter and Esc both keep the take).
        self.assertEqual(seen[0], [("휴지통으로 보내기", False), ("취소", True)])
        danger = []
        QTimer.singleShot(50, lambda: (danger.extend(
            b.text() for b in QApplication.activeModalWidget().buttons
            if b.property("danger") == "true"), answer(Qt.Key.Key_Escape)))
        messagebox.askyesno("테이크 삭제", "?", parent=self.window, icon="warning", default="no",
                            yes="휴지통으로 보내기", no="취소")
        self.assertEqual(danger, ["휴지통으로 보내기"])
        QTimer.singleShot(50, lambda: answer(Qt.Key.Key_Return))
        self.assertIs(messagebox.askyesno("확인", "계속할까요?", parent=self.window), True)
        self.assertEqual(seen[-1], [("아니요", False), ("예", True)])


@unittest.skipIf(QApplication is None, "PySide6 required")
class HushTests(unittest.TestCase):
    """A part that waits on a missing device dims into the ground, reads at full while
    pointed at, and comes back whole (no effect left on it) once the device is there."""

    def test_dims_lifts_while_pointed_at_and_comes_back(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QEnterEvent

        from audio_tower.qtui.kit import Hush

        QApplication.instance() or QApplication([])
        part = QWidget()
        self.addCleanup(part.deleteLater)
        hush = Hush(part)
        self.assertFalse(hush.effect.isEnabled())  # at full it costs nothing
        hush.hold(True)  # not on screen: at once, as without motion
        self.assertTrue(hush.effect.isEnabled())
        self.assertAlmostEqual(hush.effect.opacity(), Hush.LEVEL)
        at = QPointF(4, 4)
        QApplication.sendEvent(part, QEnterEvent(at, at, at))
        self.assertFalse(hush.effect.isEnabled())
        QApplication.sendEvent(part, QEvent(QEvent.Type.Leave))
        self.assertAlmostEqual(hush.effect.opacity(), Hush.LEVEL)
        hush.hold(False)
        self.assertFalse(hush.effect.isEnabled())
        self.assertEqual(hush.effect.opacity(), 1.0)

    def test_a_hushed_part_keeps_its_sentence_readable(self):
        """What the part says stays at its own colour; the rest dims with the part."""
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QLabel, QVBoxLayout

        from audio_tower.qtui.kit import Hush

        QApplication.instance() or QApplication([])
        part = QWidget()
        self.addCleanup(part.deleteLater)
        box = QVBoxLayout(part)
        said, other = QLabel("VB-CABLE"), QLabel("VB-CABLE")
        for words in (said, other):
            words.setStyleSheet("color: #98989d; font-size: 30px; font-weight: bold")
            box.addWidget(words)
        part.resize(260, 160)
        part.show()
        QApplication.processEvents()
        Hush(part, (said,)).hold(True)
        image = part.grab().toImage()

        def brightest(words):
            r = words.geometry()
            return max(QColor(image.pixel(x, y)).red()
                       for x in range(r.left(), r.right()) for y in range(r.top(), r.bottom()))

        self.assertEqual(brightest(said), 0x98)
        self.assertLess(brightest(other), 0x98 * .5)
