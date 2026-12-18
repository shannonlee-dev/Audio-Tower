"""The Mac window around every view: a sidebar (보기 and a 상태 footer) and a unified
toolbar over the content (the page title on the left, the window-wide controls on the right).

The console builds these and keeps the behaviour; this module only draws.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import theme
from .app_mixer import Elided
from .kit import (
    Motion,
    Ring,
    ease_out,
    focus_ring,
    key_focus,
    moving,
    peak_fraction,
    section,
    separator,
)
from .theme import QUIET, SELECTED, TEXT, WHITE, polish

ROW_HEIGHT = 30
GLYPH = 16
# Below this window width the sidebar folds to a rail of glyphs (COMPACT wide) and the status
# sentence moves into the toolbar beside the title: the views were laid out for the width a
# 1280 px window leaves beside a rail, not beside the full sidebar.
FOLD_BELOW = 1440
COMPACT = 60


# --- sidebar glyphs: one 1.5 px line weight, drawn on a 16 px grid --------------------------

def _glyph_path(p: QPainter, key: str, color: QColor) -> None:
    pen = QPen(color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if key == "map":
        # 소리 길: where a sound starts, a curve, where it is heard.
        path = QPainterPath(QPointF(4.2, 11.8))
        path.cubicTo(QPointF(8, 11.8), QPointF(8, 4.2), QPointF(11.8, 4.2))
        p.drawPath(path)
        p.drawEllipse(QPointF(2.8, 11.8), 1.6, 1.6)
        p.drawEllipse(QPointF(13.2, 4.2), 1.6, 1.6)
    elif key == "mixer":
        # 앱별 믹서: three faders at different levels.
        for x, knob in ((3.5, 10.5), (8, 5.5), (12.5, 8.5)):
            p.drawLine(QPointF(x, 2), QPointF(x, knob - 1.8))
            p.drawLine(QPointF(x, knob + 1.8), QPointF(x, 14))
            p.drawEllipse(QPointF(x, knob), 1.8, 1.8)
    elif key == "video":
        # 녹화 소리: a recording mark, a dot inside a ring.
        p.drawEllipse(QPointF(8, 8), 6.2, 6.2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(8, 8), 2.6, 2.6)
    elif key == "studio":
        # 녹음실: a microphone on its stand.
        p.drawRoundedRect(QRectF(5.6, 1.6, 4.8, 8), 2.4, 2.4)
        arc = QPainterPath(QPointF(3.2, 7.4))
        arc.cubicTo(QPointF(3.2, 13), QPointF(12.8, 13), QPointF(12.8, 7.4))
        p.drawPath(arc)
        p.drawLine(QPointF(8, 11.6), QPointF(8, 14.4))
        p.drawLine(QPointF(5.6, 14.4), QPointF(10.4, 14.4))


class Glyph(QWidget):
    """A sidebar glyph on its own (for a key in the F1 sheet or a heading)."""

    def __init__(self, key, color=QUIET, parent=None):
        super().__init__(parent)
        self.key, self.color = key, color
        self.setFixedSize(GLYPH, GLYPH)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _glyph_path(p, self.key, QColor(self.color))
        p.end()


class SideItem(QPushButton):
    """A sidebar row: a line glyph and the view's name, a rounded grey plate when it is the
    view on screen. property on = "true" while selected. Tab reaches it, Up and Down walk
    the rows, Space or Enter opens it. The plate fades in (PLATE_IN) on the row chosen and
    out a little quicker (PLATE_OUT) on the one left; nothing moves."""

    PLATE_IN, PLATE_OUT = 0.15, 0.1

    def __init__(self, key, text, action, shortcut):
        super().__init__(text)
        self.key = key
        self.setObjectName("SideItem")
        self.setAccessibleName(text)
        self.setToolTip(f"{text} ({shortcut})")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedHeight(ROW_HEIGHT)
        self.setFont(theme.font(13, "medium"))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.clicked.connect(lambda: action())
        self.setProperty("on", "false")
        self.neighbours: list[SideItem] = []
        self.compact = False
        self.plate = 0.0  # the selection plate's strength, 0 to 1
        self._fade = None  # (began, from, to, seconds)
        self.motion = Motion(self._step)

    def set_compact(self, compact: bool) -> None:
        if compact != self.compact:
            self.compact = compact
            self.update()

    def set_on(self, on: bool) -> None:
        value = "true" if on else "false"
        if self.property("on") != value:
            self.setProperty("on", value)
            self.setAccessibleDescription("선택됨" if on else "")
            goal = 1.0 if on else 0.0
            if moving(self):
                self._fade = (time.monotonic(), self.plate, goal,
                              self.PLATE_IN if on else self.PLATE_OUT)
                self.motion.start()
            else:
                self._fade = None
                self.plate = goal
            self.update()

    def _step(self):
        if self._fade is None or not moving(self):
            self._fade = None
            self.plate = 1.0 if self.property("on") == "true" else 0.0
            self.motion.stop()
        else:
            began, start, end, seconds = self._fade
            k = (time.monotonic() - began) / seconds
            self.plate = start + (end - start) * ease_out(k)
            if k >= 1:
                self._fade, self.plate = None, end
                self.motion.stop()
        self.update()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self.neighbours:
            index = self.neighbours.index(self)
            step = -1 if event.key() == Qt.Key.Key_Up else 1
            self.neighbours[(index + step) % len(self.neighbours)].setFocus(Qt.FocusReason.TabFocusReason)
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        on = self.property("on") == "true"
        if self.plate > 0:
            plate = QColor(SELECTED)
            plate.setAlphaF(self.plate)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(plate)
            p.drawRoundedRect(rect, theme.CONTROL_RADIUS, theme.CONTROL_RADIUS)
        if not on and self.underMouse():
            hover = QColor(WHITE)
            hover.setAlphaF(.05)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(hover)
            p.drawRoundedRect(rect, theme.CONTROL_RADIUS, theme.CONTROL_RADIUS)
        if key_focus(self):
            focus_ring(p, rect, theme.CONTROL_RADIUS)
        p.save()
        left = (self.width() - GLYPH) / 2 if self.compact else 10
        p.translate(left, (self.height() - GLYPH) / 2)
        _glyph_path(p, self.key, QColor(WHITE if on else QUIET))
        p.restore()
        if self.compact:
            p.end()
            return
        p.setPen(QColor(WHITE if on else TEXT))
        p.setFont(self.font())
        p.drawText(rect.adjusted(10 + GLYPH + 9, 0, -8, 0),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())
        p.end()


class Sidebar(QWidget):
    """보기 with one row per view, then a 상태 footer: a 14 px ring and the status sentence."""

    def __init__(self, views, owner):
        super().__init__()
        self.setObjectName("Sidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(theme.SIDEBAR_WIDTH)
        self.compact = False
        column = QVBoxLayout(self)
        column.setContentsMargins(10, 18, 10, 16)
        column.setSpacing(0)
        self.head = head = section("보기")
        head.setContentsMargins(10, 0, 0, 6)
        column.addWidget(head)
        self.items: dict[str, SideItem] = {}
        for number, (key, text, action) in enumerate(views, 1):
            item = SideItem(key, text, getattr(owner, action), f"Ctrl+{number}")
            column.addWidget(item)
            column.addSpacing(2)
            self.items[key] = item
        for item in self.items.values():
            item.neighbours = list(self.items.values())
        column.addStretch(1)
        column.addWidget(separator())
        column.addSpacing(14)
        self.foot = foot = section("상태")
        foot.setContentsMargins(10, 0, 0, 8)
        column.addWidget(foot)
        self.status_row = status = QHBoxLayout()
        status.setContentsMargins(10, 0, 6, 0)
        status.setSpacing(8)
        self.ring = Ring(14, None, name="상태")
        status.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignTop)
        # The words keep one height whatever they say: the sentence's two lines and the
        # second line under it are always reserved, so nothing above moves when a recording
        # adds its line or a sentence wraps.
        self.words = QWidget()
        lines = QVBoxLayout(self.words)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(3)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setFont(theme.font(13, "medium"))
        self.status.setAccessibleName("상태")
        self.status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        lines.addWidget(self.status)
        self.more = Elided(tone="quiet", size=12)
        small = QFontMetrics(theme.font(12)).lineSpacing() + 2
        self.more.setFixedHeight(small)
        lines.addWidget(self.more)
        lines.addStretch(1)
        sentence = QFontMetrics(self.status.font()).lineSpacing()
        self.words.setFixedHeight(2 * sentence + 3 + small)
        status.addWidget(self.words, 1)
        column.addLayout(status)

    def set_compact(self, compact: bool) -> None:
        """Fold to a rail of glyphs (each row keeps its name as tooltip and accessible name)
        with the status ring alone at the foot, or open to the full sidebar."""
        if compact == self.compact:
            return
        self.compact = compact
        self.setFixedWidth(COMPACT if compact else theme.SIDEBAR_WIDTH)
        for widget in (self.head, self.foot, self.words, self.status):
            widget.setVisible(not compact)
        inner = COMPACT - 20
        self.status_row.setContentsMargins(*((inner - self.ring.width()) // 2, 0, 0, 0) if compact
                                           else (10, 0, 6, 0))
        for item in self.items.values():
            item.set_compact(compact)

    def show_status(self, text: str, tone: str, role=None, fraction: float = 0.0,
                    more_tone: str = "") -> None:
        """The status: a whole sentence, then (after a line break) a quieter second line.
        tone colours the sentence (red for a fault), more_tone the second line (red while
        recording); role and fraction draw the ring (None: nothing is live, a grey ring)."""
        first, _, more = text.partition("\n")
        if self.status.text() != first:
            self.status.setText(first)
        polish_tone = {"red": "red"}.get(tone) or ""
        if (self.status.property("tone") or "") != polish_tone:
            polish(self.status, tone=polish_tone)
        self.more.configure(text=more.replace("\n", ", "), tone=more_tone or "quiet")
        self.ring.set_role(role)
        self.ring.set_fraction(fraction if role else 0.0)
        self.ring.setAccessibleDescription(text)
        if self.ring.toolTip() != text:
            self.ring.setToolTip(text)


class HelpButton(QPushButton):
    """macOS's round help button: a question mark in a bordered circle. Opens the F1 sheet."""

    SIZE = 28  # a 22 px bezel with room around it for the focus ring

    def __init__(self, action, tip):
        super().__init__("")
        self.setObjectName("Help")
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("단축키")
        self.setToolTip(tip)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.clicked.connect(lambda: action())

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(3.5, 3.5, -3.5, -3.5)
        p.setPen(QPen(QColor(theme.HOVER), 1))
        p.setBrush(QColor(theme.HOVER if self.underMouse() else theme.RAISED))
        p.drawEllipse(rect)
        if key_focus(self):
            focus_ring(p, QRectF(self.rect()), self.SIZE / 2)
        p.setPen(QColor(TEXT))
        p.setFont(theme.font(13, "semibold"))
        p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), "?")
        p.end()


