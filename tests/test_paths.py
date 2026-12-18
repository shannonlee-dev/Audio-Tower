"""The 소리 길 page: cards with level rings and the connectors between them, the summary band,
the Windows device list, and the console's path actions (Qt, offscreen)."""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtWidgets import QApplication
except ImportError:  # pragma: no cover - Qt is only installed in the Windows venv
    QApplication = None

from audio_tower.core.routes import Output, routes


def qt():
    app = QApplication.instance() or QApplication([])
    from audio_tower.qtui import theme
    theme.apply(app)
    return app


def clearance(first, second):
    """The least distance between two sampled connectors (their centrelines)."""
    import math

    def point(px, py, a, b):
        (ax, ay), (bx, by) = a, b
        dx, dy = bx - ax, by - ay
        k = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy) if dx or dy else 0.0
        k = max(0.0, min(1.0, k))
        return math.hypot(ax + k * dx - px, ay + k * dy - py)
    if crossings(first, second, skip=0):
        return 0.0
    return min(min(point(*p, a, b) for a, b in zip(second, second[1:])) for p in first)


def crossings(first, second, skip=4):
    """Where two sampled connectors properly cross, leaving out the ends where connectors
    meet at a card's port."""
    def cross(a, b, c, d):
        def side(p, q, r):
            return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (side(a, b, c) * side(a, b, d) < 0) and (side(c, d, a) * side(c, d, b) < 0)
    one, two = first[skip:-skip], second[skip:-skip]
    return [(a, c) for a, b in zip(one, one[1:]) for c, d in zip(two, two[1:]) if cross(a, b, c, d)]


