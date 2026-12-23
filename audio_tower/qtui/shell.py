"""The Mac window around every view: a sidebar (보기 and a 상태 footer) and a unified
toolbar over the content (the page title on the left, the window-wide controls on the right).

The console builds these and keeps the behaviour; this module only draws.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from ..words import say
from ..core.scenes import SHORTCUTS, shortcut
from ..ui.routing import obj, subject
from . import theme
from .app_mixer import Elided
from .kit import (
    Announcer,
    Motion,
    Ring,
    announce,
    ease_out,
    focus_ring,
    key_focus,
    moving,
    peak_fraction,
    section,
    separator,
)
from .theme import AMBER, LINE, QUIET, SELECTED, TEXT, WHITE, polish

ROW_HEIGHT = 30
GLYPH = 16
# Below this window width the sidebar folds to a rail of glyphs (COMPACT wide) and the status
# sentence moves into the toolbar beside the title: the views were laid out for the width a
# 1280 px window leaves beside a rail, not beside the full sidebar.
FOLD_BELOW = 1440
COMPACT = 60
# Folded, a rail row is its glyph over the view's own name, the page title's words (on two
# lines where it is too wide for the rail), so the rail is never a row of bare icons to recall.
# Every rail row keeps room for two lines, so the glyphs sit on one even step.
RAIL_ROW = 56
RAIL_TOP = 6  # the glyph's top in a rail row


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
    elif key == "keyfind":
        # 키 찾기: a note under a magnifier's lens, its handle down to the right.
        p.drawEllipse(QPointF(6.6, 6.6), 5.0, 5.0)
        p.drawLine(QPointF(10.2, 10.2), QPointF(14.2, 14.2))
        p.drawLine(QPointF(7.6, 3.6), QPointF(7.6, 8.4))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(6.2, 8.6), 1.6, 1.25)
    elif key == "scene":
        # 장면: a saved setup, one card in front of another.
        p.drawRoundedRect(QRectF(1.75, 5.25, 10.5, 9), 2, 2)
        back = QPainterPath(QPointF(4.25, 2.75))
        back.lineTo(QPointF(12.25, 2.75))
        back.quadTo(QPointF(14.25, 2.75), QPointF(14.25, 4.75))
        back.lineTo(QPointF(14.25, 11.75))
        p.drawPath(back)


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
        self.tip = f"{text} ({shortcut})"
        # Work the view does while another is on screen (키 찾기 listening, or its answer not
        # seen yet): a 14 px ring in apps blue at the row's end, in the glyph's place on the
        # rail. It sits over the row, so nothing in the row moves when it comes or goes.
        self.busy = ""  # what the ring says: "" none, or its words (키 찾는 중)
        self.busy_ring = Ring(14, "chrome", parent=self)
        self.busy_ring.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.busy_ring.hide()
        self.plate = 0.0  # the selection plate's strength, 0 to 1
        self._fade = None  # (began, from, to, seconds)
        self.motion = Motion(self._step)

    def set_compact(self, compact: bool) -> None:
        if compact != self.compact:
            self.compact = compact
            # The stylesheet keeps the row's height (theme: SideItem[compact]), so a re-polish
            # (the focus ring's keyfocus) never shrinks a rail row back to a sidebar row's.
            polish(self, compact=compact)
            self.setFixedHeight(RAIL_ROW if compact else ROW_HEIGHT)
            self._place_busy()
            self.update()

    def set_busy(self, words: str = "", fraction: float = 0.0) -> None:
        """The row's ring: words (키 찾는 중, 키 찾기 결과 있음) and how full it is (the
        settling while listening, closed for an answer waiting); "" takes it away. The words
        join the row's tooltip and accessible description."""
        if words:
            self.busy_ring.set_fraction(fraction)
        if words != self.busy:
            self.busy = words
            self.busy_ring.setVisible(bool(words))
            self._describe()
            self.update()  # the rail's glyph gives the ring its place

    def _describe(self) -> None:
        on = self.property("on") == "true"
        said = ", ".join(w for w in ("선택됨" if on else "", self.busy) if w)
        if self.accessibleDescription() != said:
            self.setAccessibleDescription(said)
        tip = f"{self.tip}\n{self.busy}" if self.busy else self.tip
        if self.toolTip() != tip:
            self.setToolTip(tip)

    def _place_busy(self) -> None:
        size = self.busy_ring.width()
        if self.compact:  # the glyph's place, centred on it
            self.busy_ring.move(round((self.width() - size) / 2), RAIL_TOP + (GLYPH - size) // 2)
        else:  # the row's end, on its middle
            self.busy_ring.move(self.width() - 10 - size, (self.height() - size) // 2)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_busy()

    def set_on(self, on: bool) -> None:
        value = "true" if on else "false"
        if self.property("on") != value:
            self.setProperty("on", value)
            self._describe()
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
        if not (self.compact and self.busy):  # on the rail, the ring stands in the glyph's place
            p.save()
            left = (self.width() - GLYPH) / 2 if self.compact else 10
            p.translate(left, RAIL_TOP if self.compact else (self.height() - GLYPH) / 2)
            _glyph_path(p, self.key, QColor(WHITE if on else QUIET))
            p.restore()
        if self.compact:
            # The name sits in a fixed two-line slot under the glyph, centred in it, so a
            # one-line name (소리 길) and a wrapped one (앱별 / 믹서) share one middle: no
            # row ends in an empty line under its words.
            font = theme.font(11, "medium")
            slot = 2 * QFontMetrics(font).lineSpacing()
            top = RAIL_TOP + GLYPH + 3
            p.setPen(QColor(WHITE if on else TEXT))
            p.setFont(font)
            p.drawText(QRectF(rect.left() + 2, top, rect.width() - 4, slot),
                       int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
                           | Qt.TextFlag.TextWordWrap), self.text())
            p.end()
            return
        p.setPen(QColor(WHITE if on else TEXT))
        p.setFont(self.font())
        p.drawText(rect.adjusted(10 + GLYPH + 9, 0, -8, 0),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())
        p.end()


# What 키 찾기 is doing while another page is on screen, as its row and the status say it.
FINDING = {"listening": "키 찾는 중", "answer": "키 찾기 결과 있음"}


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
            item = SideItem(key, text, getattr(owner, action), say(f"Ctrl+{number}"))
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
        self.aside = ""  # work going on off its page (set_finding), for a screen reader
        self.said = ""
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
        # A new sentence is read out once it holds (the toolbar's copy of it, shown while
        # this footer is folded, stays silent: one voice for one status).
        self.reader = Announcer(self.status)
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
        self.reader.say(first)
        polish_tone = {"red": "red"}.get(tone) or ""
        if (self.status.property("tone") or "") != polish_tone:
            polish(self.status, tone=polish_tone)
        self.more.configure(text=more.replace("\n", ", "), tone=more_tone or "quiet")
        self.ring.set_role(role)
        self.ring.set_fraction(fraction if role else 0.0)
        self.said = text
        self._describe()
        if self.ring.toolTip() != text:
            self.ring.setToolTip(text)

    def _describe(self) -> None:
        said = "\n".join(w for w in (self.said, self.aside) if w)
        self.ring.setAccessibleDescription(said)
        self.status.setAccessibleDescription(said)

    def set_finding(self, kind=None, fraction: float = 0.0) -> None:
        """키 찾기 at work off its page: listening (kind "listening", fraction its settling) or
        an answer not seen yet ("answer"); None while there is nothing to show. Its row (and
        its place on the rail) holds the ring; the status's description says it."""
        words = FINDING.get(kind, "")
        item = self.items.get("keyfind")
        if item is not None:
            item.set_busy(words, 1.0 if kind == "answer" else fraction)
        if words != self.aside:
            self.aside = words
            self._describe()


class HelpButton(QPushButton):
    """macOS's round help button: a question mark in a bordered circle. Opens the F1 sheet."""

    SIZE = 28  # a 22 px bezel with room around it for the focus ring

    def __init__(self, action, tip):
        super().__init__("")
        self.setObjectName("Help")
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("도움말과 단축키")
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
        # A short notice beside the controls (a scene that could not be applied in full),
        # right-aligned next to the 장면 button; empty, it keeps its room, so nothing moves.
        self.note = Elided(tone="quiet", size=13)
        self.note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.note.setAccessibleName("알림")
        self.row.addWidget(self.note, 1)
        self.row.addStretch(0)

    def set_title(self, text: str) -> None:
        if self.title.text() != text:
            self.title.setText(text)

    def show_status(self, text: str, tone: str, role=None, fraction: float = 0.0,
                    aside: str = "") -> None:
        """The same status as the sidebar's footer, on one line (shown while it is folded);
        aside: work going on off its page (키 찾는 중), for a screen reader."""
        self.words.configure(text=text.replace("\n", ", "))
        polish_tone = {"red": "red"}.get(tone) or ""
        if self.words.property("tone") != polish_tone:
            polish(self.words, tone=polish_tone)
        self.ring.set_role(role)
        self.ring.set_fraction(fraction if role else 0.0)
        said = "\n".join(w for w in (text, aside) if w)
        self.ring.setAccessibleDescription(said)
        self.words.setAccessibleDescription(said)

    def add(self, widget, gap: int = 0) -> None:
        if gap:
            self.row.addSpacing(gap)
        self.row.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)

    def say(self, text: str, tone: str = "quiet") -> None:
        """The notice beside the controls: one sentence, yellow (amber) when something needs
        the owner's attention; "" clears it. A scene's notice (ui.scenes.Notice) carries
        shorter forms, the point first, said when the whole does not fit (at 1280 there is
        about 260 px, less beside 되돌리기); the whole is then the tooltip, and it is always
        what a screen reader hears."""
        self.note.configure(text=text, tone=tone, brief=getattr(text, "brief", ()) or "")
        self.note.setAccessibleDescription(text)
        announce(self.note, text)  # a load, a refusal, a deletion: said once, as it appears