class Toolbar(QWidget):
    """The unified toolbar: the page title (20 px semibold) on the left; add() puts the
    window-wide controls on the right, in order."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Toolbar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(theme.TOOLBAR_HEIGHT)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(32, 0, 18, 0)
        self.row.setSpacing(12)
        self.title = QLabel("")
        polish(self.title, kind="heading")
        self.title.setAccessibleName("페이지 제목")
        self.row.addWidget(self.title)
        # The status beside the title, only while the sidebar is folded (FOLD_BELOW).
        self.status = QWidget()
        line = QHBoxLayout(self.status)
        line.setContentsMargins(14, 0, 0, 0)
        line.setSpacing(8)
        self.ring = Ring(14, None, name="상태")
        line.addWidget(self.ring)
        self.words = Elided(size=13, weight="medium")
        self.words.setAccessibleName("상태")
        line.addWidget(self.words, 1)
        self.status.hide()
        self.row.addWidget(self.status, 1)
        self.row.addStretch(0)

    def set_title(self, text: str) -> None:
        if self.title.text() != text:
            self.title.setText(text)

    def show_status(self, text: str, tone: str, role=None, fraction: float = 0.0) -> None:
        """The same status as the sidebar's footer, on one line (shown while it is folded)."""
        self.words.configure(text=text.replace("\n", ", "))
        polish_tone = {"red": "red"}.get(tone) or ""
        if self.words.property("tone") != polish_tone:
            polish(self.words, tone=polish_tone)
        self.ring.set_role(role)
        self.ring.set_fraction(fraction if role else 0.0)
        self.ring.setAccessibleDescription(text)

    def add(self, widget, gap: int = 0) -> None:
        if gap:
            self.row.addSpacing(gap)
        self.row.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)


def status_ring(recording: bool, sending: bool, listening: bool, preview: bool,
                peak: float = 0.0, fault: bool = False):
    """The 상태 ring's (role, fraction): red while recording or failing, the virtual mic's
    orange while sending, my voice's green while I only listen, purple for final listen
    alone; the measured peak on the shared dB scale. Nothing live: (None, 0)."""
    if fault:
        return "record", 0.0
    role = ("record" if recording else "virtual" if sending else "voice" if listening
            else "listen" if preview else None)
    return role, peak_fraction(peak) if role else 0.0