@unittest.skipIf(QApplication is None, "PySide6 required")
class BoardTests(unittest.TestCase):
    """What the board draws is what the system reports: a connector per real path, each
    sounding output a lit card, each switchable connector its own toggle."""

    def setUp(self):
        qt()
        from audio_tower.qtui.paths import Board
        from audio_tower.qtui.theme import CHROME, LISTEN, VIRTUAL, VOICE
        self.VOICE, self.CHROME, self.VIRTUAL, self.LISTEN = VOICE, CHROME, VIRTUAL, LISTEN
        self.board = Board()
        self.board.resize(1400, self.board.height())
        self.addCleanup(self.board.deleteLater)

    def test_cards_name_both_sides_of_the_interface_and_the_live_boost(self):
        b = self.board
        local = "Main Left/Right(2- MiniFuse 1 Start)"
        devices = {local: Output(local, "MiniFuse 1 Start", "라인 출력", .2, default=True)}
        state = {"Chrome": [dict(Output=local, Peak=.2, Muted=False)],
                 "Apps": [dict(Key="chrome", IsBoosting=True, EffectivePercent=155)]}

        def draw():
            b.draw("MiniFuse 1 Start", local, True, True, False, .2, 0, .1, True, "하드튠",
                   -25.4, -32.5, .2, routes(state, local), True, devices=devices,
                   default_output=local)
        draw()
        voice, lane = b.spot("voice"), b.spot("lane0")
        self.assertEqual(voice.title, "내 목소리")  # the voice card, named by its role
        self.assertEqual(lane.title, "MiniFuse 1 Start")
        self.assertEqual(lane.detail, "내 목소리와 앱 소리, 재생 중")  # Chrome plays there too
        self.assertEqual(lane.listener, "라인 출력")
        self.assertIn("Volume Booster 155%", b.spot("chrome").note)
        running = {seg.key for seg in b.running(self.VOICE)}
        self.assertTrue({"mic", "local"} <= running)
        self.assertTrue(b.segment("virtual").on)
        self.assertEqual(b.segment("virtual").color, self.VIRTUAL)
        self.assertEqual(b.spot("virtual").db, -32.5)
        self.assertEqual(b.spot("virtual").target, "최종 입력 목표 약 -20 dB, 작음")
        self.assertEqual(b.spot("virtual").note, "확인 중")  # who listens: not read yet
        self.assertEqual(b.spot("virtual").detail, "목소리")
        self.assertFalse(b.segment("share").on)
        self.assertEqual(b.segment("share").label, "공유 꺼짐")
        state["Apps"][0]["IsBoosting"] = False
        draw()
        self.assertEqual(b.spot("chrome").note, "")
        state["Receivers"] = ["Discord"]
        b.draw("MiniFuse 1", local, False, False, False, 0, 0, 0, True,
               "", None, -100, 0, routes(state, local), local_muted=True)
        self.assertNotIn("lane0", b.active)  # muted in Windows
        self.assertEqual(b.running(self.VOICE), [])
        self.assertEqual(b.segment("mic").label, "마이크 꺼짐")
        # Chrome reaches Windows only: the play line cannot be switched.
        self.assertEqual([seg.key for seg in b.running(self.CHROME)], [None])
        self.assertEqual(b.spot("virtual").note, "Discord가 듣는 중")
        self.assertEqual(b.spot("virtual").detail, "송출 대기")
        self.assertEqual(b.spot("lane0").detail, "앱 소리, 음소거")  # says why it is dark

    def test_device_names_on_cards_are_cut_in_the_middle(self):
        from audio_tower.qtui.paths import Mark, PathCard
        card = PathCard("가상 마이크", Mark("headphones"))
        self.addCleanup(card.deleteLater)
        self.assertEqual(card.title._mode, Qt.TextElideMode.ElideMiddle)

    def test_keyboard_walks_the_connectors_in_reading_order_and_space_switches(self):
        from PySide6.QtTest import QTest

        local = "Headphones"
        devices = {local: Output(local, local, "이어폰", default=True)}
        b = self.board
        b.draw("Mic", local, True, False, False, 0, 0, 0, True, "", None, None, 0,
               routes({}, local), devices=devices, default_output=local)
        self.assertEqual(b.focusPolicy(), Qt.FocusPolicy.TabFocus)
        self.assertEqual(b.accessibleName(), "소리 길 연결")
        targets = b.targets()
        self.assertEqual(set(targets), set(b.keys()))
        self.assertTrue({"mic", "virtual", "share", "local"} <= set(targets))
        # Reading order: the top row (my voice, the tuner, the virtual mic) first.
        self.assertLess(targets.index("mic"), targets.index("local"))
        chosen = []
        b.chosen.connect(lambda kind, key: chosen.append((kind, key)))
        QTest.keyClick(b, Qt.Key.Key_Home)
        self.assertEqual(b.cursor, targets[0])
        QTest.keyClick(b, Qt.Key.Key_Right)
        self.assertEqual(b.cursor, targets[1])
        QTest.keyClick(b, Qt.Key.Key_Left)
        QTest.keyClick(b, Qt.Key.Key_Left)  # wraps to the last one
        self.assertEqual(b.cursor, targets[-1])
        self.assertTrue(b.accessibleDescription())
        QTest.keyClick(b, Qt.Key.Key_Space)
        self.assertEqual(chosen, [("edge", targets[-1])])
        QTest.keyClick(b, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(len(chosen), 1)  # shortcuts pass by

    def test_output_reading_follows_the_listening_device_without_lighting_a_path(self):
        local, other = "Headphones", "Speakers"
        devices = {local: Output(local, local, "이어폰"), other: Output(other, other, "스피커")}
        b = self.board

        def draw(db, **opts):
            b.draw("Mic", local, False, False, False, 0, 0, 0, True, "", None, -24, 0,
                   routes({}, local), devices=devices, default_output=other, local_db=db, **opts)
            return b.spot("lane0").db

        self.assertEqual(draw(-19.25), -19.25)
        self.assertNotIn("lane0", b.active)
        self.assertIsNone(draw(None))
        self.assertIsNone(draw(-19.25, local_muted=True))
        self.assertIsNone(draw(-19.25, missing_output=True))
        self.assertEqual(draw(-18, preview=True), -18)

    def test_no_output_keeps_its_card_with_the_missing_state(self):
        b = self.board
        b.draw("Mic", None, True, False, False, 0, 0, 0, False, "", None, None, 0,
               routes({}, None), devices={}, default_output=None, missing_output=True)
        spot = b.spot("lane0")
        self.assertEqual((spot.title, spot.detail, spot.missing), ("출력 장치 없음", "연결 필요", True))
        self.assertEqual(b.spot("lane1").detail, "다른 출력 장치 없음")
        self.assertEqual(b.spot("virtual").title, "VB-CABLE 없음")
        self.assertTrue(b.spot("virtual").missing)
        self.assertFalse(b.between("tune", "lane0"))  # no line to a device that is not there

    def test_tune_sits_between_input_and_outputs_and_is_passed_when_off(self):
        b = self.board
        mic = "Mic/Line/Inst 1-2(2- MiniFuse 1 Start)"

        def draw(tuned, effect):
            b.draw(mic, "Headphones", True, True, False, .2, 0, .1, True, effect,
                   -25.0, -30.0, .2, routes({}, "Headphones"), True, tuned=tuned)
            return b.spot("tune")

        spot = draw(True, "VER1 스냅")
        self.assertEqual((spot.title, spot.detail), ("튠", "VER1 스냅"))
        self.assertIn("tune", b.active)
        boxes = b.boxes
        self.assertLess(boxes["voice"].x(), boxes["tune"].x())  # voice -> tune, left to right
        self.assertLess(boxes["tune"].x(), boxes["lane0"].x())
        for label in ("VER5 그립", "VER7 글라이드", "VER9 클린"):
            self.assertEqual(draw(True, label).detail, label)
        self.assertEqual(draw(False, "원음").detail, "원음")
        self.assertNotIn("tune", b.active)
        spot = draw(False, "")
        self.assertEqual(spot.detail, "꺼짐, 원음 통과")
        self.assertTrue(spot.bypass)
        self.assertTrue(b.segment("mic").on)  # the voice runs on past the tuner
        self.assertTrue(b.segment("local").on)

    def test_every_sounding_output_is_a_lit_card(self):
        # Mic off, my voice set to MiniFuse, Edge playing on the Windows default JBL: Windows
        # and the JBL must be lit, never a page with sound but no lit card.
        b = self.board
        fuse, jbl = "Main Left/Right(2- MiniFuse 1 Start)", "헤드폰(JBL Tour Pro 3)"

        def draw(local, default, levels, partner=""):
            devices = {fuse: Output(fuse, "MiniFuse 1 Start", "라인 출력",
                                    *levels.get(fuse, (0.0, False)), default=default == fuse),
                       jbl: Output(jbl, "JBL Tour Pro 3", "이어폰",
                                   *levels.get(jbl, (0.0, False)), default=default == jbl)}
            b.draw("Mic", local, False, False, False, 0, 0, 0, True, "", None, None, 0,
                   routes({}, local), default_output=default, devices=devices, partner=partner)
            return b.texts()

        labels = draw(fuse, jbl, {jbl: (.2, False)})
        self.assertEqual(b.lanes, [fuse, jbl])
        self.assertIn("windows", b.active)  # the Windows hub
        self.assertIn("lane1", b.active)  # the JBL
        self.assertNotIn("lane0", b.active)  # my voice's MiniFuse waits
        self.assertIn("JBL Tour Pro 3", labels)
        self.assertIn("MiniFuse 1 Start", labels)
        self.assertIn("앱 소리, 재생 중", labels)  # Edge plays on the default JBL
        self.assertIn("내 목소리, 대기", labels)
        self.assertTrue(b.segment("win1").on)  # Windows -> JBL runs
        self.assertIsNone(b.segment("win0"))  # not the default, nothing plays there: no line
        # Both devices are rows of the 듣는 장치 card, each with its own port: the same height,
        # the first over the second.
        self.assertLess(b.boxes["lane0"].center().y(), b.boxes["lane1"].center().y())
        for key in ("lane0", "lane1"):
            self.assertTrue(b.boxes["outputs"].contains(b.boxes[key]))
        self.assertEqual(b.boxes["lane0"].height(), b.boxes["lane1"].height())
        self.assertEqual(b.route("win1").points[-1][1], b.boxes["lane1"].center().y())

        draw(fuse, jbl, {})  # silent
        self.assertNotIn("windows", b.active)
        self.assertNotIn("lane1", b.active)
        self.assertIn("기본 출력, 대기", b.texts())
        # Windows still sends to its default device: that path stays, and stays lit.
        self.assertTrue(b.segment("win1").on)

        labels = draw(jbl, jbl, {jbl: (.2, False)})  # one device for both
        self.assertEqual(b.lanes, [jbl])
        self.assertIn("lane0", b.active)
        self.assertIn("앱 소리, 재생 중", labels)
        self.assertEqual(b.spot("lane1").detail, "다른 출력 장치 없음")

        labels = draw(jbl, jbl, {}, partner=fuse)  # the mic's own device, unused
        self.assertEqual(b.lanes, [jbl, fuse])
        self.assertIn("대기", labels)  # the card adds 마이크와 같은 장치 under its name

        draw(fuse, jbl, {jbl: (.2, True)})  # muted in Windows: not sounding
        self.assertNotIn("lane1", b.active)
        self.assertEqual(b.segment("win1").label, "음소거")

        draw(fuse, jbl, {fuse: (.2, False)})  # another app on my voice's device
        self.assertIn("lane0", b.active)
        self.assertIn("windows", b.active)

    def test_direct_default_branch_is_its_own_switch_and_clears_on_unplug(self):
        b = self.board
        for width in (1144, 1400, 1760):
            b.resize(width, b.height())
            devices = {"USB": Output("USB", "MiniFuse 1", "라인 출력"),
                       "Buds": Output("Buds", "Buds", "이어폰", default=True)}

            def draw(mirror=""):
                b.draw("Mic", "USB", True, False, False, 0, 0, 0, True, "VER3",
                       None, None, 0, routes({}, "USB"), devices=devices, default_output="Buds",
                       partner="USB", voice_target="Buds", mirror=mirror)
            draw()
            branch = b.segment("voice_target")
            self.assertEqual((branch.src, branch.dst, branch.color), ("tune", "lane1", self.VOICE))
            self.assertFalse(branch.on)
            self.assertEqual(branch.label, "기본 출력으로 듣기")
            self.assertTrue(b.segment("local").on)
            self.assertTrue(b.segment("win1").on)
            for key in ("voice_target", "win1", "local"):
                x, y = b.route(key).anchor
                self.assertEqual(b.edge_at(x, y), key, width)
            draw("Buds")
            self.assertTrue(b.segment("voice_target").on)
            self.assertEqual(b.segment("voice_target").label, "동시 듣기")
            self.assertTrue(b.segment("local").on)
            self.assertFalse(b.segment("virtual").on)
            self.assertIn("lane1", b.active)
            devices["Buds"] = Output("Buds", "Buds", "이어폰", muted=True, default=True)
            draw("Buds")
            self.assertFalse(b.segment("voice_target").on)
            self.assertIn("내 목소리, 음소거", b.texts())
            del devices["Buds"]
            draw()
            self.assertIsNone(b.segment("voice_target"))
            self.assertNotIn("voice_target", b.keys())

    def test_voice_switched_to_default_keeps_card_order_and_a_way_back(self):
        # 튠 → 기본 출력 switched my voice from the interface to the default output: the
        # interface keeps the first output card (dashed line back to it), the branch to the
        # default output lights instead of the two devices swapping cards.
        b = self.board
        devices = {"USB": Output("USB", "MiniFuse 1", "라인 출력"),
                   "Buds": Output("Buds", "Buds", "이어폰", default=True)}
        b.draw("Mic", "Buds", True, False, False, 0, 0, 0, True, "VER1",
               None, None, 0, routes({}, "Buds"), devices=devices, default_output="Buds",
               partner="USB", voice_target="Buds", home="USB", switch_only=True)
        self.assertEqual(b.lanes, ["USB", "Buds"])
        self.assertTrue(b.segment("voice_target").on)
        self.assertEqual(b.segment("voice_target").label, "기본 출력으로 듣는 중")
        self.assertIsNone(b.segment("local"))
        back = b.segment("voice_home")
        self.assertFalse(back.on)
        self.assertEqual(back.label, "되돌리기")
        x, y = b.route("voice_home").anchor
        self.assertEqual(b.edge_at(x, y), "voice_home")
        # Connected, but nothing measured there yet: said so, never 무음.
        self.assertIn("내 목소리, 연결됨 (소리 없음)", b.texts())
        devices["Buds"] = Output("Buds", "Buds", "이어폰", .2, default=True)
        b.draw("Mic", "Buds", True, False, False, 0, 0, 0, True, "VER1",
               None, None, 0, routes({}, "Buds"), devices=devices, default_output="Buds",
               partner="USB", voice_target="Buds", home="USB", switch_only=True)
        self.assertIn("내 목소리, 재생 중", b.texts())
        # Back on the interface (or the default changed): no way-back line.
        b.draw("Mic", "USB", True, False, False, 0, 0, 0, True, "VER1",
               None, None, 0, routes({}, "USB"), devices=devices, default_output="Buds",
               partner="USB", voice_target="Buds", home="USB", switch_only=True)
        self.assertEqual(b.lanes, ["USB", "Buds"])
        self.assertIsNone(b.segment("voice_home"))
        self.assertTrue(b.segment("local").on)
        self.assertFalse(b.segment("voice_target").on)

    def test_connectors_are_clickable_and_resume_by_drawing_in(self):
        b = self.board
        b.draw("Mic", "Phones", True, True, False, .2, 0, .1, True, "하드튠",
               -25.0, -30.0, .2, routes({}, "Phones"), True)
        keys = set(b.keys())
        self.assertTrue({"mic", "local", "virtual", "share"} <= keys)
        for key in ("mic", "local", "virtual", "share"):
            x, y = b.route(key).anchor
            self.assertEqual(b.edge_at(x, y), key)
        self.assertIsNone(b.edge_at(2, b.height() - 2))
        # Stopping drains the connector, resuming draws it in; nothing moves when nothing changed.
        with patch("audio_tower.qtui.theme.motion", return_value=True):
            b.draw("Mic", "Phones", False, False, False, 0, 0, 0, True, "", None, None, 0,
                   routes({}, "Phones"))
            self.assertFalse(b.segment("mic").on)
            self.assertEqual(b.segment("mic").label, "마이크 꺼짐")  # where the sound stops
            self.assertIn("mic", b.stopped)
            self.assertNotIn("mic", b.started)
            b.grab()  # paints a draining connector
            b.draw("Mic", "Phones", True, False, False, .2, 0, 0, True, "", -20.0, None, .2,
                   routes({}, "Phones"))
            self.assertIn("mic", b.started)
            self.assertNotIn("mic", b.stopped)  # resuming mid-drain takes over
            b.grab()
            self.assertTrue(b.animator.isActive())

    def test_animation_off_switches_connectors_at_once(self):
        """With the system's animation effects off, the state still changes (grey dashed
        line, its word) but nothing draws in or drains."""
        b = self.board
        on = ("Mic", "Phones", True, True, False, .2, 0, .1, True, "하드튠", -25.0, -30.0, .2,
              routes({}, "Phones"), True)
        off = ("Mic", "Phones", False, False, False, 0, 0, 0, True, "", None, None, 0,
               routes({}, "Phones"))
        with patch("audio_tower.qtui.theme.motion", return_value=False):
            for args in (on, off, on):
                b.draw(*args)
                self.assertEqual((b.started, b.stopped), ({}, {}))
                self.assertFalse(b.animator.isActive())
            b.draw(*off)
            self.assertFalse(b.segment("mic").on)
            self.assertEqual(b.segment("mic").label, "마이크 꺼짐")

    def test_reversing_mid_transition_continues_from_the_colour_on_screen(self):
        from audio_tower.qtui import paths
        b = self.board
        on = ("Mic", "Phones", True, True, False, .2, 0, .1, True, "하드튠", -25.0, -30.0, .2,
              routes({}, "Phones"), True)
        off = ("Mic", "Phones", False, False, False, 0, 0, 0, True, "", None, None, 0,
               routes({}, "Phones"))
        clock = [100.0]

        def coloured(spans):
            return sorted((round(a, 6), round(c, 6)) for a, c in spans if c - a > 1e-6)

        with patch("audio_tower.qtui.theme.motion", return_value=True), \
                patch.object(paths.time, "monotonic", lambda: clock[0]):
            for first, second, table, then in ((off, on, "stopped", "started"),
                                               (on, off, "started", "stopped")):
                for gap in (.001, .03, .07, .12):
                    b.draw(*second)  # settled in the state the reversal returns to
                    clock[0] += 1
                    b._animate()
                    b.draw(*first)
                    clock[0] += gap
                    before = getattr(b, table)["mic"].shown(clock[0])
                    b.draw(*second)
                    after = getattr(b, then)["mic"].shown(clock[0])
                    self.assertEqual(coloured(after), coloured(before), (table, gap))
                    b.grab()  # paints the moving pieces
                    clock[0] += 1
                    b._animate()
                    self.assertEqual((b.started, b.stopped), ({}, {}))
            # A resume that finished leaves the whole connector coloured.
            clock[0] += 1
            b.draw(*off)
            clock[0] += .05
            b.draw(*on)
            done = b.started["mic"]
            self.assertEqual([(round(a, 6), round(c, 6)) for a, c in done.shown(clock[0] + 1)
                              if c - a > 1e-6][-1][1], 1.0)

    def test_a_connector_turning_on_draws_in_and_ends_lit(self):
        """On screen, a path that turns on draws from its source to its destination (DRAW_IN)
        and finishes lit, with no frames asked for once it is there; one that turns off
        drains (DRAW_OUT), quicker, back to the grey dashed line."""
        from audio_tower.qtui import paths
        b = self.board
        b.show()
        self.addCleanup(b.hide)
        on = ("Mic", "Phones", True, True, False, .2, 0, .1, True, "하드튠", -25.0, -30.0, .2,
              routes({}, "Phones"), True)
        off = ("Mic", "Phones", False, False, False, 0, 0, 0, True, "", None, None, 0,
               routes({}, "Phones"))
        clock = [500.0]
        self.assertGreater(paths.DRAW_IN, paths.DRAW_OUT)
        self.assertTrue(.3 <= paths.DRAW_IN <= .4)
        with patch("audio_tower.qtui.theme.motion", return_value=True), \
                patch.object(paths.time, "monotonic", lambda: clock[0]):
            b.draw(*off)
            clock[0] += 1
            b._animate()
            b.draw(*on)
            drawing = b.started["mic"]
            self.assertTrue(b.animator.isActive())
            clock[0] += paths.DRAW_IN / 2
            (a, end), = [span for span in drawing.shown(clock[0]) if span[1] - span[0] > 1e-6]
            self.assertEqual(a, 0.0)  # from the source...
            self.assertGreater(end, .5)  # ...more than half way at half time (ease-out)
            self.assertLess(end, 1.0)
            b.grab()  # paints the half-drawn connector
            clock[0] += paths.DRAW_IN / 2 + .01
            b._animate()
            self.assertEqual((b.started, b.stopped), ({}, {}))
            self.assertFalse(b.animator.isActive())
            self.assertTrue(b.segment("mic").on)
            b.draw(*off)
            self.assertIn("mic", b.stopped)
            clock[0] += paths.DRAW_OUT + .01
            b._animate()
            self.assertEqual((b.started, b.stopped), ({}, {}))
            self.assertFalse(b.animator.isActive())
            # Hidden, nothing animates: the next change is simply there.
            b.hide()
            b.draw(*on)
            b._animate()
            self.assertEqual((b.started, b.stopped), ({}, {}))
            self.assertFalse(b.animator.isActive())

    def test_wide_boards_keep_the_columns_together(self):
        b = self.board
        for width in (1150, 1400, 1600, 2400):
            b.resize(width, b.height())
            b._place()
            voice, tune, lane = b.boxes["voice"], b.boxes["tune"], b.boxes["virtual"]
            gutter = tune.left() - voice.right()
            self.assertGreaterEqual(gutter, b.GUTTER - .5)
            self.assertLessEqual(gutter, b.MAX_GUTTER + .5)
            self.assertAlmostEqual(lane.left() - tune.right(), gutter)
            self.assertAlmostEqual(tune.center().x(), b.width() / 2 + (b.LEFT - b.RIGHT) / 2, delta=1)

    def test_a_double_click_switches_once(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QMouseEvent

        b = self.board
        b.draw("Mic", "Phones", True, True, False, .2, 0, .1, True, "", -25.0, -30.0, .2,
               routes({}, "Phones"), True)
        chosen = []
        b.chosen.connect(lambda kind, key: chosen.append(key))
        x, y = b.route("mic").anchor
        for kind in (QMouseEvent.Type.MouseButtonPress, QMouseEvent.Type.MouseButtonDblClick):
            QApplication.sendEvent(b, QMouseEvent(
                kind, QPointF(x, y), QPointF(x, y), Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        self.assertEqual(chosen, ["mic"])

    def test_remainder_keeps_the_downstream_part(self):
        from audio_tower.qtui.paths import remainder
        line = [(0, 0), (100, 0), (100, 100)]
        self.assertEqual(remainder(line, 0), line)
        self.assertEqual(remainder(line, .25), [(50.0, 0.0), (100, 0), (100, 100)])
        self.assertEqual(remainder(line, .75), [(100.0, 50.0), (100, 100)])

    def test_windows_to_the_virtual_mic_exists_only_for_direct_playback(self):
        b = self.board
        for direct, sharing in ((False, False), (False, True), (True, False), (True, True)):
            sessions = [dict(Output="CABLE Input", Peak=.2, Muted=False)] if direct else []
            b.draw("Mic", "USB", False, False, sharing, 0, 0, 0, True, "", None, None, 0,
                   routes({"Chrome": sessions}, "USB"))
            lines = b.between("windows", "virtual")
            self.assertEqual(len(lines), int(direct))
            self.assertEqual(b.segment("share").on, sharing)
            if direct:
                self.assertEqual(lines[0].label, "직접 재생")
                self.assertIsNone(lines[0].key)  # not a switch: the app plays there itself
                self.assertIn("windows", b.active)

    def test_disconnected_cable_clears_sends_preview_and_clicks(self):
        b = self.board
        for width in (1400, 1144):
            b.resize(width, b.height())
            for available in (True, False, True):
                b.draw("Mic", "USB", True, True, True, .1, .1, .1, available,
                       "", -22, -24, 0, routes({"Receivers": ["Discord"]}, "USB"),
                       preview=True)
                self.assertEqual("virtual" in b.active, available)
                self.assertEqual("receivers" in b.active, available)
                self.assertEqual(b.segment("preview") is not None, available)
                for key in ("virtual", "share", "preview"):
                    self.assertEqual(key in b.targets(), available)
                # The card stays where it was, the same size.
                self.assertEqual(b.boxes["virtual"].size(), b.boxes["tune"].size())

    def test_preview_meter_is_not_evidence_for_a_second_windows_path(self):
        b = self.board
        b.draw("Mic", "USB", False, False, False, 0, 0, 0, True, "", None, None, .3,
               routes({}, "USB"), preview=True, devices={"USB": Output("USB", "USB", "", .3)})
        self.assertTrue(b.segment("preview").on)
        self.assertEqual(b.segment("preview").color, self.LISTEN)
        self.assertNotIn("windows", b.active)

    def test_idle_readings_skip_rebuild_but_resize_still_places_cards(self):
        from PySide6.QtWidgets import QWidget
        b = self.board

        def draw(level):
            b.draw("Mic", "USB", True, False, False, level, 0, 0, True,
                   "", -22, None, 0, routes({}, "USB"))
        draw(.1)
        with patch.object(b, "_build", wraps=b._build) as build:
            draw(.1)
            build.assert_not_called()
            draw(.3)
            build.assert_called_once()
        card = QWidget()
        b.put("lane0", card)
        b.show()
        QApplication.processEvents()
        before = card.geometry()
        b.resize(1144, b.height())
        QApplication.processEvents()
        self.assertLess(card.x(), before.x())
        self.assertEqual(card.height(), before.height())
        b.hide()

    def test_final_listen_line_runs_only_while_previewing(self):
        b = self.board
        for name in ("MiniFuse 1", "Headphones"):
            for active in (False, True, False):
                b.draw("Mic", name, True, True, False, .1, 0, .1, True,
                       "", -22, -24, 0, routes({}, name), preview=active)
                line = b.segment("preview")
                self.assertEqual(line is not None, active)  # drawn only while it runs
                if not active:
                    continue
                self.assertTrue(line.on)
                (x1, y1), (x2, y2) = b.route("preview").points[0], b.route("preview").points[-1]
                self.assertEqual(y1, b.boxes["virtual"].bottom())  # out of the virtual mic
                self.assertEqual(y2, b.boxes["outputs"].top())  # into 듣는 장치
                self.assertEqual(x1, x2)

    def test_muted_final_listen_is_dashed_with_a_word(self):
        b = self.board
        b.draw("Mic", "USB", True, True, False, .1, 0, .1, True,
               "", -22, -24, 0, routes({}, "USB"), preview=True, cable_muted=True)
        line = b.segment("preview")
        self.assertFalse(line.on)  # grey and dashed, not a faint violet
        self.assertEqual(line.label, "음소거")
        # The tooltip names what a click does, then the line and its state.
        self.assertEqual(b.edge_tip("preview").split("\n"), ["최종 입력 듣기 끄기", "가상 마이크 → USB, 음소거"])

    def test_missing_cable_is_said_once_on_its_own_card(self):
        b = self.board
        b.draw("Mic", "USB", True, True, False, .1, 0, .1, False,
               "", -22, -24, 0, routes({"Receivers": ["Discord"]}, "USB"))
        spot = b.spot("virtual")
        self.assertTrue(spot.missing)
        self.assertEqual((spot.title, spot.detail), ("VB-CABLE 없음", "설치 필요"))
        # No listeners line, no send target to aim at: the warning line names the cause.
        self.assertEqual((spot.note, spot.target, spot.db), ("", "", None))
        self.assertNotIn("receivers", b.active)
        self.assertEqual(b.segment("virtual").label, "")  # not 송출 꺼짐: it cannot be sent
        self.assertEqual(b.segment("share").label, "")

    def test_chrome_on_a_jack_lights_its_own_device(self):
        b = self.board
        jack, fuse = "헤드폰(Realtek(R) Audio)", "Main Left/Right(2- MiniFuse 1 Start)"
        devices = {jack: Output(jack, "Realtek(R) Audio", "이어폰", .3),
                   fuse: Output(fuse, "MiniFuse 1 Start", "라인 출력", default=True),
                   "HDMI": Output("HDMI", "LG ULTRAGEAR", "모니터")}

        def draw(local, chrome):
            state = {"Chrome": [dict(Output=chrome, Peak=.3, Muted=False)]}
            b.draw("", local, False, False, False, 0, .3, 0, True, "",
                   None, None, .3 if local == chrome else 0, routes(state, local),
                   devices=devices, default_output=fuse)
            return b.texts()

        labels = draw(jack, jack)
        self.assertIn("Realtek(R) Audio", labels)
        self.assertIn("앱 소리, 재생 중", labels)
        self.assertIn("lane0", b.active)
        self.assertTrue(b.segment("win0").on)  # Windows -> the jack
        self.assertEqual(b.lanes, [jack, fuse])  # and where every other app goes
        self.assertIn("기본 출력, 대기", labels)
        self.assertEqual(b.spot("chrome").detail, "Realtek(R) Audio에서 재생 중")

        labels = draw(fuse, "HDMI")  # Chrome on another device: through Windows to that card
        self.assertEqual(b.lanes, [fuse, "HDMI"])
        self.assertIn("lane1", b.active)
        self.assertIn("LG ULTRAGEAR", labels)
        self.assertTrue(b.segment("win1").on)
        self.assertIn("기본 출력, 대기", labels)  # MiniFuse: my voice's and the default

    def test_everyday_paths_never_cross(self):
        """The cards are ordered so the paths that run together do not cross: the voice to
        my device and the virtual mic, Chrome through Windows, the share around the top, the
        final listen, a second device."""
        from audio_tower.qtui.paths import AppSound

        b = self.board
        fuse, jbl = "USB", "Buds"
        devices = {fuse: Output(fuse, "MiniFuse 1", "라인 출력", .2),
                   jbl: Output(jbl, "Buds", "이어폰", .2, default=True)}
        states = (
            dict(stereo_on=True, preview=False, mirror=""),
            dict(stereo_on=False, preview=True, mirror=""),
            dict(stereo_on=True, preview=False, mirror=jbl),
        )
        for width in (1144, 1400, 1760):
            b.resize(width, b.height())
            for opts in states:
                state = {"Chrome": [dict(Output=jbl, Peak=.3, Muted=False)], "Receivers": ["Discord"]}
                b.draw("Mic", fuse, True, True, opts["stereo_on"], .2, .3, .1, True, "VER1",
                       -22.0, -24.0, .2, routes(state, fuse), True, devices=devices,
                       default_output=jbl, partner=fuse, voice_target=jbl,
                       mirror=opts["mirror"], preview=opts["preview"],
                       apps=(AppSound("msedge", "Edge", True, jbl),))
                drawn = [(seg, b.routes[id(seg)].points) for seg in b.segments]
                for i, (one, a) in enumerate(drawn):
                    for two, c in drawn[i + 1:]:
                        self.assertEqual(crossings(a, c), [], (width, opts, one, two))

    def _dual(self, width):
        """The owner's 동시 듣기: my voice on the MiniFuse and on the default JBL, where the
        other apps play; the virtual mic off."""
        from audio_tower.qtui.paths import AppSound

        b = self.board
        b.resize(width, b.height())
        devices = {"USB": Output("USB", "MiniFuse 1 Start", "라인 출력"),
                   "Buds": Output("Buds", "JBL Tour Pro 3", "이어폰", .2, default=True)}
        b.draw("Mic", "USB", True, False, False, 0, 0, 0, True, "VER1", None, None, 0,
               routes({"Receivers": ["Discord"]}, "USB"), devices=devices,
               default_output="Buds", partner="USB", voice_target="Buds", mirror="Buds",
               apps=(AppSound("msedge", "Edge", True, "Buds"),))
        b._place()
        self.assertEqual(b.segment("voice_target").label, "동시 듣기")
        return b

    def test_lines_down_one_gutter_keep_their_distance(self):
        """Two connectors never run closer than 16px anywhere (the owner could not click the
        right one of the three lines from 튠 and 앱 소리 출력 to 듣는 장치), at every width."""
        for width in (1144, 1154, 1554, 1636):
            b = self._dual(width)
            drawn = [(seg, b.routes[id(seg)].points) for seg in b.segments]
            for i, (one, a) in enumerate(drawn):
                for two, c in drawn[i + 1:]:
                    self.assertGreaterEqual(clearance(a, c), 16, (width, one.key, two.key))
            # Two lines leaving one side of a card leave a word's room apart.
            ports = sorted(b.route(key).points[0][1] for key in ("virtual", "local", "voice_target"))
            self.assertGreaterEqual(min(q - p for p, q in zip(ports, ports[1:])), b.SPREAD - .5)

    def test_a_click_goes_to_the_nearest_line_and_words_are_targets(self):
        from audio_tower.qtui.paths import touches

        b = self._dual(1554)
        local, branch = b.route("local"), b.route("voice_target")
        # Down the gutter the two green lines run side by side: halfway between them, a
        # little to either side picks that side's line.
        x1 = next(x for x, y in local.points if y > local.points[0][1] + 40)
        x2 = next(x for x, y in branch.points if y > branch.points[0][1] + 40)
        y = (local.points[0][1] + local.points[-1][1]) / 2
        middle = (x1 + x2) / 2
        self.assertEqual(b.edge_at(middle + 3 * (1 if x1 > x2 else -1), y), "local")
        self.assertEqual(b.edge_at(middle - 3 * (1 if x1 > x2 else -1), y), "voice_target")
        self.assertEqual(b.edge_at(x1, y), "local")
        self.assertEqual(b.edge_at(x2, y), "voice_target")
        # Past the hit band, nothing.
        self.assertIsNone(b.edge_at(max(x1, x2) + b.HIT + 2, y))
        # Each word sits on its own line, clear of every other line's hit band, and is a
        # target for its line.
        for seg in b.segments:
            route = b.routes[id(seg)]
            if not seg.label:
                continue
            plate = route.plate
            self.assertIsNotNone(plate, seg.label)
            # On its line or just beside it.
            self.assertTrue(touches(plate.adjusted(-6, -6, 6, 6), route.points), seg.label)
            wide = plate.adjusted(-b.HIT, -b.HIT, b.HIT, b.HIT)
            for other in b.segments:
                if other is not seg:
                    self.assertFalse(touches(wide, b.routes[id(other)].points),
                                     (seg.label, other.key))
            if seg.key:
                corner = plate.topLeft() + QPointF(3, 3)
                self.assertEqual(b.edge_at(corner.x(), corner.y()), seg.key, seg.label)

    def test_hover_marks_the_line_a_click_would_switch_and_names_the_action(self):
        from PySide6.QtGui import QMouseEvent

        b = self._dual(1554)
        before = {key: list(b.route(key).points) for key in b.keys()}
        boxes = dict(b.boxes)
        route = b.route("voice_target")
        x, y = route.points[len(route.points) // 2]
        shown = []
        with patch("audio_tower.qtui.paths.QToolTip.showText",
                   side_effect=lambda _pos, text, *_a: shown.append(text)):
            QApplication.sendEvent(b, QMouseEvent(
                QMouseEvent.Type.MouseMove, QPointF(x, y), QPointF(x, y), Qt.MouseButton.NoButton,
                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
        self.assertEqual(b.hover, "voice_target")
        # (Board.cursor is its keyboard cursor; the pointer shape is QWidget.cursor.)
        from PySide6.QtWidgets import QWidget
        self.assertEqual(QWidget.cursor(b).shape(), Qt.CursorShape.PointingHandCursor)
        self.assertEqual(shown, [b.edge_tip("voice_target")])
        self.assertEqual(shown[0].split("\n"), ["JBL Tour Pro 3에서 내 목소리 듣기 끄기",
                                                 "튠 → JBL Tour Pro 3, 켜짐"])
        self.assertEqual(b.edge_action("local"), "MiniFuse 1 Start에서 내 목소리 듣기 끄기")
        self.assertEqual(b.edge_action("virtual"), "가상 마이크로 내 목소리 보내기")
        self.assertEqual(b.edge_action("win1"), "Windows 기본 출력이라 끌 수 없음")
        b.grab()  # paints the hovered line, thicker
        # Nothing moves on hover.
        self.assertEqual(dict(b.boxes), boxes)
        self.assertEqual({key: list(b.route(key).points) for key in b.keys()}, before)
        QApplication.sendEvent(b, QEvent(QEvent.Type.Leave))
        self.assertIsNone(b.hover)

    def test_off_paths_are_grey_dashes_with_their_word(self):
        """Lit connectors keep their role colour; an off one is painted as a grey dash (no
        colour of its own on screen)."""
        from PySide6.QtGui import QColor

        from audio_tower.qtui.theme import TRACK

        b = self.board
        b.draw("Mic", "USB", False, False, False, 0, 0, 0, True, "", None, None, 0,
               routes({}, "USB"))
        self.assertFalse(b.segment("share").on)
        image = b.grab().toImage()
        route = b.route("share")  # the long way round, over the top row
        ax, ay = route.anchor
        colours = [image.pixelColor(round(x), round(y)) for x, y in route.points[8:-8]
                   if abs(x - ax) > 60 or abs(y - ay) > 12]  # away from its word
        self.assertTrue(colours)
        # Grey all along (the dashes over the ground), never the voice's green.
        self.assertTrue(all(abs(c.red() - c.blue()) < 10 and abs(c.green() - c.blue()) < 10
                            for c in colours))
        self.assertTrue(any(c.lightness() >= QColor(TRACK).lightness() - 8 for c in colours))


@unittest.skipIf(QApplication is None, "PySide6 required")
class OtherAppsTests(unittest.TestCase):
    """다른 앱: every app the volume engine reports besides Chrome, a source on the left with
    its own icon and name, and its line into 앱 소리 출력."""

    def setUp(self):
        qt()

    def test_apps_are_sources_with_their_own_line_into_the_default_output(self):
        from audio_tower.qtui.paths import AppSound, Board
        from audio_tower.qtui.theme import CHROME

        b = Board()
        self.addCleanup(b.deleteLater)
        b.resize(1400, b.height())
        devices = {"Buds": Output("Buds", "Buds", "이어폰", .2, default=True)}

        def draw(*apps):
            b.draw("Mic", "Buds", False, False, False, 0, 0, 0, True, "", None, None, 0,
                   routes({}, "Buds"), devices=devices, default_output="Buds", apps=apps)
            return b.segment("apps")

        line = draw(AppSound("msedge", "Microsoft Edge", True, "Buds"),
                    AppSound("Discord", "Discord", False, "Buds"))
        self.assertEqual((line.src, line.dst, line.color, line.on), ("apps", "windows", CHROME, True))
        self.assertIn("apps", b.active)
        self.assertEqual(b.spot("apps").detail, "재생 중 1")
        self.assertIn("apps", b.targets())  # walked from the keyboard like every connector
        self.assertIn("앱별 믹서", b.edge_tip("apps"))
        self.assertEqual(b.boxes["apps"].x(), b.boxes["chrome"].x())  # a source, on the left
        self.assertGreater(b.boxes["apps"].top(), b.boxes["chrome"].bottom())
        # The apps' line lands on 앱 소리 출력, under Chrome's.
        chrome = b.routes[id(b.between("chrome", "windows")[0])]
        self.assertGreater(b.route("apps").points[-1][1], chrome.points[-1][1])
        line = draw(AppSound("Discord", "Discord", False, "Buds"))
        self.assertFalse(line.on)  # none plays: grey and dashed
        self.assertNotIn("apps", b.active)
        line = draw()
        self.assertFalse(line.on)
        self.assertEqual(b.spot("apps").detail, "")

    def test_card_rows_cap_at_four_then_count_the_rest(self):
        from audio_tower.qtui.paths import AppsCard, AppSound

        card = AppsCard()
        self.addCleanup(card.deleteLater)
        card.resize(400, 214)
        card.set_apps([])
        self.assertEqual(card.words(), ["재생 중인 앱 없음"])
        self.assertEqual(card.count.text(), "")
        apps = [AppSound(f"k{i}", f"App {i}", i < 3, "Buds") for i in range(6)]
        card.set_apps(apps)
        self.assertEqual(card.words(), ["App 0", "App 1", "App 2", "App 3", "외 2개"])
        self.assertEqual(card.count.text(), "재생 중 3")
        more = card.rows[-1]
        self.assertIn("App 4", more.toolTip())
        self.assertIn("App 5", more.toolTip())
        self.assertEqual(card.rows[0].accessibleName(), "App 0, 재생 중")
        self.assertEqual(card.rows[3].accessibleName(), "App 3, 대기")
        self.assertEqual(card.rows[3].state.text(), "대기")  # never a made-up dB
        self.assertIsNone(card.rows[3].ring.role)  # idle: grey
        self.assertIsNotNone(card.rows[0].ring.role)  # playing: blue, no reading
        self.assertIsNone(card.rows[0].ring.db)
        heights = {row.height() for row in card.rows}
        card.set_apps(apps[:2])  # fewer apps: the rows keep their places
        self.assertEqual(card.words(), ["App 0", "App 1"])
        self.assertEqual({row.height() for row in card.rows}, heights)
        self.assertLessEqual(card.minimumSizeHint().height(), 214)

    def test_the_card_lists_every_app_but_chrome_playing_first(self):
        from audio_tower.qtui.console import AppNames, Console

        def session(key, name, playing=True, output="Buds", muted=False):
            return {"Key": key, "Name": name, "Output": output, "Percent": 80, "Muted": muted,
                    "Playing": playing}

        desk = SimpleNamespace(app_names=AppNames(None))
        apps = Console._other_apps(desk, {"Sessions": [
            session("Discord", "Discord", playing=False), session("chrome", "Chrome"),
            session("msedge", "msedge"), session("game", "Game", output="CABLE Input (VB-Audio)"),
            session("spotify", "Spotify", muted=True)]})
        self.assertEqual([a.key for a in apps], ["msedge", "Discord", "spotify"])
        self.assertTrue(apps[0].playing)
        self.assertEqual(apps[0].name, "msedge")  # no lookup: the session's own name
        self.assertTrue(apps[-1].muted)

    def test_program_names_and_icons_fall_back_off_windows(self):
        import time

        from audio_tower.platforms.windows import apps
        from audio_tower.qtui.console import AppNames

        with patch.object(apps.sys, "platform", "linux"):
            self.assertIsNone(apps.identify("msedge"))
            self.assertEqual(apps.processes(), [])
            self.assertEqual(apps.description("C:/x.exe"), "")
        names = AppNames(None)
        names.want(["msedge"])
        self.assertEqual(names.name("msedge", "msedge"), "msedge")
        self.assertIsNone(names.icon("msedge"))
        # A lookup runs once per app, off the UI thread, and its name replaces the session's.
        calls = []

        def lookup(key):
            calls.append(key)
            return apps.Identity("", "Microsoft Edge") if key == "msedge" else None

        names = AppNames(lookup)
        names.want(["msedge", "gone"])
        deadline = time.monotonic() + 2
        while len(names.found) < 2 and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(names.name("msedge", "msedge"), "Microsoft Edge")
        self.assertEqual(names.name("gone", "gone"), "gone")
        self.assertIsNone(names.icon("msedge"))  # no exe path: the neutral glyph
        names.want(["msedge", "gone"])  # cached; the missing one waits RETRY seconds
        time.sleep(.05)
        self.assertEqual(sorted(calls), ["gone", "msedge"])


@unittest.skipIf(QApplication is None, "PySide6 required")
class DeviceListTests(unittest.TestCase):
    """듣는 장치 is a device list: the same row for every device, a 목소리 switch on each row
    where my voice can go there, connectors landing on their device's row."""

    def setUp(self):
        qt()

    def test_silent_but_connected_voice_says_so_never_mute(self):
        from audio_tower.qtui.paths import Board

        b = Board()
        self.addCleanup(b.deleteLater)
        devices = {"USB": Output("USB", "MiniFuse 1", "라인 출력")}
        b.draw("Mic", "USB", True, False, False, 0, 0, 0, True, "", None, None, 0,
               routes({}, "USB"), devices=devices, local_db=-100.0)
        self.assertEqual(b.spot("lane0").detail, "내 목소리, 연결됨 (소리 없음)")
        self.assertFalse(any("무음" in text for text in b.texts()))
        b.draw("Mic", "USB", True, False, False, 0, 0, 0, True, "", None, None, 0,
               routes({}, "USB"), devices=devices, local_db=-18.0)
        self.assertEqual(b.spot("lane0").detail, "내 목소리, 재생 중")

    def test_rows_are_equal_and_their_ports_land_on_them(self):
        from audio_tower.qtui.console import Console

        app = qt()
        desk = object.__new__(Console)
        page = desk._map_page()
        self.addCleanup(page.deleteLater)
        page.resize(1600, 900)
        page.show()
        for _ in range(3):
            app.processEvents()
        board, card = desk.diagram, desk.output_card
        first, second = card.rows
        self.assertIs(type(first), type(second))
        self.assertEqual(first.height(), second.height())
        self.assertEqual(first.ring.size, second.ring.size)  # one ring size for every row
        self.assertIs(first.switch, desk.local)
        self.assertIs(second.switch, desk.branch)
        self.assertEqual(first.verb.text(), "목소리")
        for index, row in enumerate(card.rows):
            top = row.mapTo(board, row.rect().topLeft()).y()
            self.assertAlmostEqual(top, board.boxes[f"lane{index}"].top(), delta=1)
            self.assertEqual(row.height(), board.boxes[f"lane{index}"].height())
        # 장치 추가… is a popup of the other devices; its face never changes.
        self.assertEqual(desk.output.face, "장치 추가…")
        self.assertEqual(desk.output.parent().parent(), card)
        page.hide()

    def test_device_rows_name_the_device_first_and_keep_the_raw_name(self):
        from audio_tower.qtui.kit import Switch, pill
        from audio_tower.qtui.paths import OutputRow

        row = OutputRow(Switch(""), pill("음량"))
        self.addCleanup(row.deleteLater)
        row.resize(320, 52)
        raw = "Main Left/Right(2- MiniFuse 1 Start)"
        row.show_device("MiniFuse 1 Start (Main L/R)", "내 목소리, 재생 중", self.voice(), -20.0, True,
                        tip=raw)
        self.assertEqual(row.name.full(), "MiniFuse 1 Start (Main L/R)")
        self.assertIn(raw, row.accessibleDescription())
        self.assertEqual(row.ring.db, -20.0)
        row.show_device("MiniFuse 1 Start (Main L/R)", "내 목소리, 연결됨 (소리 없음)", self.voice(),
                        -100.0, True, tip=raw)
        self.assertIsNone(row.ring.db)  # silence draws nothing, says no 무음
        row.show_device("다른 출력 장치 없음", "", empty=True)
        self.assertTrue(row.side.isHidden())

    @staticmethod
    def voice():
        from audio_tower.qtui.theme import VOICE
        return VOICE


@unittest.skipIf(QApplication is None, "PySide6 required")
class StatusTests(unittest.TestCase):
    def test_the_status_is_one_whole_sentence(self):
        from audio_tower.qtui.console import status_sentence

        self.assertEqual(status_sentence(["목소리"], True, True), "목소리를 듣고 가상 마이크로 보내는 중")
        self.assertEqual(status_sentence(["목소리"], False, True), "목소리를 가상 마이크로 보내는 중")
        self.assertEqual(status_sentence(["목소리", "Chrome"], False, True),
                         "목소리와 Chrome을 가상 마이크로 보내는 중")
        self.assertEqual(status_sentence(["목소리", "Chrome"], True, True),
                         "목소리를 듣고 Chrome과 함께 보내는 중")
        self.assertEqual(status_sentence(["Chrome"], True, True), "목소리를 듣고 Chrome을 보내는 중")
        self.assertEqual(status_sentence([], True, True), "목소리를 듣는 장치로 듣는 중")
        self.assertEqual(status_sentence([], False, False), "마이크와 공유 꺼짐")
        for sent in ([], ["목소리"], ["Chrome"], ["목소리", "Chrome"]):
            for heard in (True, False):
                text = status_sentence(sent, heard, True)
                self.assertNotIn("\u00b7", text)
                self.assertNotIn("   /   ", text)
                self.assertFalse(text.endswith((",", "목소리", "Chrome")), text)


@unittest.skipIf(QApplication is None, "PySide6 required")
class TypeTests(unittest.TestCase):
    def test_all_four_pretendard_weights_are_bundled_and_distinct(self):
        from PySide6.QtGui import QFontDatabase, QFontInfo

        from audio_tower.qtui import theme

        qt()
        self.assertEqual(theme.load_fonts(), "Pretendard")
        self.assertEqual(set(QFontDatabase.styles("Pretendard")),
                         {"Regular", "Medium", "SemiBold", "Bold"})
        weights = [QFontInfo(theme.font(13, w)).weight()
                   for w in ("regular", "medium", "semibold", "bold")]
        self.assertEqual(weights, [400, 500, 600, 700])


@unittest.skipIf(QApplication is None, "PySide6 required")
class PathPageLayoutTests(unittest.TestCase):
    """The page at the 1280x760 minimum (sidebar folded) and on a wide screen: three columns
    of cards that keep their place, the summary band and the device list below, nothing cut."""

    def page(self, width, height):
        from audio_tower.qtui.console import Console

        app = qt()
        desk = object.__new__(Console)
        page = desk._map_page()
        self.addCleanup(page.deleteLater)
        page.setMinimumSize(1, 1)
        page.resize(width, height)
        page.show()
        for _ in range(4):
            app.processEvents()
        return desk, page

    def test_columns_fit_without_clipping_at_both_sizes(self):
        # 1280 less the folded sidebar (60); 1840 less the open one.
        for width, height in ((1220, 712), (1600, 892)):
            desk, page = self.page(width, height)
            board = desk.diagram
            scroll = desk.map_scroll
            self.assertGreaterEqual(scroll.viewport().width(), board.minimumWidth() + 56, width)
            self.assertLessEqual(board.mapTo(page, board.rect().topRight()).x(), page.width())
            for key, card in board.cards.items():
                self.assertTrue(board.rect().contains(card.geometry()), (width, key))
                self.assertGreaterEqual(card.width(), 300, (width, key))
                self.assertLessEqual(card.minimumSizeHint().height(), card.height(), (width, key))
            boxes = [box for key, box in board.boxes.items() if not key.startswith("lane")]
            for i, one in enumerate(boxes):
                for two in boxes[i + 1:]:
                    self.assertFalse(one.intersects(two), width)
            # Three rows in the first column, the others aligned to its first two.
            rows = {box.top() for box in boxes}
            self.assertEqual(len(rows), 3, width)
            self.assertEqual(board.boxes["apps"].x(), board.boxes["voice"].x())
            self.assertEqual(board.boxes["outputs"].top(), board.boxes["windows"].top())
            self.assertEqual({board.boxes[k].height() for k in ("voice", "chrome", "tune", "windows",
                                                                 "virtual")}, {board.CARD_H})
            # The devices are rows of 듣는 장치; nothing hangs below the board.
            for key in ("lane0", "lane1"):
                self.assertTrue(board.boxes["outputs"].contains(board.boxes[key]))
            self.assertLessEqual(max(box.bottom() for box in boxes), board.height() - board.LOOP / 2)
            # Columns in reading order: where a sound starts, passes, is heard.
            self.assertLess(board.boxes["voice"].x(), board.boxes["tune"].x())
            self.assertLess(board.boxes["tune"].x(), board.boxes["virtual"].x())
            self.assertEqual(board.boxes["virtual"].x(), board.boxes["lane1"].x())
            y = lambda w: w.mapTo(page, w.rect().topLeft()).y()  # noqa: E731
            self.assertLess(y(desk.explain), y(board))
            self.assertLess(y(board) + board.height(), y(desk.summary))
            self.assertLess(y(desk.summary), y(desk.colour_key))
            self.assertLess(y(desk.colour_key), y(desk.stations) + 1)

    def test_summary_band_and_colour_key_say_what_the_page_draws(self):
        desk, page = self.page(1220, 712)
        desk.summary.show_part(0, "Discord가 듣는 소리", "내 목소리, 튠 VER1", "Chrome 소리는 보내지 않습니다.",
                               voice=True)
        words = desk.summary.words()
        self.assertIn("Discord가 듣는 소리", words)
        self.assertIn("내 목소리, 튠 VER1", words)
        head, codes, _main, _detail = desk.summary.parts[0]
        self.assertFalse(codes["V"].isHidden())
        self.assertTrue(codes["C"].isHidden())
        key = desk.colour_key.accessibleName()
        for words in ("내 목소리", "앱 소리", "가상 마이크로 가는 소리", "최종 입력 듣기", "꺼진 길"):
            self.assertIn(words, key)
        for text in words:
            self.assertNotIn("·", text)

    def test_tab_reads_the_cards_in_column_order_then_the_connectors_and_devices(self):
        desk, page = self.page(1220, 712)
        order, widget = [], desk.voice
        for _ in range(600):
            order.append(widget)
            widget = widget.nextInFocusChain()
            if widget is desk.voice:
                break
        index = order.index
        self.assertLess(index(desk.voice), index(desk.mic))
        self.assertLess(index(desk.mic), index(desk.share))
        self.assertLess(index(desk.share), index(desk.tune))
        self.assertLess(index(desk.tune), index(desk.preset))
        self.assertLess(index(desk.preset), index(desk.default_output))
        self.assertLess(index(desk.default_output), index(desk.virtual))
        self.assertLess(index(desk.virtual), index(desk.local))
        self.assertLess(index(desk.local), index(desk.output))
        self.assertLess(index(desk.output), index(desk.diagram))
        self.assertLess(index(desk.diagram), index(desk.stations))


@unittest.skipIf(QApplication is None, "PySide6 required")
class StationListTests(unittest.TestCase):
    """The Windows 장치 list works from the keyboard as the connectors do."""

    def row(self, name, capture, default=False):
        return SimpleNamespace(name=name, capture=capture, default=default, comms=False,
                               percent=50, muted=False, level=0, hardware=name)

    def test_keyboard_walks_the_rows_in_drawn_order_and_enter_opens_one(self):
        from PySide6.QtTest import QTest

        from audio_tower.qtui.stations import KEYS, Stations

        qt()
        row = self.row
        opened = []
        st = Stations(opened.append)
        self.addCleanup(st.deleteLater)
        self.assertEqual(st.focusPolicy(), Qt.FocusPolicy.NoFocus)  # empty: no tab stop
        st.set_rows([row("Speakers", False), row("Phones", False, True), row("Mic", True)])
        self.assertEqual(st.focusPolicy(), Qt.FocusPolicy.TabFocus)
        self.assertEqual(st.accessibleDescription(), KEYS)
        self.assertEqual([r.name for r in st.ordered()], ["Mic", "Phones", "Speakers"])
        QTest.keyClick(st, Qt.Key.Key_Home)
        self.assertEqual(st.cursor, (True, "Mic"))
        QTest.keyClick(st, Qt.Key.Key_Down)
        self.assertEqual(st.cursor, (False, "Phones"))
        self.assertIn("Phones", st.accessibleDescription())
        QTest.keyClick(st, Qt.Key.Key_End)
        self.assertEqual(st.cursor, (False, "Speakers"))
        QTest.keyClick(st, Qt.Key.Key_Down)  # wraps to the first
        self.assertEqual(st.cursor, (True, "Mic"))
        QTest.keyClick(st, Qt.Key.Key_Up)
        QTest.keyClick(st, Qt.Key.Key_Return)
        QTest.keyClick(st, Qt.Key.Key_Space)
        self.assertEqual([r.name for r in opened], ["Speakers", "Speakers"])
        QTest.keyClick(st, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(len(opened), 2)  # shortcuts pass by
        # The row the keyboard was on leaves: the cursor goes with it.
        st.set_rows([row("Mic", True)])
        self.assertIsNone(st.cursor)
        self.assertEqual(st.accessibleDescription(), KEYS)

    def test_rows_are_grouped_inputs_beside_outputs_and_a_click_opens_one(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QMouseEvent

        from audio_tower.qtui.stations import Stations

        qt()
        opened = []
        st = Stations(opened.append)
        self.addCleanup(st.deleteLater)
        st.resize(1100, 10)
        st.set_rows([self.row("Speakers", False), self.row("Phones", False, True),
                     self.row("Mic", True)])
        st.resize(1100, st.height())
        st.grab()  # lays the rows out
        self.assertGreater(st.height(), 0)
        rect, row = next((rect, row) for rect, row in st.hits if row.name == "Phones")
        point = rect.center()
        self.assertIs(st.row_at(point), row)
        QApplication.sendEvent(st, QMouseEvent(
            QMouseEvent.Type.MouseButtonPress, QPointF(point), QPointF(point),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        QApplication.sendEvent(st, QMouseEvent(
            QMouseEvent.Type.MouseButtonRelease, QPointF(point), QPointF(point),
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
        self.assertEqual([r.name for r in opened], ["Phones"])
        mic = next(rect for rect, row in st.hits if row.name == "Mic")
        self.assertLess(mic.x(), rect.x())  # inputs on the left, outputs on the right

    def test_the_empty_note_names_which_list_failed(self):
        from audio_tower.qtui.stations import NO_DEVICES, NO_DEVICES_WHY

        # One short line says which list failed and ties its step to the warning line over
        # the cards: the same F5.
        self.assertIn("음량 목록도 읽지 못했습니다", NO_DEVICES)
        self.assertTrue(NO_DEVICES.endswith("F5로 함께 새로고침하세요."))
        self.assertLessEqual(len(NO_DEVICES), 32)
        self.assertIn("마이크와 출력은 따로 읽습니다", NO_DEVICES_WHY)
        self.assertIn("Windows 소리 설정 열기", NO_DEVICES_WHY)
        for text in (NO_DEVICES, NO_DEVICES_WHY):
            self.assertNotIn("·", text)


@unittest.skipIf(QApplication is None, "PySide6 required")
class PathActionTests(unittest.TestCase):
    def setUp(self):
        qt()

    def test_connectors_switch_their_own_connection(self):
        from audio_tower.qtui.console import Console
        from audio_tower.qtui.paths import Board

        diagram = Board()
        self.addCleanup(diagram.deleteLater)
        app = Mock(monitor_on=True, autotune_version=3, state="idle")
        desk = SimpleNamespace(app=app, view=Mock(local_index=0, cable_index=1),
                               toggle_voice=Mock(), toggle_share=Mock(), toggle_preview=Mock(),
                               render=Mock(), endpoints=None, diagram=diagram, root=None)
        Console.toggle_edge(desk, "virtual")
        app.toggle_destination.assert_called_once_with(True)
        Console.toggle_edge(desk, "share")
        desk.toggle_share.assert_called_once()
        Console.toggle_edge(desk, "preview")
        desk.toggle_preview.assert_called_once()
        Console.toggle_edge(desk, "tune")  # tuned -> past the tuner, mic stays on
        app.toggle_listen.assert_called_once_with(3)
        app.toggle_listen.reset_mock()
        Console.toggle_edge(desk, "tune")  # and back to the version it had
        app.toggle_listen.assert_called_with(3)
        app.monitor_on = False
        Console.toggle_edge(desk, "local")  # mic off: start it towards my output only
        desk.view.monitor_output.current.assert_called_once_with(0)
        self.assertFalse(app.dual)
        desk.toggle_voice.assert_called_once()

        # Windows -> a device: other apps' sound moves there by the Windows default.
        phones = SimpleNamespace(name="Phones", capture=False, muted=False, percent=40,
                                 default=False, key="{phones}", apply=Mock())
        jbl = SimpleNamespace(name="JBL", capture=False, muted=False, percent=75, default=True,
                              key="{jbl}", apply=Mock(), hardware="JBL Tour Pro 3", form=3)
        desk.endpoints = SimpleNamespace(items={"a": phones, "b": jbl})
        desk.set_mute = lambda row, muted: Console.set_mute(desk, row, muted)
        desk.route_windows = lambda index: Console.route_windows(desk, index)
        desk.refresh_at = 9
        diagram.lanes = ["Phones", "JBL"]
        desk.toggle_voice.reset_mock()
        desk.services = Mock()
        with patch.object(desk.services, "set_default") as make:
            Console.toggle_edge(desk, "win0")
            make.assert_called_once_with("{phones}")  # radio: the old default goes dark
            self.assertEqual(desk.refresh_at, 0)
            desk.toggle_voice.assert_not_called()  # never the mic or the tuner
            app.toggle_listen.reset_mock()
            Console.toggle_edge(desk, "win1")  # the lit default: Windows cannot send nowhere
            make.assert_called_once()
            app.show_warning.assert_called_once()
            self.assertIn("Windows에서 지원하지 않습니다", app.show_warning.call_args.args[1])
            jbl.muted = True
            Console.toggle_edge(desk, "win1")  # muted: the click unmutes it
            jbl.apply.assert_called_once_with(75, False)
            make.assert_called_once()
        app.toggle_listen.assert_not_called()

    def test_output_cards_open_their_own_device_and_the_preset_popup_tunes(self):
        from audio_tower.qtui.console import Console

        phones = SimpleNamespace(name="Phones", capture=False)
        desk = SimpleNamespace(diagram=SimpleNamespace(lanes=["Phones"]),
                               endpoints=SimpleNamespace(items={"a": phones}),
                               device_dialog=Mock(return_value="sheet"), app=Mock())
        self.assertEqual(Console.lane_dialog(desk, 0), "sheet")
        desk.device_dialog.assert_called_once_with(phones)
        self.assertIsNone(Console.lane_dialog(desk, 1))  # no second device: a warning
        desk.app.show_warning.assert_called_once()

        from audio_tower.tune.presets import PRESETS
        versions = list(PRESETS)
        app = Mock(state="idle", monitor_on=True, autotune_on=False, autotune_version=versions[0])
        desk = SimpleNamespace(app=app, preset=Mock(current=Mock(return_value=1)), render=Mock())
        Console.choose_preset(desk)
        app.toggle_listen.assert_called_once_with(versions[1])  # mic on: tuned now
        app.monitor_on = False
        Console.choose_preset(desk)
        self.assertEqual(app.autotune_version, versions[1])  # mic off: the next start uses it
        app.update_buttons.assert_called_once()
        self.assertEqual(app.toggle_listen.call_count, 1)

    def test_preview_restores_dual_without_turning_on_a_mic(self):
        from audio_tower.qtui.console import Console
        desk = Console.__new__(Console)
        desk.app = Mock(state="idle", monitor_on=True, dual=True)
        desk.view = Mock()
        desk.app.is_cable.return_value = True
        desk.preview = Mock(active=False)
        desk.app.toggle_destination.side_effect = lambda cable: setattr(desk.app, "dual", False)
        desk.preview.start.side_effect = lambda name: setattr(desk.preview, "active", True)
        desk.preview.stop.side_effect = lambda: setattr(desk.preview, "active", False)
        desk.node_devices = {"local": SimpleNamespace(name="MiniFuse")}
        desk.toggle_preview()
        desk.app.toggle_destination.assert_called_once_with(False)
        desk.app.dual = False
        desk.toggle_preview()
        desk.app.both_outputs.assert_called_once()
        desk.app.monitor_on = False
        desk.toggle_preview()
        desk.app.toggle_monitor.assert_not_called()
        desk.app.both_outputs.assert_called_once()

    def test_stop_all_offers_one_step_back(self):
        from audio_tower.qtui.console import STOP_TIP, Console
        from audio_tower.qtui.kit import Root, pill

        root = Root()
        self.addCleanup(root.destroy)
        app = Mock(monitor_on=True, dual=False, outputs=[(3, "Headphones")], autotune_on=True,
                   autotune_version=2, state="idle", mirror_output="")
        app.toggle_monitor.side_effect = lambda **_: setattr(app, "monitor_on", not app.monitor_on)
        app.toggle_listen.side_effect = lambda version: setattr(app, "monitor_on", True)
        output = Mock(get=Mock(return_value="Headphones"))
        desk = SimpleNamespace(app=app, root=root, stereo=Mock(active=False), preview=Mock(active=False),
                               view=SimpleNamespace(monitor_output=output, local_index=0, cable_index=None),
                               restore_dual=False, undo=None, undo_id=None, render=Mock(),
                               stop_button=pill("모두 중지"))
        for name in ("stop_preview", "stop_voice", "offer_undo", "clear_undo", "restart_all",
                     "stop_all", "toggle_share", "toggle_preview"):
            setattr(desk, name, getattr(Console, name).__get__(desk))
        Console.stop_or_undo(desk)  # 모두 중지
        self.assertFalse(app.monitor_on)
        self.assertEqual(desk.stop_button.text(), "다시 켜기")
        Console.stop_or_undo(desk)  # 다시 켜기: the mic comes back with its tune, to the same output
        app.toggle_listen.assert_called_once_with(2)
        output.current.assert_called_with(0)
        self.assertTrue(app.monitor_on)
        self.assertEqual(desk.stop_button.text(), "모두 중지")
        self.assertEqual(desk.stop_button.toolTip(), STOP_TIP)
        # Nothing was on: nothing to bring back.
        app.monitor_on = False
        Console.stop_all(desk)
        self.assertIsNone(desk.undo)

    def test_device_dialog_applies_live_and_cancel_restores(self):
        from audio_tower.qtui.console import Console
        from audio_tower.qtui.kit import Root

        root = Root()
        self.addCleanup(root.destroy)
        row = SimpleNamespace(name="Main Left/Right(2- MiniFuse 1 Start)", percent=26,
                              muted=False, apply=Mock())
        desk = SimpleNamespace(host=None, app=Mock(), root=root)
        sheet = Console.device_dialog(desk, row)
        QApplication.processEvents()
        row.apply.assert_not_called()  # opening changes nothing
        sheet.volume.setValue(60)
        row.apply.assert_called_with(60, False)  # while dragging, no 적용 button
        sheet.mute.setChecked(True)
        row.apply.assert_called_with(60, True)
        sheet.cancel()
        row.apply.assert_called_with(26, False)  # back to what it was
        self.assertFalse(sheet.isVisible())


@unittest.skipIf(QApplication is None or sys.platform != "win32", "PySide6 on Windows required")
class AppShellTests(unittest.TestCase):
    def setUp(self):
        qt()

    def test_page_starts_private_keeps_its_cards_still_and_stops_both_paths(self):
        import tempfile
        from pathlib import Path

        sys.path.insert(0, str(Path(__file__).parent))
        from test_recorder import FakeAudio

        from audio_tower.qtui import kit
        from audio_tower.ui import controller

        root = kit.Root()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as folder, \
                patch("audio_tower.platforms.windows.desktop.desktop_folder", return_value=Path(folder)), \
                patch("audio_tower.platforms.windows.desktop.settings_file", return_value=Path(folder) / "prefs.json"), \
                patch("audio_tower.qtui.dialogs.notice"):
            app = controller.RecorderApp(root, FakeAudio())
            desk = app.console
            QApplication.processEvents()
            self.assertIs(root.centralWidget().parent(), root)  # the shell, not the studio
            self.assertFalse(app.monitor_on)
            self.assertFalse(desk.stereo.active)
            self.assertTrue(desk.on_page(desk.home))
            self.assertFalse(desk.on_page(app.view.body))
            self.assertEqual(desk.tabs["map"].property("on"), "true")
            self.assertEqual(desk.toolbar.title.text(), "소리 길")
            desk.show_video()
            self.assertFalse(desk.on_page(desk.home))
            self.assertTrue(desk.on_page(desk.video.frame))
            self.assertFalse(app.monitor_on or desk.stereo.active)
            desk.show_studio()
            self.assertTrue(desk.on_page(app.view.body))
            self.assertEqual(desk.tabs["studio"].property("on"), "true")
            self.assertEqual(desk.tabs["map"].property("on"), "false")
            self.assertEqual(desk.toolbar.title.text(), "녹음실")
            desk.show_map()
            root.resize(1280, 760)
            QApplication.processEvents()
            desk.render()  # the page draws from the controller's state without errors
            self.assertEqual(set(desk.diagram.spots),
                             {"voice", "tune", "chrome", "apps", "windows", "lane0", "lane1", "virtual"})
            if not desk.voice.isEnabled():
                # The mic switch never sits all grey and silent: it says why.
                self.assertTrue(desk.voice.toolTip())
            places = {key: card.geometry() for key, card in desk.diagram.cards.items()}
            # Every summary part says something, from the routing state.
            words = desk.summary.words()
            self.assertEqual(len([w for w in words if w]), 9)
            self.assertTrue(words[0].endswith("듣는 소리") or words[0] == "가상 마이크로 가는 소리")
            self.assertIn("녹화에 담길 소리", words)
            for text in words + desk.diagram.texts() + [desk.explain.full()]:
                self.assertNotIn("·", text)
            # Another state: words and colours change, no card moves or resizes.
            app.monitor_on = True
            desk.render()
            QApplication.processEvents()
            self.assertEqual({k: c.geometry() for k, c in desk.diagram.cards.items()}, places)
            app.monitor_on = False
            app.toggle_monitor = Mock()
            app.monitor_on = True
            desk.stereo = SimpleNamespace(active=True, stop=Mock())
            desk.stop_all()
            desk.stereo.stop.assert_called_once()
            app.toggle_monitor.assert_called_once()
            desk.close()
            root.after_cancel(app.poll_id)


if __name__ == "__main__":
    unittest.main()