class SceneButton(QPushButton):
    """The toolbar's 장면 pull-down: a popup button's box with an up-down chevron at the
    right, the 장면 glyph and what the app is in: 장면 with none recalled, the scene's name
    while the app is still in it, "NAME에서 바뀜" in secondary text once something was
    changed by hand (its tooltip names each change: 장면은 X, 지금 Y), and "NAME, 일부 빠짐"
    (the name in label colour, 일부 빠짐 in yellow) while the app is as a recall left it that
    had to leave out a device not connected; the tooltip names the device. A device that
    comes back finishes the scene by itself (the console's finish), so the tooltip says it is
    back only while that waits (a take running) or was given up (changed by hand since).
    The scene's Ctrl+Shift key sits quietly at the right, before the chevron, in a slot of
    its own (KEY_SLOT, the widest key), so the number is learned by seeing it; a scene with
    no number leaves the slot empty. It keeps one width whatever it says (WIDTH and the key's
    slot): a long name loses its end (the words after it stay), and the whole is the tooltip.
    A click opens the menu (action)."""

    WIDTH = 184  # the glyph, the words and the chevron; the key's slot comes on top
    KEY_SLOT = "Ctrl+Shift+4"  # the widest key: its slot keeps this width, shown or not
    KEY_GAP = 10  # between the words' room and the key
    CHANGED = "에서 바뀜"
    PARTIAL = ", 일부 빠짐"

    def __init__(self, action):
        super().__init__("")
        self.setObjectName("Scene")
        self.key_font = theme.font(11, "medium", tabular=True)
        self.key_room = QFontMetrics(self.key_font).horizontalAdvance(self.KEY_SLOT) + self.KEY_GAP
        self.setFixedWidth(self.WIDTH + self.key_room)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("장면")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.name, self.changed, self.missing, self.drift = "", False, (), ()
        self.back, self.wait, self.key = (), "", ""
        self.chevron = QIcon(str(theme.CHEVRON))
        self.clicked.connect(lambda: action())
        self._describe()

    def suffix(self) -> str:
        if not self.name:
            return ""
        return self.CHANGED if self.changed else self.PARTIAL if self.missing else ""

    def words(self) -> str:
        return self.name + self.suffix() if self.name else "장면"

    def show_scene(self, name: str, changed: bool, missing=(), drift=(), back=(),
                   wait: str = "", key: str = "") -> None:
        """key: the scene's Ctrl+Shift key ("" for a scene with no number); missing: (device, connected now) for what the recall left out ([] for none);
        drift: what changed by hand since, one line each (Chrome 공유: 장면은 켜짐, 지금
        꺼짐), named in the tooltip so the owner can tell going back from overwriting; back:
        the left-out devices connected again; wait: when a scene waits to be finished, what
        it waits for (녹음이 끝나면)."""
        missing = tuple(missing) if name and not changed else ()
        drift = tuple(drift) if name and changed else ()
        back = tuple(back) if name else ()
        key = key if name else ""
        shown = (self.name, self.changed, self.missing, self.drift, self.back, self.wait, self.key)
        if (name, changed, missing, drift, back, wait, key) != shown:
            self.name, self.changed, self.missing = name, bool(name) and changed, missing
            self.drift, self.back, self.wait, self.key = drift, back, wait, key
            self._describe()
            self.update()

    def _describe(self) -> None:
        if not self.name:
            tip = say("장면: 저장한 설정을 한 번에 불러옵니다 (Ctrl+Shift+1~4)")
        elif self.changed:
            lines = [f"‘{self.name}’에서 바뀐 설정", *self.drift] if self.drift else [
                f"장면 ‘{self.name}’{obj(self.name)} 불러온 뒤 직접 바꾼 설정이 있습니다"]
            if self.back:
                # Changed by hand since a partial load: the scene is left as it is.
                back = ", ".join(self.back)
                lines.append(f"{back}{subject(back)} 다시 연결되었습니다. 장면으로 돌아가면 빠졌던 부분도 불러옵니다")
            lines.append("메뉴에서 장면으로 돌아가거나 현재 상태로 덮어쓸 수 있습니다")
            tip = "\n".join(lines)
        elif self.missing:
            away = ", ".join(device for device, back in self.missing if not back)
            back = ", ".join(device for device, back in self.missing if back)
            lines = [f"장면 ‘{self.name}’: 연결되지 않은 장치가 쓰는 부분만 빼고 불러왔습니다"]
            if away:
                lines.append(f"{away}{subject(away)} 연결되어 있지 않습니다")
            if back:
                lines.append(f"{back}{subject(back)} 다시 연결되었습니다. "
                             f"{self.wait or '곧'} 마저 불러옵니다")
            tip = "\n".join(lines)
        else:
            tip = f"장면: {self.name}" + (f" ({self.key})" if self.key else "")
        self.setToolTip(tip)
        self.setAccessibleDescription(f"{self.words()}, {self.key}" if self.key else self.words())

    def paintEvent(self, event):
        super().paintEvent(event)  # the bordered box: rest, hover, pressed and the focus ring
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        left = 10
        p.save()
        p.translate(left, (self.height() - GLYPH) / 2)
        _glyph_path(p, "scene", QColor(QUIET))
        p.restore()
        text_left = left + GLYPH + 7
        # The key's slot is the name's room when there is no key: the name starts where it
        # always does, so nothing moves; only less of a long name is cut.
        room = self.width() - text_left - 26 - (self.key_room if self.key else 0)
        if self.key:
            # The key in its own slot, right-aligned against the chevron, quiet: it names the
            # scene's number without competing with the name.
            p.setFont(self.key_font)
            p.setPen(QColor(QUIET))
            p.drawText(QRectF(text_left + room, 0, self.key_room, self.height()),
                       int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), self.key)
        font = theme.font(13)  # a popup's value: regular, as the 소리 길 popups set it
        metrics = QFontMetrics(font)
        p.setFont(font)
        box = QRectF(text_left, 0, room, self.height())
        align = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        suffix = self.suffix()
        if not suffix:
            p.setPen(QColor(TEXT))
            p.drawText(box, align, metrics.elidedText(self.words(), Qt.TextElideMode.ElideRight,
                                                      max(0, room)))
        else:
            # Cut the name, never the words after it.
            tail = metrics.horizontalAdvance(suffix)
            name = metrics.elidedText(self.name, Qt.TextElideMode.ElideRight, max(0, room - tail))
            if not self.changed:
                name += suffix[0]  # the comma is the name's; only 일부 빠짐 is yellow
                suffix = suffix[1:]
            p.setPen(QColor(QUIET if self.changed else TEXT))
            p.drawText(box, align, name)
            p.setPen(QColor(QUIET if self.changed else AMBER))
            p.drawText(box.adjusted(metrics.horizontalAdvance(name), 0, 0, 0), align, suffix)
        size = 12
        self.chevron.paint(p, self.width() - 18, (self.height() - size) // 2, size, size)
        p.end()


class SceneRow(QWidget):
    """A row of the 장면 menu, as a macOS menu item with a subtitle: the scene's name (with
    its check while the app is in it) and its Ctrl+Shift key, and under it, in quiet 11 px,
    what choosing it would change right now (지금과 같음 when nothing would): the changes
    given (the console gives the one that matters most) and, with more, 외 N개 for the rest,
    which the row's tooltip lists. The changes run to MAX_LINE and then on to a second line,
    broken between two changes; only what two lines cannot hold is cut with …. A change
    that cuts my voice to the virtual mic's listeners, or a part left out for a device not
    connected, is in yellow: a risky load shows before it happens.

    The menu keeps the row's behaviour: it is transparent to the mouse, so the menu hovers,
    triggers and shows the action's tooltip as for its own rows, and the row draws the
    menu's highlight while its action is the active one."""

    LEFT, RIGHT = 27, 17  # the menu's own text and key-equivalent columns
    MAX_LINE = 520  # the widest a line of changes asks the menu to be; past it, a second line
    LINES = 2  # the most lines of changes; past them the last is cut

    def __init__(self, menu, action, name, keys, changes, checked=False, more=0):
        super().__init__(menu)
        self.menu, self.action = menu, action
        self.name, self.keys, self.checked = name, keys, checked
        self.changes = list(changes) or [("지금과 같음", False)]
        self.more = more if changes else 0  # changes not shown, counted after the last
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.font, self.small = theme.font(13), theme.font(11)
        big, little = QFontMetrics(self.font), QFontMetrics(self.small)
        self.top = 5
        self.second = self.top + big.lineSpacing() + 1
        self.lines = self.wrap(self.MAX_LINE)
        self.setFixedHeight(self.second + len(self.lines) * little.lineSpacing() + 6)

    def sizeHint(self):
        big, little = QFontMetrics(self.font), QFontMetrics(self.small)
        head = big.horizontalAdvance(self.name) + (big.horizontalAdvance(self.keys) + 28 if self.keys else 0)
        line = max(sum(little.horizontalAdvance(text) for text, _ in pieces) for pieces in self.lines)
        return QSize(self.LEFT + max(head, min(self.MAX_LINE, line)) + self.RIGHT, self.height())

    def line(self) -> str:
        return ", ".join(words for words, _ in self.changes) + (
            f" 외 {self.more}개" if self.more else "")

    def wrap(self, width) -> list[list[tuple[str, bool]]]:
        """The changes as at most LINES lines of (words, risky) pieces no wider than width:
        a line breaks between two changes (a change too long for a line alone breaks at a
        space), and what the last line cannot hold is cut with …."""
        little = QFontMetrics(self.small)
        last = len(self.changes) - 1
        todo = [(words + (", " if index < last else " " if self.more else ""), risky)
                for index, (words, risky) in enumerate(self.changes)]
        if self.more:
            todo.append((f"외 {self.more}개", False))
        lines, pieces, x = [], [], 0
        while todo:
            text, risky = todo.pop(0)
            advance = little.horizontalAdvance(text.rstrip())
            if x + advance <= width:
                pieces.append((text, risky))
                x += little.horizontalAdvance(text)
                continue
            if len(lines) == self.LINES - 1:  # the last line: cut here
                cut = little.elidedText(text, Qt.TextElideMode.ElideRight, int(width - x))
                pieces.append((cut if cut.strip(" ,…") else "…", risky))
                todo = []
                break
            if pieces:  # the change starts the next line
                lines.append(pieces)
                pieces, x = [], 0
                todo.insert(0, (text, risky))
                continue
            # Alone and still too long: as many words as fit, the rest on the next line.
            words = text.split(" ")
            fit = max((n for n in range(1, len(words))
                       if little.horizontalAdvance(" ".join(words[:n])) <= width), default=0)
            if fit == 0:  # one word wider than a line: cut it there
                pieces.append((little.elidedText(text, Qt.TextElideMode.ElideRight, width), risky))
                lines.append(pieces)
                pieces, x = [], 0
                continue
            lines.append([(" ".join(words[:fit]), risky)])
            todo.insert(0, (" ".join(words[fit:]), risky))
        if pieces:
            lines.append(pieces)
        return lines[:self.LINES] or [[("", False)]]

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        enabled = self.action.isEnabled()
        lit = enabled and self.menu.activeAction() is self.action
        if lit:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, round(.12 * 255)))
            p.drawRoundedRect(QRectF(self.rect()), 5, 5)
        ink = QColor(WHITE if lit else TEXT if enabled else theme.FAINT)
        quiet = QColor(QUIET if enabled else theme.FAINT)
        if self.checked:
            mark = QPainterPath(QPointF(10, self.top + 9))
            mark.lineTo(13.5, self.top + 12.5)
            mark.lineTo(19.5, self.top + 5.5)
            p.setPen(QPen(ink, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(mark)
        big, little = QFontMetrics(self.font), QFontMetrics(self.small)
        right = self.width() - self.RIGHT
        p.setFont(self.font)
        p.setPen(ink)
        keys_w = big.horizontalAdvance(self.keys) + 28 if self.keys else 0
        head = QRectF(self.LEFT, self.top, right - self.LEFT, big.lineSpacing())
        align = int(Qt.AlignmentFlag.AlignVCenter)
        p.drawText(head, align | int(Qt.AlignmentFlag.AlignLeft),
                   big.elidedText(self.name, Qt.TextElideMode.ElideRight, int(head.width() - keys_w)))
        if self.keys:
            p.drawText(head, align | int(Qt.AlignmentFlag.AlignRight), self.keys)
        # The changes, each in its own tone, on the lines wrap() made (again, should the menu
        # have come out narrower than the row asked).
        p.setFont(self.small)
        room = right - self.LEFT
        lines = self.lines if room >= self.MAX_LINE else self.wrap(room)
        for row, pieces in enumerate(lines):
            x, base = float(self.LEFT), self.second + row * little.lineSpacing() + little.ascent()
            for text, risky in pieces:
                p.setPen(QColor(AMBER) if risky and enabled else quiet)
                p.drawText(QPointF(x, base), text)
                x += little.horizontalAdvance(text)
        p.end()


class _SlotRow(QStyledItemDelegate):
    """One row of SceneSlots: a slot (its Ctrl+Shift key, the scene in it or 비어 있음), the
    단축키 없음 heading, or a scene with no number; a grip on every row that can be dragged."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option, index):
        kind = index.data(SceneSlots.KIND)
        return QSize(0, SceneSlots.HEAD if kind == "head" else SceneSlots.ROW)

    def paint(self, p, option, index):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect)
        kind, name = index.data(SceneSlots.KIND), index.data(SceneSlots.NAME)
        middle = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if kind == "head":
            # A grouped list's section label: what the rows under it have in common.
            p.setFont(theme.font(11, "semibold"))
            p.setPen(QColor(QUIET))
            p.drawText(r.adjusted(SceneSlots.PAD, 4, 0, 0), middle, "단축키 없음")
            p.restore()
            return
        chosen = option.state & QStyle.StateFlag.State_Selected and name
        if chosen:
            # The grey of a selection (never a role colour), brighter while the list has
            # the keyboard: the row Alt+Up and Alt+Down move.
            selection = QColor(WHITE)
            selection.setAlphaF(.14 if self.view.hasFocus() else .08)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(selection)
            p.drawRoundedRect(r.adjusted(4, 2, -4, -2), 6, 6)
        elif index.data(SceneSlots.RULE) and index.row() - 1 != self.view.chosen_row():
            # One hairline between rows of a group, inset 14 px both sides as a grouped
            # list's; none touches the selection, above or below it (as a Mac list).
            p.setPen(QPen(QColor(LINE), 1))
            p.drawLine(QPointF(r.left() + SceneSlots.PAD, r.top() + .5),
                       QPointF(r.right() - SceneSlots.PAD, r.top() + .5))
        if index.row() == self.view.target:
            # Where a dragged scene would land: the focus ring's blue, as a Mac list shows a
            # drop target.
            ring = QColor(theme.FOCUS)
            ring.setAlphaF(.55)
            p.setPen(QPen(ring, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(5, 3, -5, -3), 6, 6)
        if kind == "slot":
            p.setFont(theme.font(13, tabular=True))
            p.setPen(QColor(QUIET))
            p.drawText(r.adjusted(SceneSlots.PAD, 0, 0, 0), middle, shortcut(index.data(SceneSlots.SLOT)))
        font = theme.font(13)
        p.setFont(font)
        room = r.width() - SceneSlots.NAME_X - SceneSlots.PAD - 12 - 14
        if name:
            p.setPen(QColor(TEXT))
            p.drawText(r.adjusted(SceneSlots.NAME_X, 0, 0, 0), middle,
                       QFontMetrics(font).elidedText(name, Qt.TextElideMode.ElideRight, int(room)))
            # The grip: three short lines in the sidebar's 1.5 px weight.
            p.setPen(QPen(QColor(QUIET), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            x, y = r.right() - SceneSlots.PAD - 12, r.center().y()
            for dy in (-4, 0, 4):
                p.drawLine(QPointF(x, y + dy), QPointF(x + 12, y + dy))
        else:
            p.setPen(QColor(QUIET))
            p.drawText(r.adjusted(SceneSlots.NAME_X, 0, 0, 0), middle,
                       "비어 있음" if kind == "slot" else "없음")
        p.restore()


class SceneSlots(QListWidget):
    """장면 단축키's list: the four slots, Ctrl+Shift+1 to 4, each with its scene or 비어
    있음, then under 단축키 없음 the scenes with no number. A scene is moved by dragging it
    onto another place, or with 위로 옮기기 and 아래로 옮기기 (Alt+Up and Alt+Down): it
    trades places with its neighbour, so a scene moved onto a taken slot gives that scene its
    own place, and one moved down past slot 4 loses its number. The keys belong to the rows;
    nothing moves but the names. changed fires on every move and every change of the
    chosen row."""

    ROW = 36
    HEAD = 30
    PAD = 14
    NAME_X = PAD + 96 + 14  # past "Ctrl+Shift+4" at 13px with tabular figures
    MOST = 9  # rows shown before the list scrolls
    KIND, NAME, SLOT, PLACE, RULE = (Qt.ItemDataRole.UserRole + n for n in range(5))

    changed = Signal()

    def __init__(self, slots, rest, current=""):
        super().__init__()
        self.setObjectName("SceneOrder")
        self.setAccessibleName("장면 단축키")
        self.setItemDelegate(_SlotRow(self))
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(False)  # the target row draws its own ring
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(
            f"QListWidget#SceneOrder {{ background: {theme.BG}; border: 1px solid {theme.EDGE};"
            f" border-radius: 10px; padding: 4px 0; outline: none; }}")
        self.slots = list(slots) + [None] * (SHORTCUTS - len(slots))
        self.rest = list(rest)
        self.target = -1  # the row a drag is over
        self._fill(current)
        # The hairlines beside the selection come and go with it.
        self.currentRowChanged.connect(lambda _row: (self.viewport().update(), self.changed.emit()))

    # --- the places: 0 to 3 are the slots, 4 and on the scenes with no number -------------
    def arrangement(self):
        return list(self.slots), list(self.rest)

    def _place_of(self, name):
        if name in self.slots:
            return self.slots.index(name)
        return SHORTCUTS + self.rest.index(name) if name in self.rest else None

    def chosen_row(self) -> int:
        """The row drawn as the selection (a scene's), -1 when none is."""
        item = self.currentItem()
        return self.currentRow() if item is not None and item.data(self.NAME) else -1

    def place(self):
        """The chosen scene's place, None when no scene is chosen."""
        item = self.currentItem()
        return self._place_of(item.data(self.NAME)) if item and item.data(self.NAME) else None

    def _fill(self, current=""):
        self.blockSignals(True)
        self.clear()
        rows = [("slot", name, slot) for slot, name in enumerate(self.slots, 1)]
        rows.append(("head", None, 0))
        rows += [("rest", name, 0) for name in self.rest] or [("rest", None, 0)]
        for index, (kind, name, slot) in enumerate(rows):
            item = QListWidgetItem(name or "")
            item.setData(self.KIND, kind)
            item.setData(self.NAME, name)
            item.setData(self.SLOT, slot)
            item.setData(self.RULE, index not in (0, SHORTCUTS + 1) and kind != "head")
            flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled
            if name:
                flags |= Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled
            item.setFlags(flags)
            item.setText(name or ("비어 있음" if kind == "slot" else ""))
            self.addItem(item)
        height = sum(self.HEAD if k == "head" else self.ROW for k, _, _ in rows[:self.MOST])
        self.setFixedHeight(height + 10)
        chosen = next((r for r in range(self.count()) if self.item(r).data(self.NAME) == current), None)
        if chosen is None:
            chosen = next((r for r in range(self.count()) if self.item(r).data(self.NAME)), -1)
        self.setCurrentRow(chosen)
        self.blockSignals(False)

    def _moved(self, name):
        self._fill(name)
        self.viewport().update()
        self.changed.emit()

    def can_move(self, step: int) -> bool:
        place = self.place()
        if place is None:
            return False
        if step < 0:
            return place > 0
        return place < SHORTCUTS or place < SHORTCUTS + len(self.rest) - 1

    def move(self, step: int) -> None:
        """Trade places with the neighbour place one up (-1) or down (1), keeping the scene
        chosen. An empty slot is a place too; past slot 4 the scene loses its number."""
        if not self.can_move(step):
            return
        place = self.place()
        name = self.currentItem().data(self.NAME)
        self._trade(place, place + step)
        self._moved(name)

    def _trade(self, a, b):
        places = self.slots + self.rest
        if b >= len(places):  # down past the last slot with no scene under it
            places.append(None)
        places[a], places[b] = places[b], places[a]
        self.slots = places[:SHORTCUTS]
        self.rest = [n for n in places[SHORTCUTS:] if n]

    def drop(self, source: int, row: int) -> None:
        """A scene dragged from one row onto another (row -1: under the last). Onto a slot
        it takes that slot, the scene there taking its old place; onto the heading or a
        scene with no number it loses its number and lands there."""
        item = self.item(source)
        name = item.data(self.NAME) if item else None
        if not name:
            return
        place = self._place_of(name)
        kind = self.item(row).data(self.KIND) if 0 <= row < self.count() else "end"
        if kind == "slot":
            target = row  # the four slot rows lead the list
            if target == place:
                return
            if place < SHORTCUTS:
                self._trade(place, target)
            else:
                other = self.slots[target]
                self.rest.remove(name)
                if other:
                    self.rest.insert(place - SHORTCUTS, other)
                self.slots[target] = name
        else:
            at = (0 if kind == "head" else len(self.rest) if kind == "end"
                  else self.rest.index(self.item(row).data(self.NAME))
                  if self.item(row).data(self.NAME) else len(self.rest))
            # It takes the place of the row it is dropped on (that scene steps aside).
            if place < SHORTCUTS:
                self.slots[place] = None
            else:
                self.rest.remove(name)
            self.rest.insert(min(at, len(self.rest)), name)
        self._moved(name)

    # --- dragging: the rows stay; the names trade places on the drop ----------------------
    def dragMoveEvent(self, event):
        row = self.indexAt(event.position().toPoint()).row()
        if row != self.target:
            self.target = row
            self.viewport().update()
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self.target = -1
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        row = self.indexAt(event.position().toPoint()).row()
        source = self.currentRow()
        self.target = -1
        # Ignored, so the view never moves an item itself: the places are rebuilt instead.
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        self.drop(source, row)

    def keyPressEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.AltModifier and event.key() in (
                Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.move(-1 if event.key() == Qt.Key.Key_Up else 1)
            return
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and not event.modifiers():
            # Up and Down walk the scenes only (an empty slot or the heading is no stop).
            step = -1 if event.key() == Qt.Key.Key_Up else 1
            row = self.currentRow() + step
            while 0 <= row < self.count() and not self.item(row).data(self.NAME):
                row += step
            if 0 <= row < self.count():
                self.setCurrentRow(row)
            return
        super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.viewport().update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.viewport().update()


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
