"""앱별 믹서: every app that played sound, as a Settings-style grouped list with its Windows
volume, mute and the optional Volume Booster gain. Drawn from booster.AudioHost state on every
tick.

It also holds the parts both Settings-style pages build from (앱별 믹서, 녹화 소리): the
centred reading column, section headings and footnotes, grouped-list rows, sound codes and
glyphs, and the capsule status tags.
"""

from __future__ import annotations

from ..words import say
import math
import time

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core.routes import device_label
from . import theme
from .dialogs import Sheet
from .kit import UNDO_MS, Combo, Group, MarkRow, PlayState, Watch, pill, separator, set_why
from .theme import polish

PAGE_STYLE = f"""
QSlider[muted="true"]::groove:horizontal {{ background: {theme.mix(theme.TRACK, theme.CARD, .45)}; }}
QSlider[muted="true"]::sub-page:horizontal {{ background: {theme.TRACK}; }}
"""

# A Settings page reads in one centred column at most this wide: on a wide window the room
# left over goes to both sides, so a row's name, sliders and state stay one short glance apart.
READING = 960
MARGIN = 32  # the least room either side of the column
TOP, BOTTOM = 24, 40
SECTION_GAP = 28  # between one section's footnote and the next heading
INSET = Group.INSET  # a grouped row's left and right padding
LEAD = 24  # a row's leading code or glyph
LEAD_GAP = 12

# Column widths of the apps list: a number is fixed pixels, ("s", n, cap) a stretch share up
# to cap pixels. The heading captions and the rows use the same spec with size-ignoring cells,
# so the columns line up whatever the text inside; past the caps the room opens before the
# state column, which stays at the group's right edge.
COLUMNS = (LEAD, ("s", 30, 300), ("s", 34, 330), ("s", 36, 350), 76)
SPACING = 16
ROW_HEIGHT = 52
# Which apps can be boosted is the 볼륨 엔진's own list (the apps it finds with a sound
# session on an output device, less Audio Tower itself); Audio Tower has no way to add one.
BOOST_OFF = ("이 앱은 추가 증폭할 수 없습니다. 증폭할 수 있는 앱은 볼륨 엔진이 정하고, "
             "Audio Tower에서 넣을 수 없습니다.")
# In place of the 추가 증폭 slider for an app the 볼륨 엔진 cannot boost: a quiet dash in the
# reading's column, so the cell never reads as a broken slider and three such rows are not
# three times the same words. The reason is said once, under the list (BOOST_RULE); each
# cell keeps it on hover and for a screen reader, which hears NOT_LISTED.
NOT_LISTED = "증폭 못 함"
NOT_LISTED_MARK = "—"
BOOST_RULE = "추가 증폭할 수 있는 앱은 볼륨 엔진이 정하고, Audio Tower에서 넣을 수 없습니다."
NO_SINK = "증폭에는 여분의 출력 장치가 필요합니다."
RESET_TEXT, UNDO_TEXT = "증폭 모두 해제", "다시 켜기"
RESET_TIP = "모든 앱의 추가 증폭을 100%로 되돌립니다"
UNDO_TIP = "방금 해제한 증폭을 다시 켭니다"
WAITING = say("Volume Booster 연결 중")
# Every word the state column says, so its ring keeps one place (kit.PlayState).
STATE_WORDS = ("재생 중", "음소거", "대기", "증폭 중", "앱 종료됨", "오류")

WEIGHTS = {"regular": 400, "medium": 500, "semibold": 600, "bold": 700}


def output_label(name):
    """An output as 소리 길 names it (device_label: "JBL Tour Pro 3 (헤드폰)"), and Windows'
    own endpoint name for its tooltip when the two differ."""
    label = device_label(name or "")
    return label, (name if name and label != name else "")


def type_css(size, weight="regular"):
    """The app stylesheet sets every widget's size, so a label's own size goes in CSS too."""
    return f"font-size: {round(size)}px; font-weight: {WEIGHTS[weight]};"


def typeset(widget, size, weight="regular", tabular=False):
    widget.setFont(theme.font(size, weight, tabular=tabular))
    widget.setStyleSheet(type_css(size, weight))


# --- status tags: a capsule tinted with its meaning, its words in the same hue -------------------

def tag_style(kind, role=None):
    """A tag's colours. in: the sound is in service, tinted with its role (theme.ROLE_COLORS or
    a colour); check: the owner has to look (yellow); out: not in service (grey); error: red.
    The words are the hue lifted toward white, so they read at 4.5:1 or more on the tint."""
    if kind == "out":
        back, ink = theme.rgba(theme.WHITE, .07), theme.mix(theme.QUIET, theme.TEXT, .25)
    else:
        color = {"check": theme.AMBER, "error": theme.RED}.get(kind) or theme.ROLE_COLORS.get(
            role, role or theme.CHROME)
        back, ink = theme.rgba(color, .16), theme.mix(color, theme.WHITE, .35)
    return f"background: {back}; color: {ink}; border: 0;"


class Tag(QLabel):
    """A short state as a capsule of one fixed size: a changed state changes only its words
    and tint, never its place or size."""

    WIDTH, HEIGHT = 76, 22

    def __init__(self, width=WIDTH):
        super().__init__()
        self.kind = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedSize(width, self.HEIGHT)
        self.setFont(theme.font(12, "semibold"))


def tag(width=Tag.WIDTH):
    return Tag(width)


def paint_tag(label, kind, text, role=None):
    """Show text on a tag (Tag) as kind (tag_style) in role's tint."""
    style = (tag_style(kind, role) + f" border-radius: {label.height() // 2}px; "
             + type_css(12, "semibold"))
    label.kind = kind
    if label.text() != text:
        label.setText(text)
    if label.styleSheet() != style:
        label.setStyleSheet(style)


# --- codes and glyphs: what a row is about, as the 소리 길 cards name it -------------------------

def app_glyph(size=22) -> QPixmap:
    """An app whose program is not known: a neutral window tile, never a letter (a letter would
    read as a sound code: V, C, M)."""
    ratio = 2.0
    pixmap = QPixmap(round(size * ratio), round(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    fill = QColor(theme.WHITE)  # QColor does not read a stylesheet rgba(): it gave opaque black
    fill.setAlphaF(.08)
    p.setBrush(fill)
    p.drawRoundedRect(QRectF(0, 0, size, size), 6, 6)
    p.setPen(QPen(QColor(theme.QUIET), 1.3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(5, 6, size - 10, size - 12), 2, 2)
    p.drawLine(QPointF(5, 9.5), QPointF(size - 5, 9.5))
    p.end()
    return pixmap


def faded(pixmap, opacity=.45) -> QPixmap:
    """An idle app's icon, greyed back into the card."""
    out = QPixmap(pixmap.size())
    out.setDevicePixelRatio(pixmap.devicePixelRatio())
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setOpacity(opacity)
    p.drawPixmap(0, 0, pixmap)
    p.end()
    return out


# The type ramp (DESIGN.md, The Three Steps Rule): a code's letter takes the largest step that
# fits 55% of its badge, never below 11, so a 20 px badge reads 11 and a 24 px one 13.
RAMP = (11, 12, 13, 15, 20, 22)


def code_letter_px(size):
    return max([step for step in RAMP if step <= size * .55] or [RAMP[0]])


class Code(QLabel):
    """A sound's code, the one badge every view draws (paths, console, gamebar, mixer reuse
    it): a rounded square with its letter (V, C, M), tinted with its role while the sound
    runs, grey while it does not. Other apps never take a letter (it would read as one of
    those codes): show_icon puts the program's own icon in its place (app_glyph's neutral
    tile when it is not known), greyed while the app is not heard. on is read by tests and
    screen readers' descriptions."""

    def __init__(self, letter, color, size=20, name=""):
        super().__init__(letter)
        self.color, self.on, self.icon = color, None, None
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAccessibleName(name or letter)
        self.paint(False)

    def show_icon(self, pixmap):
        """The program's icon (a QPixmap), in place of a letter."""
        if pixmap is self.icon:
            return
        self.icon = pixmap
        on, self.on = self.on, None
        self.paint(bool(on))

    def show_letter(self, letter):
        if self.icon is None and self.text() == letter:
            return
        self.icon = None
        self.setText(letter)
        on, self.on = self.on, None
        self.paint(bool(on))

    def paint(self, on):
        if on == self.on:
            return
        self.on = on
        if self.icon is not None:
            self.setStyleSheet("background: transparent;")
            self.setPixmap(self.icon if on else faded(self.icon))
            return
        size = self.height()  # a two-letter code (MR) is wider, never taller
        back = theme.rgba(self.color, .2) if on else theme.rgba(theme.WHITE, .08)
        ink = self.color if on else theme.QUIET
        self.setStyleSheet(f"background: {back}; color: {ink}; border-radius: {round(size * .3)}px;"
                           f" font-size: {code_letter_px(size)}px; font-weight: 700;")


def stroke(color, width=1.4):
    return QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin)


def draw_glyph(p, key, color):
    """One line glyph in a 16 px box at the painter's origin, in one stroke weight."""
    p.setPen(stroke(color))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if key == "game":  # a game controller
        body = QPainterPath(QPointF(4.6, 4.6))
        body.lineTo(11.4, 4.6)
        body.cubicTo(QPointF(14, 4.6), QPointF(15.2, 9.5), QPointF(14.6, 11.6))
        body.cubicTo(QPointF(14.1, 13.2), QPointF(12.3, 12.9), QPointF(11.2, 11))
        body.lineTo(4.8, 11)
        body.cubicTo(QPointF(3.7, 12.9), QPointF(1.9, 13.2), QPointF(1.4, 11.6))
        body.cubicTo(QPointF(.8, 9.5), QPointF(2, 4.6), QPointF(4.6, 4.6))
        p.drawPath(body)
        p.drawLine(QPointF(3.9, 7.8), QPointF(6.5, 7.8))
        p.drawLine(QPointF(5.2, 6.5), QPointF(5.2, 9.1))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(10.4, 8.4), .9, .9)
        p.drawEllipse(QPointF(12, 6.9), .9, .9)
    elif key == "team":  # a headset with its microphone
        p.drawArc(QRectF(2.8, 2.2, 10.4, 10.4), 0, 180 * 16)
        p.drawRoundedRect(QRectF(2.2, 7.4, 2.8, 4.6), 1.2, 1.2)
        p.drawRoundedRect(QRectF(11, 7.4, 2.8, 4.6), 1.2, 1.2)
        boom = QPainterPath(QPointF(12.4, 12))
        boom.quadTo(QPointF(12.2, 14.2), QPointF(9.2, 14.2))
        p.drawPath(boom)
    elif key == "bell":  # an alert
        bell = QPainterPath(QPointF(4.3, 11))
        bell.lineTo(4.3, 7.6)
        bell.cubicTo(QPointF(4.3, 3.4), QPointF(11.7, 3.4), QPointF(11.7, 7.6))
        bell.lineTo(11.7, 11)
        p.drawPath(bell)
        p.drawLine(QPointF(2.9, 11), QPointF(13.1, 11))
        p.drawArc(QRectF(6.5, 11.6, 3, 2.6), 180 * 16, 180 * 16)
        p.drawLine(QPointF(8, 2.4), QPointF(8, 3.3))
    elif key == "speaker":
        body = QPainterPath(QPointF(2.5, 6.3))
        for x, y in ((5.2, 6.3), (8.4, 3.4), (8.4, 12.6), (5.2, 9.7), (2.5, 9.7)):
            body.lineTo(x, y)
        body.closeSubpath()
        p.drawPath(body)
        p.drawArc(QRectF(8, 5.2, 4.4, 5.6), -55 * 16, 110 * 16)
        p.drawArc(QRectF(8.4, 3.1, 6.6, 9.8), -55 * 16, 110 * 16)
    elif key == "muted":  # the speaker with its sound crossed out
        body = QPainterPath(QPointF(2.5, 6.3))
        for x, y in ((5.2, 6.3), (8.4, 3.4), (8.4, 12.6), (5.2, 9.7), (2.5, 9.7)):
            body.lineTo(x, y)
        body.closeSubpath()
        p.drawPath(body)
        p.drawLine(QPointF(10.6, 6.2), QPointF(14, 9.8))
        p.drawLine(QPointF(14, 6.2), QPointF(10.6, 9.8))
    else:  # headphones
        p.drawArc(QRectF(2.8, 2.6, 10.4, 10.4), 0, 180 * 16)
        p.drawRoundedRect(QRectF(2.2, 8, 2.8, 4.8), 1.2, 1.2)
        p.drawRoundedRect(QRectF(11, 8, 2.8, 4.8), 1.2, 1.2)


class Glyph(QWidget):
    """A row's glyph where the sound has no code (게임 소리, 팀원 목소리, 알림, a device): the
    code's rounded square with a line drawing, tinted with its role while the sound runs."""

    def __init__(self, key, color=theme.CHROME, size=LEAD, name=""):
        super().__init__()
        self.key, self.color, self.on = key, color, False
        self.setFixedSize(size, size)
        if name:
            self.setAccessibleName(name)

    def paint(self, on):
        if on != self.on:
            self.on = on
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = self.width()
        p.setPen(Qt.PenStyle.NoPen)
        back = QColor(self.color if self.on else theme.WHITE)
        back.setAlphaF(.2 if self.on else .08)
        p.setBrush(back)
        p.drawRoundedRect(QRectF(0, 0, size, size), size * .3, size * .3)
        p.translate((size - 16) / 2, (size - 16) / 2)
        draw_glyph(p, self.key, self.color if self.on else theme.QUIET)
        p.end()


# --- the Settings page: one centred column of headed groups ---------------------------------

def settings_page(style=""):
    """A page that scrolls as a whole, its content in one column at most READING wide,
    centred in the window. Returns (page, scroller, column layout)."""
    page = QWidget()
    page.setObjectName("Page")
    page.setStyleSheet(PAGE_STYLE + style)
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    scroller = QScrollArea()
    scroller.setWidgetResizable(True)
    scroller.setFrameShape(QFrame.Shape.NoFrame)
    scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroller.viewport().setAutoFillBackground(False)
    content = QWidget()
    content.setObjectName("Page")
    column = QVBoxLayout(content)
    column.setSpacing(0)
    column.setContentsMargins(MARGIN, TOP, MARGIN, BOTTOM)

    def fit():
        room = content.width()
        left = max(MARGIN, (room - READING) // 2)
        right = max(MARGIN, room - READING - left)
        margins = column.contentsMargins()
        if (margins.left(), margins.right()) != (left, right):
            column.setContentsMargins(left, TOP, right, BOTTOM)

    Watch(content, QEvent.Type.Resize, fit)
    scroller.setWidget(content)
    outer.addWidget(scroller)
    return page, scroller, column


HEADING_HEIGHT = 28  # one height for every heading, with a button at its right or not
TITLE = 15  # DESIGN's Title role: a group heading over its grouped list


def heading(text, action=None, lead=None):
    """A group's heading in the Title role (15 px semibold, as Windows 장치 on 소리 길) over the
    group, its left edge on the group's text, an optional code before it and an optional
    button (or any widget) at its right. Every
    heading is as tall as a button, so each group sits the same distance under its title.
    Returns (heading widget, title)."""
    holder = QWidget()
    holder.setFixedHeight(HEADING_HEIGHT)
    line = QHBoxLayout(holder)
    line.setContentsMargins(INSET, 0, 0, 0)
    line.setSpacing(8)
    if lead is not None:
        line.addWidget(lead, 0, Qt.AlignmentFlag.AlignVCenter)
    title = Text(text, size=TITLE, weight="semibold")
    line.addWidget(title, 1, Qt.AlignmentFlag.AlignVCenter)
    if action is not None:
        line.addWidget(action, 0, Qt.AlignmentFlag.AlignVCenter)
    return holder, title


def section(column, text, action=None, first=False, lead=None):
    """Start a section: room above (none for the first), the heading, then 6 px to its group."""
    if not first:
        column.addSpacing(SECTION_GAP)
    holder, title = heading(text, action, lead)
    column.addWidget(holder)
    column.addSpacing(6)
    return title


def footnote(text="", tone="quiet"):
    """The secondary words under a group, as Settings explains a group below it."""
    note = Text(text, tone=tone, size=12)
    note.setWordWrap(True)
    note.setContentsMargins(INSET, 0, INSET, 0)
    return note


def group_line(group, lead=None, height=44, spacing=LEAD_GAP):
    """A row on a grouped list (kit.Group), built by the caller: a separator first if rows
    came before, inset to where the text starts (past a lead), as macOS draws it. Returns
    (row, its layout) with the lead in place; kit.Marks can tint the row (MarkRow)."""
    if group.rows:
        rule = QWidget()
        box = QHBoxLayout(rule)
        box.setContentsMargins(INSET + (LEAD + spacing if lead is not None else 0), 0, 0, 0)
        box.addWidget(separator())
        group.list.addWidget(rule)
    row = MarkRow()
    row.setFixedHeight(height)
    line = QHBoxLayout(row)
    line.setContentsMargins(INSET, 0, INSET, 0)
    line.setSpacing(spacing)
    if lead is not None:
        line.addWidget(lead, 0, Qt.AlignmentFlag.AlignVCenter)
    group.list.addWidget(row)
    group.rows.append(row)
    return row, line


class Text(QLabel):
    """A QLabel that also answers Tk's configure(text=..., fg=...)."""

    def __init__(self, text="", tone=None, kind=None, tabular=False, size=None, weight="regular"):
        super().__init__(text)
        props = {k: v for k, v in (("tone", tone), ("kind", kind)) if v}
        if props:
            polish(self, **props)
        if tabular or size:
            typeset(self, size or 13, weight, tabular)

    def configure(self, text=None, tone=None, **_options):
        if text is not None and text != self.text():
            self.setText(text)
        if tone is not None and tone != self.property("tone"):
            polish(self, tone=tone)

    config = configure


class Elided(QLabel):
    """One line cut with … when its room is narrow; the full text is then the tooltip.
    It never asks for the width of its text, so a long message cannot push its neighbours.

    Sentences are cut at the end. A device name is cut in the middle (``mode=ElideMiddle``):
    its end, such as (Realtek(R) Audio) or (VB-Audio Virtual Cable), tells two devices apart.
    A list can carry a brief (configure(brief=...): 내 목소리와 앱 3개), said instead of the
    whole when the whole does not fit, so the line sums up instead of stopping mid-word.
    brief may also be several, shortest last: the first that fits is said."""

    def __init__(self, tone=None, size=13, weight="regular", tabular=False,
                 mode=Qt.TextElideMode.ElideRight):
        super().__init__()
        self._full = ""
        self._brief = ""
        self._tip = ""  # said on hover when the whole line shows (a short state's full cause)
        self._mode = mode
        if tone:
            polish(self, tone=tone)
        typeset(self, size, weight, tabular)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def full(self):
        return self._full

    def configure(self, text=None, tip=None, tone=None, brief=None, **_options):
        changed = False
        if text is not None and text != self._full:
            self._full, changed = text, True
        if brief is not None and brief != self._brief:
            self._brief, changed = brief, True
        if tip is not None and tip != self._tip:
            self._tip, changed = tip, True
        if tone is not None and tone != (self.property("tone") or ""):
            polish(self, tone=tone)
        if changed:
            self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        metrics, room = self.fontMetrics(), max(0, self.width())
        said = self._full
        if self._brief and metrics.horizontalAdvance(said) > room:
            briefs = (self._brief,) if isinstance(self._brief, str) else self._brief
            said = next((b for b in briefs if metrics.horizontalAdvance(b) <= room), briefs[-1])
        shown = metrics.elidedText(said, self._mode, room)
        if shown != self.text():
            self.setText(shown)
        tip = self._full if shown != self._full else self._tip
        if tip != self.toolTip():
            self.setToolTip(tip)


class Slider(QSlider):
    """A role-coloured slider in steps (boost moves by 5%). The wheel scrolls the page
    instead of changing a level under the pointer.

    undo=True: Windows keeps what the slider sets, so a double click puts back the level
    from before the owner's last change (and a second double click returns to it). A level
    that changes from outside (another app, Windows) forgets that point."""

    def __init__(self, low, high, step, role=None, undo=False):
        super().__init__(Qt.Orientation.Horizontal)
        self.step = step
        self.undo = undo
        self.before = None  # the value before the owner's last change, for a double click
        self._start = self._earlier = None  # at the press: the value, and the point to go back to
        self._pressed = 0.0
        self.setRange(low // step, high // step)
        self.setPageStep(max(1, 10 // step))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(22)
        if role:
            polish(self, role=role)

    def amount(self):
        return self.value() * self.step

    def put(self, value):
        value = round(value / self.step)
        if value != self.value():
            self._remember(None)  # changed from outside: the old point means nothing now
        self.blockSignals(True)
        self.setValue(value)
        self.blockSignals(False)

    def _remember(self, value):
        if not self.undo or value == self.before:
            return
        self.before = value
        tip = "" if value is None else f"두 번 클릭하면 {value * self.step}%로 되돌립니다"
        self.setToolTip(tip)
        self.setAccessibleDescription(tip)

    def mousePressEvent(self, event):
        self._earlier, self._start = self.before, self.value()
        self._pressed = time.monotonic()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self._start is not None and self.value() != self._start:
            self._remember(self._start)
        self._start = None

    def keyPressEvent(self, event):
        start = self.value()
        super().keyPressEvent(event)
        if self.value() != start:
            self._remember(start)

    def mouseDoubleClickEvent(self, event):
        # The double click's first press, if it came, already ran: go back to the point from
        # before it.
        first = time.monotonic() - self._pressed <= QApplication.doubleClickInterval() / 1000
        target = self._earlier if first else self.before
        if not self.undo or target is None or target == self.value():
            super().mouseDoubleClickEvent(event)
            return
        self._start = None
        self._remember(self.value())
        self.setValue(target)  # as a key would: the row applies it to Windows
        event.accept()

    def wheelEvent(self, event):
        event.ignore()


class MuteButton(QPushButton):
    """An app's mute as macOS draws it beside a volume slider: a borderless speaker button,
    its sound waves while the app is heard, crossed out while muted. A screen reader and the
    tooltip name what a click does (음소거, 음소거 해제) and for which app; the size never
    changes with the state."""

    def __init__(self, action):
        super().__init__()
        self.muted, self.app, self.words = False, "", ""
        self.setFixedSize(30, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        polish(self, flat=True)
        self.clicked.connect(lambda: action())
        self.show_muted(False)

    def show_muted(self, muted, app=None):
        if app is not None:
            self.app = app
        words = "음소거 해제" if muted else "음소거"
        name = f"{self.app} {words}".strip()
        if (muted, words, name) != (self.muted, self.words, self.accessibleName()):
            self.muted, self.words = muted, words
            self.setToolTip(words)
            self.setAccessibleName(name)
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate((self.width() - 16) / 2, (self.height() - 16) / 2)
        draw_glyph(p, "muted" if self.muted else "speaker",
                   theme.QUIET if self.muted else theme.TEXT)
        p.end()


def cells(layout, widgets):
    """Lay widgets out on COLUMNS: fixed cells keep their width, the rest share by stretch up
    to their caps; what is left past the caps opens before the last (state) column, which
    stays at the right edge. The state column is never narrower than its PlayState, whose
    width follows the font found, so the ring and words end on the column's right edge."""
    for index, (widget, spec) in enumerate(zip(widgets, COLUMNS, strict=True)):
        if index == len(COLUMNS) - 1:
            layout.addStretch(0)  # a spacer takes no SPACING of its own
            spec = max(spec, PlayState.width_for(STATE_WORDS))
        if isinstance(spec, tuple):
            widget.setSizePolicy(QSizePolicy.Policy.Ignored, widget.sizePolicy().verticalPolicy())
            widget.setMinimumWidth(0)
            widget.setMaximumWidth(spec[2])
            layout.addWidget(widget, spec[1])
        else:
            widget.setFixedWidth(spec)
            layout.addWidget(widget, 0)


def db_text(percent):
    return "0.0 dB" if percent <= 100 else f"+{20 * math.log10(percent / 100):.1f} dB"


def is_chrome(key):
    return (key or "").casefold().removesuffix(".exe") == "chrome"


_TILE = []


def tile():
    """The neutral tile for an app whose program is not known, drawn once."""
    if not _TILE:
        _TILE.append(app_glyph())
    return _TILE[0]


def initial(name):
    name = (name or "").strip()
    return name[:1].upper() if name else "?"


class AppMixer:
    def __init__(self, root, host, names=None):
        self.root = root
        self.host = host
        # The programs behind the sessions (console.AppNames, shared with the 다른 앱 card):
        # each app's own icon for its row. None (tests, off Windows): the neutral tile.
        self.names = names
        self.controls = host.controls
        self.rows = {}
        self.devices = []
        self.agreed = set()  # spare devices the owner agreed to mute for a boost, this session
        self.frame, self.scroller, column = settings_page()
        page = self.frame

        # 앱: each app that played sound, its columns captioned on the heading's own line.
        captions = QHBoxLayout()
        captions.setContentsMargins(INSET + 1, 0, INSET + 1, 0)
        captions.setSpacing(SPACING)
        title = Text("앱", size=TITLE, weight="semibold")
        labels = [title] + [Text(t, tone="quiet", size=11, weight="semibold")
                            for t in ("", say("Windows 음량"), "추가 증폭", "상태")]
        labels[-1].setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        for label in labels[:-1]:
            label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        title.setMinimumWidth(0)
        cells(captions, labels)
        head = QWidget()
        head.setFixedHeight(HEADING_HEIGHT)
        head.setLayout(captions)
        column.addWidget(head)
        column.addSpacing(6)
        self.board = board = Group()
        self.list = board.list
        self.empty = Text("소리를 재생한 앱이 여기에 표시됩니다.", tone="quiet")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setMinimumHeight(88)
        self.list.addWidget(self.empty)
        column.addWidget(board)
        column.addSpacing(8)
        column.addWidget(footnote(say(f"Windows가 앱별 음량과 음소거를 기억합니다. {BOOST_RULE}")))

        # 추가 증폭: where the boosted sound ends up, and the spare device it goes through.
        # For a while after it clears the boosts, the same button puts them back (as 모두 중지
        # does with 다시 켜기); it keeps one width so the heading does not shift.
        self.undo = None  # key -> boost percent that 증폭 모두 해제 cleared, for 다시 켜기
        self.undo_timer = QTimer(page)
        self.undo_timer.setSingleShot(True)
        self.undo_timer.setInterval(UNDO_MS)
        self.undo_timer.timeout.connect(self.clear_undo)
        self.reset_button = pill(UNDO_TEXT, self.reset_or_undo)
        self.reset_button.setMinimumWidth(self.reset_button.sizeHint().width())
        self.reset_button.setText(RESET_TEXT)
        self.reset_button.setMinimumWidth(max(self.reset_button.minimumWidth(),
                                              self.reset_button.sizeHint().width()))
        self.reset_button.setToolTip(RESET_TIP)
        section(column, "추가 증폭", self.reset_button)
        self.boost_group = group = Group()
        # 듣는 곳: tinted blue while the boosted sound is heard there, grey while the engine
        # connects or has no output.
        self.route_mark = Glyph("headphones", name="듣는 곳")
        _row, line = group_line(group, self.route_mark)
        line.addWidget(Text("듣는 곳"))
        self.route = Elided(tone="quiet", mode=Qt.TextElideMode.ElideMiddle)
        self.route.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.route.configure(text=WAITING)
        line.addWidget(self.route, 1)
        self.sink_row, line = group_line(group, Glyph("speaker", name="증폭에 쓸 여분 장치"))
        self.sink_rule = group.list.itemAt(group.list.count() - 2).widget()  # the line above it
        line.addWidget(Text("증폭에 쓸 여분 장치"), 1)
        self.sink = Combo()
        self.sink.setAccessibleName("증폭에 쓸 여분 장치")
        self.sink.setToolTip("증폭한 소리는 이 장치를 거쳐 나갑니다. 증폭하는 동안 이 장치는 음소거됩니다.")
        self.sink.setFixedWidth(300)
        self.sink.bind("<<ComboboxSelected>>", self.change_sink)
        line.addWidget(self.sink)
        column.addWidget(group)
        column.addSpacing(8)
        self.note = footnote(tone="amber")
        column.addWidget(self.note)
        column.addSpacing(4)
        column.addWidget(footnote("추가 증폭은 Audio Tower를 닫으면 해제됩니다."))
        column.addStretch(1)

    def _rules(self):
        """The first app row has no separator above it; every later one does. Tab reads the
        page as it is laid out: each app's controls in row order, then 추가 증폭 under them
        (the rows are made after the group below them, so Qt's own order would not)."""
        frames = [self.list.itemAt(i).widget() for i in range(self.list.count())]
        frames = [f for f in frames if f is not None and f.objectName() == "MixRow"]
        for index, frame in enumerate(frames):
            rule = frame.rule
            if rule.isHidden() != (index == 0):
                rule.setVisible(index != 0)
        chain = [w for f in frames for w in f.controls] + [self.reset_button, self.sink]
        for first, second in zip(chain, chain[1:], strict=False):
            QWidget.setTabOrder(first, second)

    def change_sink(self, _):
        idx = self.sink.current()
        if 0 <= idx < len(self.devices):
            self.clear_undo()  # the boosts would come back through another device
            self.controls.configure(self.devices[idx][0])

    def confirm_boost(self):
        """The first boost mutes a whole device: say which, once per device, before it does.
        A boost already running has muted it, so a second app asks nothing."""
        sink = (self.host.state.get("Sink") or {}).get("Name", "")
        if self.host.state.get("Direct"):
            return True  # boosted on the app's own device: nothing is muted
        if self.controls.apps or not sink or sink in self.agreed:
            return True
        sheet = Sheet(self.frame, f"증폭하면 {device_label(sink)} 장치가 음소거됩니다",
                      "증폭한 소리는 이 장치를 거쳐 나갑니다. 증폭하는 동안 이 장치에서는 소리가 나지 않습니다.\n"
                      "증폭은 '증폭 모두 해제'를 누르거나 Audio Tower를 닫으면 해제됩니다.", "warning")
        sheet.add("취소", False)
        sheet.add("음소거하고 증폭", True, primary=True)
        sheet.exec()
        if sheet.answer:
            self.agreed.add(sink)
        return bool(sheet.answer)

    def reset_or_undo(self):
        if self.undo:
            self.restore()
        else:
            self.reset()

    def reset(self):
        was = {key: app["Percent"] for key, app in self.controls.apps.items()}
        self.controls.configure(self.controls.sink, reset=True)
        for row in self.rows.values():
            row["boost"].put(100)
            self._show(row, "boost", 100)
        if was:
            self.offer_undo(was)

    def offer_undo(self, was):
        """For a while after 증폭 모두 해제, the same button turns back on what it cleared."""
        self.undo = was
        self.undo_timer.start()
        self.reset_button.setText(UNDO_TEXT)
        self.reset_button.setToolTip(UNDO_TIP)

    def clear_undo(self):
        self.undo_timer.stop()
        if self.undo is None:
            return
        self.undo = None
        self.reset_button.setText(RESET_TEXT)
        self.reset_button.setToolTip(RESET_TIP)

    def restore(self):
        """다시 켜기: every boost 증폭 모두 해제 cleared, at its level, through the same device
        (the device was agreed to when those boosts began)."""
        was = self.undo
        self.clear_undo()
        for key, percent in (was or {}).items():
            self.controls.boost(key, percent)
            row = self.rows.get(key)
            if row is not None:
                row["boost"].put(percent)
                self._show(row, "boost", percent)

    @staticmethod
    def _show(row, kind, value):
        row[kind + "_text"].configure(text=f"{value}%")
        if kind == "boost":
            row["db"].configure(text=db_text(value))

    def make_row(self, key):
        frame = QWidget()
        frame.setObjectName("MixRow")
        stack = QVBoxLayout(frame)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(0)
        # The separator starts where the name does, as macOS insets it past a row's icon.
        frame.rule = QWidget()
        rule_box = QHBoxLayout(frame.rule)
        rule_box.setContentsMargins(INSET + LEAD + SPACING, 0, 0, 0)
        rule_box.addWidget(separator())
        stack.addWidget(frame.rule)
        body = QWidget()
        body.setFixedHeight(ROW_HEIGHT)
        stack.addWidget(body)
        layout = QHBoxLayout(body)
        layout.setContentsMargins(INSET, 0, INSET, 0)
        layout.setSpacing(SPACING)
        row = {"frame": frame, "dragging": False, "pending": 0, "muted_on": False,
               "playing": False}

        # What the 소리 길 board draws for the app: Chrome's C code, tinted blue (apps) while
        # it plays and is heard; any other app its program's icon (the neutral tile when not
        # known), never a letter. Grey while it waits or is muted.
        row["badge"] = Code("", theme.CHROME, LEAD)
        names = QWidget()
        lines = QVBoxLayout(names)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(1)
        row["name"] = Elided(size=13, weight="semibold")
        row["out"] = Elided(tone="quiet", size=12, mode=Qt.TextElideMode.ElideMiddle)  # a device
        # An error takes the device line's place, in red, at the same height.
        row["error"] = Elided(tone="red", size=12)
        row["error"].hide()
        lines.addStretch(1)
        lines.addWidget(row["name"])
        lines.addWidget(row["out"])
        lines.addWidget(row["error"])
        lines.addStretch(1)

        def mute():
            row["muted_on"] = not row["muted_on"]
            row["pending"] = time.monotonic() + 1.2
            self.controls.session(key, muted=row["muted_on"])
            self._paint(row)

        def slider_cell(kind, low, high, step, role):
            cell = QWidget()
            line = QHBoxLayout(cell)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(8)
            if kind == "volume":
                row["mute"] = MuteButton(mute)
                line.addWidget(row["mute"])
            # Windows remembers an app's volume: a double click takes a change back.
            control = Slider(low, high, step, role, undo=kind == "volume")
            control.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            line.addWidget(control, 1)
            text = Text("", tabular=True, size=13, weight="medium")
            text.setFixedWidth(42)
            text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            line.addWidget(text)
            row[kind], row[kind + "_text"] = control, text
            if kind == "boost":
                row["db"] = Text("", tone="quiet", tabular=True, size=12)
                row["db"].setFixedWidth(54)
                row["db"].setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                line.addWidget(row["db"])
                # An app off the 볼륨 엔진's list has no boost to set: the cell says so in
                # place of a slider that would only look stuck.
                row["unlisted"] = Text(NOT_LISTED_MARK, tone="quiet", tabular=True, size=13,
                                       weight="medium")
                # Under the percent the slider would read (past the dB column).
                row["unlisted"].setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                row["unlisted"].setContentsMargins(0, 0, row["db"].maximumWidth() + line.spacing(), 0)
                row["unlisted"].setToolTip(BOOST_OFF)
                row["unlisted"].setAccessibleName(NOT_LISTED)
                row["unlisted"].setAccessibleDescription(BOOST_OFF)
                row["unlisted"].setSizePolicy(QSizePolicy.Policy.Ignored,
                                              QSizePolicy.Policy.Preferred)
                row["unlisted"].hide()
                line.addWidget(row["unlisted"], 1)

            def apply():
                row["dragging"] = False
                value = control.amount()
                if kind == "boost":
                    self.clear_undo()  # a boost set by hand: 다시 켜기 would undo it
                    if value > 100 and not self.confirm_boost():
                        control.put(100)
                        self._show(row, kind, 100)
                        return
                    self.controls.boost(key, value)
                else:
                    row["pending"] = time.monotonic() + 1.2
                    self.controls.session(key, percent=value)
                self._show(row, kind, value)

            def moved(_value):
                self._show(row, kind, control.amount())
                if not control.isSliderDown():  # keys, clicks on the track
                    apply()

            control.valueChanged.connect(moved)
            control.sliderPressed.connect(lambda: row.update(dragging=True))
            control.sliderReleased.connect(apply)
            return cell

        volume = slider_cell("volume", 0, 100, 1, "chrome")
        boost = slider_cell("boost", 100, 400, 5, "chrome")
        # Whether it plays as 소리 길's 다른 앱 rows say it: the 14 px ring and the words.
        row["status"] = PlayState(STATE_WORDS)
        status = QWidget()
        hold = QHBoxLayout(status)
        hold.setContentsMargins(0, 0, 0, 0)
        hold.addStretch(1)
        hold.addWidget(row["status"], 0, Qt.AlignmentFlag.AlignVCenter)
        cells(layout, [row["badge"], names, volume, boost, status])
        frame.controls = (row["mute"], row["volume"], row["boost"])
        self.list.addWidget(frame)
        return row

    @staticmethod
    def _paint(row):
        muted = row["muted_on"]
        # Muted, the speaker is crossed out and names its action; the row goes quiet (the
        # code grey, the name quiet, the volume's fill grey) but keeps its level. Red is for
        # errors, recording and clipping, not a mute the owner chose.
        row["mute"].show_muted(muted, row["name"].full())
        row["badge"].paint(row["playing"] and not muted)
        if (row["volume"].property("muted") == "true") != muted:
            polish(row["volume"], muted=muted)
        want = "quiet" if muted else ""
        if (row["name"].property("tone") or "") != want:
            polish(row["name"], tone=want)

    @staticmethod
    def _status(row, text, playing, tone="", error=""):
        if error:
            text, tone = "오류", "error"
        row["status"].show_state(text, playing and not error, tone)
        row["error"].configure(text=error)
        if row["error"].isHidden() != (not error):
            row["error"].setVisible(bool(error))
            row["out"].setVisible(not error)

    def update(self):
        state = self.host.state
        sink, output = state.get("Sink"), state.get("Output")
        error = state.get("Error")
        if output:
            label, raw = output_label(output["Name"])
            self.route.configure(text=label, tip=raw, tone="")
        else:
            self.route.configure(text="증폭 연결 안 됨" if error else WAITING, tip="",
                                 tone="red" if error else "quiet")
        self.route_mark.paint(bool(output))
        self.route_mark.setAccessibleDescription("켜짐" if output else "꺼짐")
        devices = [(None, "자동 (디지털 출력만)")] + [
            (d["Id"], d["Name"]) for d in state.get("SinkCandidates") or []]
        if devices != self.devices:
            self.devices = devices
            self.sink.configure(values=[device_label(name) if key else name for key, name in devices])
            for index, (key, name) in enumerate(devices):  # Windows' own name on hover
                self.sink.setItemData(index, name if key else "", Qt.ItemDataRole.ToolTipRole)
            self.sink.current(next((i for i, d in enumerate(devices)
                                    if d[0] == self.controls.sink), 0))
        if self.undo and (error or not sink):
            self.clear_undo()  # nothing to boost through any more
        # A platform that boosts an app where it already plays (state "Direct") has no spare
        # device to choose, and mutes none.
        direct = bool(state.get("Direct"))
        if self.sink_row.isHidden() != direct:
            self.sink_row.setVisible(not direct)
            self.sink_rule.setVisible(not direct)
        self.note.configure(text=error or "" if direct else error or (
            f"증폭하는 동안 {device_label(sink['Name'])} 장치는 음소거됩니다. 지금 듣지 않는 장치인지 확인하세요."
            if sink else NO_SINK), tone="red" if error else "amber")
        apps = {a["Key"]: a for a in state.get("Apps") or []}
        sessions = {a["Key"]: a for a in state.get("Sessions") or []}
        if self.names is not None:
            self.names.want([key for key in sessions if not is_chrome(key)])
        changed = False
        for key in self.rows.keys() - sessions.keys() - self.controls.apps.keys():
            frame = self.rows.pop(key)["frame"]
            self.list.removeWidget(frame)
            frame.setParent(None)
            frame.deleteLater()
            changed = True
        self.empty.setVisible(not sessions and not self.rows)
        for key, session in sessions.items():
            if key not in self.rows:
                self.rows[key] = self.make_row(key)
                changed = True
            row = self.rows[key]
            app = apps.get(key, {})
            row["name"].configure(text=session["Name"])
            if row["badge"].accessibleName() != session["Name"]:
                # The code, both sliders and the mute button say which app they belong to.
                name = session["Name"]
                row["badge"].setAccessibleName(name)
                row["volume"].setAccessibleName(f"{name} 음량")
                row["boost"].setAccessibleName(f"{name} 증폭")
            if is_chrome(key):
                row["badge"].show_letter("C")
            else:
                icon = self.names.icon(key) if self.names is not None else None
                row["badge"].show_icon(icon if icon is not None else tile())
            boosting = app.get("IsBoosting")
            label, raw = output_label(output["Name"] if boosting and output else session["Output"])
            row["out"].configure(text=label, tip=raw)
            if not row["dragging"] and time.monotonic() >= row["pending"]:
                row["muted_on"] = bool(session["Muted"])
                for kind, value in (("volume", session["Percent"]),
                                    ("boost", self.controls.apps.get(key, {}).get("Percent", 100))):
                    row[kind].put(value)
                    self._show(row, kind, value)
            row["playing"] = bool(session["Playing"])
            self._paint(row)
            usable = bool(sink and key in apps and not error)
            if row["boost"].isEnabled() != usable:
                row["boost"].setEnabled(usable)
            # Off, the readout dims with its slider, and the slider says why.
            row["boost_text"].configure(tone="" if usable else "faint")
            row["db"].configure(tone="quiet" if usable else "faint")
            set_why(row["boost"], "" if usable else error or (BOOST_OFF if sink else NO_SINK))
            # Off the list (the device ready, the engine fine): the words take the slider's
            # place. No spare device or a failed engine keeps the slider, off; the note
            # under 추가 증폭 says why for every row.
            unlisted = bool(sink and not error and not usable)
            if row["unlisted"].isHidden() == unlisted:
                for part in (row["boost"], row["boost_text"], row["db"]):
                    part.setVisible(not unlisted)
                row["unlisted"].setVisible(unlisted)
            # As 소리 길 says it: a muted app is not heard, so it reads 음소거 with a grey dot;
            # 증폭 중 is yellow (the device it goes through is muted), its ring still blue
            # while it plays.
            heard = bool(session["Playing"]) and not session["Muted"]
            status = ("증폭 중" if boosting else "음소거" if session["Muted"]
                      else "재생 중" if session["Playing"] else "대기")
            self._status(row, status, heard, "check" if boosting else "", app.get("Error", ""))
        for key in self.rows.keys() - sessions.keys():
            row = self.rows[key]
            row["playing"] = False
            self._paint(row)
            self._status(row, "앱 종료됨", False)
        if changed:
            self._rules()
