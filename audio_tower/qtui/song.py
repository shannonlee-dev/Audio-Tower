"""녹음실: the record ring at the centre, what it needs at the left, the takes at the right.

The controller is shared with the console and predates Qt, so this view keeps the attribute
names and Tk-style calls it always exposed (``view.timer.set``, ``button.cget("state")``,
``box.configure(state=...)``). Controls it leaves out are None.

Layout, left to right, in the Mac world (theme.py):

    입력과 출력  [마이크 ▾]              ( record ring )          테이크          폴더
                 [출력 ▾]                 ( -18 dB )           12월 18일
                 보낼 곳 [내 출력][가상][두 곳]  ● 클릭해서 녹음      01  21:04  00:42  재생 🗑
                 듣기 음량 ─────o──      ┌ 음정 ───────────┐
    튠           튠 없이 부르기 (원음) (o)│ the sung note    │
                 [스냅][자연][에코][그립] │ semitone tracks  │
                 [글라이드][무대][플로우] │                  │
                 믹스, 비트 키, 키 밖 음  └──────────────────┘    재생 음량 ──o──

The record control is kit.Ring at its 220 px size, on the dB scale every ring reads: ready,
a paper ring that shows the voice's level while it is heard; recording, red, sweeping full
round as the take starts; grey when it cannot record (the caption under it says why). The ring
eases to each new value, unless the system asks for no animation. Its centre reads what the
fill is: ready, the voice's level in dB (준비 while nothing is heard); recording, the clock.
"""

from __future__ import annotations

from ..words import say
import collections
import math

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QFontMetricsF, QIcon, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from ..config import APP_NAME, Mode
from ..core.meter_text import db_label
from ..tune import NOTE_NAMES, SOLFEGE, describe_pitch, note_label, scale_notes
from ..tune.presets import (
    CHROMATIC,
    CHROMATIC_HINT,
    CHROMATIC_RULE,
    DRY,
    PRESETS,
    TUNES,
    version_code,
    version_label,
)
from ..ui.routing import (
    CAUSE,
    ENGINE_DETAIL,
    NO_CABLE,
    NO_CABLE_INPUT,
    NO_EARPHONES,
    NO_ENGINE,
    NO_TUNE_OUTPUT,
    cause_tone,
)
from . import theme
from .app_mixer import Elided
from .kit import (
    DISABLED_TRACK,
    RING_STROKES,
    VOICE_TRACK,
    VOICE_TRACK_HOVER,
    Action,
    Card,
    Combo,
    Group,
    MarkRow,
    Marks,
    Ring,
    Segmented,
    Switch,
    Var,
    focus_ring,
    key_focus,
    key_text,
    peak_fraction,
    pill,
    separator,
    set_on,
    set_why,
)
from .shell import _glyph_path
from .song_takes import IconButton, SongTakes
from .theme import (
    CARD,
    FAINT,
    HOVER,
    QUIET,
    RAISED,
    RED,
    TEXT,
    VOICE,
    WHITE,
    polish,
)

FRAME_MS = 30
PITCH_POINTS = 80  # 4 s of history at the controller's 50 ms poll
ROW_MIN = 20       # px per semitone row (before DPI scale); sets how many rows fit
# Semitones shown each way of the sung note: four at the least, one octave at the most.
# Past an octave a taller card draws the rows taller, so the trace grows, not the range.
SPAN = (4, 6)
LISTEN_OFF = "출력 꺼짐, 튠 버튼을 눌러 시작하세요"
# Without ta_tune.dll every tune preset falls back to 원음 and nothing analyses the pitch;
# the studio says so in red, in the same words as the map's warning line.
ENGINE_OFF = "튠 엔진을 불러오지 못해 튠 없이 내 목소리만 들을 수 있습니다"
ENGINE_PITCH = "튠 엔진을 불러오지 못해\n음정을 표시할 수 없습니다.\n앱을 다시 설치하세요."
# What the board draws, said once, in the same words whatever keeps it empty.
PITCH_SHOWS = "부르는 음과 튠이 맞추는 음이 그려집니다."
PITCH_IDLE = "튠을 켜면\n" + PITCH_SHOWS

# The pitch board while the presets are off for want of an output. The cause and the way out
# (connect, then F5 or 새로고침) are the route note's, said once; the board says only what it
# will draw once tune can run.
PITCH_NO_OUTPUT = "장치를 연결해 튠을 켜면\n" + PITCH_SHOWS
# The route note while no output is listed: the cause is the popup's, the way out is the
# 새로고침 over the group (the studio's only one) or F5.
SPEAKER_FEEDBACK = "스피커로 들으면 마이크가 그 소리를 다시 받아 울립니다. 이어폰을 연결하세요."
NO_OUTPUT_HINT = "장치를 연결한 뒤 F5 또는 위 새로고침을 누르세요."
# Under the presets while the note above names the missing output: what it means for tune.
TUNE_NEEDS_OUTPUT = "출력 장치를 연결하면 튠을 켤 수 있습니다."


def korean_keys(text: str) -> str:
    """The tuner's key names in the words the 비트 키 popups use: C Major -> C장조, A Minor ->
    A단조 (tune names keys in English for its presets)."""
    return text.replace(" Major", "장조").replace(" Minor", "단조")


# Alt+1 to Alt+7 switch the tune presets on or off in the 튠 grid's reading order (4 + 3, left
# to right, top row first), so a button's place is its key; the presets' tooltips show it, the
# F1 sheet lists it, and the controller binds it (kit.Root reads the digit row through Alt).
PRESET_KEYS = {f"Alt+{number}": version for number, version in enumerate(TUNES, 1)}
# Ctrl+<key>: 원음 (Ctrl+I), and the presets' first keys (스냅 Ctrl+T to 플로우 Ctrl+9, in the
# same order), kept working beside Alt+digit.
VERSION_SHORTCUTS = {"t": 1, "n": 2, "u": 3, "k": 5, "j": 7, "8": 8, "9": 9, "i": DRY}


def preset_key(version) -> str:
    """A preset's own key (Alt+1 for 스냅), "" for none."""
    return next((key for key, v in PRESET_KEYS.items() if v == version), "")
DRY_TITLE = "튠 없이 부르기 (원음)"  # the 원음 switch's row over the presets
CLIPPING = "입력이 너무 큽니다"  # the controller's clipping warning starts with this
IDLE = "대기"  # the controller's status with nothing to report

# What a click on the ring does; a desktop app is clicked, not tapped.
RECORD_WORDS, STOP_WORDS = "클릭해서 녹음", "클릭해서 멈추기"
# The scale and 키 밖 음 허용 wait for a beat key.
KEY_FIRST = "비트 키를 고르면 바꿀 수 있습니다"
# Under the 비트 키 popups, at the right, while the key there is one 키 찾기 put in: where it
# came from, 애매함 in yellow when the answer was not sure, and 키 찾기's own glyph, which opens
# that answer (or the page, once 키 찾기 has started over).
KEY_FROM, KEY_DOUBT = "키 찾기 결과", "애매함"
KEY_ANSWER, KEY_PAGE = "키 찾기 결과 보기", "키 찾기 열기"
RECORD_TIP, STOP_TIP = key_text("녹음 시작 (Ctrl+R)"), key_text("녹음 종료 및 저장 (Ctrl+S)")
READY_WORD = "준비"  # the record ring's centre while ready and nothing is heard

RING = 220           # the record control: kit.Ring at its largest size
# The settings column (unscaled), narrowest and widest: it grows with the page, to the width
# at which the route note's longest line (출력 장치를 찾지 못했습니다. …) still sits on one line.
SETTINGS_WIDTH = (372, 460)
# The three columns together, widest (unscaled, without the page's margins): past it the
# page centres them, so a wide window does not spread the pitch and takes cards into empty
# space. The settings column grows in step with the columns and is at its widest from
# SETTINGS_ROOM on (a 1600 px window, sidebar open).
CONTENT_WIDTH, SETTINGS_ROOM = 1400, 1300
TAKES_WIDTH = (320, 440)  # the takes card, narrowest and widest
STAGE_HEIGHT = 292    # the ring, its caption and the status line under it
ROW_HEIGHT = 40       # one row of a grouped list
TOP_LINE = 20         # the page's top to the line the three columns start on
RING_ROOM = 8         # over the record ring: its focus ring's room (drawn 7 px outside it)
# Inside the record ring, from its centre: the Ring Figure (the level or the clock), the small
# "dB" under a level, the preset tuning the voice. Fixed slots, so no state moves another.
FIGURE_Y, UNIT_Y, PRESET_Y = -14, 20, 46
# The Ring Figure is 44 (the clock counts minutes on past an hour, 65:32, as a take's length
# reads in the list; three-digit minutes still clear the ring). Only a figure whose ink would
# come within FIGURE_CLEAR of the ring's inner edge drops, once, to 22 (the ramp's step).
FIGURE, FIGURE_SMALL, FIGURE_CLEAR = 44, 22, 6
NOTE_GAP, NOTE_H = 6, 34  # a note under a group: the gap over it and its fixed height
FOOT_PAD = 12  # under the note at the 튠 group's foot, over the group's edge
INSET = 14            # a grouped list's inset, its notes' too


def _pen(color, width: float, cap=Qt.PenCapStyle.RoundCap, style=Qt.PenStyle.SolidLine) -> QPen:
    return QPen(QColor(color), width, style, cap, Qt.PenJoinStyle.RoundJoin)


def _alpha(color: str, alpha: float) -> QColor:
    value = QColor(color)
    value.setAlphaF(alpha)
    return value


def _text(p: QPainter, x: float, y: float, text: str, align=Qt.AlignmentFlag.AlignLeft,
          width: float = 0.0) -> None:
    """Draw one line of text vertically centred on y; align left at x, or centred on x."""
    metrics = QFontMetricsF(p.font())
    h = metrics.height()
    if align == Qt.AlignmentFlag.AlignHCenter:
        w = width or metrics.horizontalAdvance(text) + 4
        rect = QRectF(x - w / 2, y - h / 2, w, h)
    else:
        rect = QRectF(x, y - h / 2, width or metrics.horizontalAdvance(text) + 4, h)
    p.drawText(rect, int(align | Qt.AlignmentFlag.AlignVCenter), text)


def _figure_fits(font, figure: str, y: float, inner: float) -> bool:
    """Whether figure, centred on y (from the ring's centre) as _text sets it, keeps its ink
    FIGURE_CLEAR inside a ring of inner radius inner along the ink's top edge, where the
    circle is narrowest."""
    metrics = QFontMetricsF(font)
    ink = metrics.tightBoundingRect(figure)
    top = y + (metrics.ascent() - metrics.descent()) / 2 + ink.top()  # baseline + ink top
    room = math.sqrt(max(0.0, inner * inner - top * top)) - FIGURE_CLEAR
    left = metrics.horizontalAdvance(figure) / 2
    return max(left - ink.left(), ink.right() - left) <= room


# ---- Tk-vocabulary widgets the controller configures ---------------------------------------
class Button(QPushButton):
    """A Mac push button with Tk's button calls: configure(state=, text=), cget, ["state"],
    invoke(). role: the colour it is tinted with when on (set_on)."""

    def __init__(self, text, command=None, role=None, parent=None, **props):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._state = "normal"
        if command is not None:
            self.clicked.connect(lambda: command())
        polish(self, on=False, **({"role": role} if role else {}), **props)

    def configure(self, state=None, text=None, **_options):
        if state is not None:
            self._state = state
            self.setEnabled(state != "disabled")
        if text is not None:
            self.setText(text)

    config = configure

    def cget(self, option):
        if option == "state":
            return self._state
        if option == "text":
            return self.text()
        raise KeyError(option)

    __getitem__ = cget

    def invoke(self):
        if self._state != "disabled":
            self.click()


class Label(QLabel):
    """A label the controller sets with configure(text=...); optionally showing a Var."""

    def __init__(self, text="", var=None, parent=None, **props):
        super().__init__(str(var.get()) if var is not None else text, parent)
        if var is not None:
            var.changed.connect(lambda value: self.setText(str(value)))
        if props:
            polish(self, **props)

    def configure(self, text=None, **_options):
        if text is not None:
            self.setText(text)

    config = configure

    def cget(self, option):
        if option == "text":
            return self.text()
        raise KeyError(option)


class Check(Switch):
    """Tk's Checkbutton over a Var, drawn as a Mac switch: it follows the Var; a click sets
    the Var and runs command. The words are the row's title; text is its accessible name."""

    def __init__(self, text, var: Var, command, parent=None):
        super().__init__("", None, label_left=False, parent=parent)
        self.var, self.command = var, command
        self._state = "normal"
        self.setAccessibleName(text)
        self.setChecked(bool(var.get()))
        var.changed.connect(self._follow)
        self.clicked.connect(self._clicked)

    def _follow(self, value):
        self.blockSignals(True)
        self.setChecked(bool(value))
        self.blockSignals(False)

    def _clicked(self, checked):
        self.var.set(bool(checked))
        self.command()

    def configure(self, state=None, **_options):
        if state is not None:
            self._state = state
            self.setEnabled(state != "disabled")

    config = configure

    def cget(self, option):
        if option == "state":
            return self._state
        if option == "text":
            return self.accessibleName()
        raise KeyError(option)

    def invoke(self):
        if self._state != "disabled":
            self.click()


class Scale(QSlider):
    """Tk's Scale: get/set, cget("to"), and command(value as text) on every change."""

    def __init__(self, low, high, value, command, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(low, high)
        self.setValue(value)  # before the command is connected: no call during construction
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setPageStep(10)
        self.valueChanged.connect(lambda v: command(str(v)))

    def get(self):
        return self.value()

    def set(self, value):
        self.setValue(round(float(value)))

    def cget(self, option):
        return {"to": self.maximum(), "from": self.minimum()}[option]

    def configure(self, state=None, **_options):
        if state is not None:
            self.setEnabled(state != "disabled")


class TuneButton(QAbstractButton):
    """One fixed preset: a tinted Mac button, voice green while it runs. The name leads; under
    it, quietly, what it sounds like in two or so plain words (빠르게 딱), the same on every
    button at every width. The VER code (for finding a sound again), the whole description and
    the shortcut are its tooltip. It is checkable for a screen reader, but a click only asks
    the controller (show_state says what really happened)."""

    def __init__(self, version, label, command, scale, parent=None):
        super().__init__(parent)
        self.version = version
        preset = PRESETS[version]
        self.sound = preset.sound
        self.state_text, self.tone, self._state, self.why = "OFF", None, "normal", ""
        self.s = scale
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(round(42 * scale))
        self.setMinimumWidth(round(72 * scale))  # four to a row in the 튠 group
        # The face's words first (스냅, 빠르게 딱), then the code it is found again by.
        code = version_code(version)
        self.setAccessibleName(", ".join(part for part in (preset.name, self.sound, code) if part))
        # Its key is its place in the grid (Alt+1 for the first); a screen reader hears it
        # after the state.
        self.key_text = key_text(preset_key(version))
        self.setAccessibleDescription(self._described("꺼짐"))
        self.setToolTip(f"{label}\n{preset.description}\n{CHROMATIC_RULE}"
                        + (f"\n켜고 끄기: {self.key_text}" if self.key_text else ""))
        self.setText(label)
        self.clicked.connect(lambda: command(version))

    def nextCheckState(self):
        pass  # the controller decides; show_state checks it

    def sizeHint(self):
        return QSize(round(110 * self.s), round(42 * self.s))

    def show_state(self, text, tone, enabled, why=""):
        """why: what keeps the preset off. Off, it is the tooltip in place of the preset's own
        (set_why) and follows the state in the accessible description."""
        why = "" if enabled else why
        if (text, tone, enabled, why) != (self.state_text, self.tone,
                                          self._state != "disabled", self.why):
            self.state_text, self.tone, self.why = text, tone, why
            self._state = "normal" if enabled else "disabled"
            self.setChecked(tone is not None)
            self.setEnabled(enabled)
            set_why(self, why)
            state = "켜짐" if tone is not None else "꺼짐"
            self.setAccessibleDescription(self._described(f"{state}. {why}" if why else state))
            self.update()

    def _described(self, state: str) -> str:
        if not self.key_text:
            return state
        return f"{state}{'' if state.endswith('.') else '.'} 단축키 {self.key_text}"

    def configure(self, state=None, text=None, **_options):
        if state is not None:
            self._state = state
            self.setEnabled(state != "disabled")
        if text is not None:
            self.state_text = text
        self.update()

    def cget(self, option):
        if option == "state":
            return self._state
        if option == "text":
            return self.state_text
        raise KeyError(option)

    __getitem__ = cget

    def invoke(self):
        if self._state != "disabled":
            self.click()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event):
        s = self.s
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = theme.CONTROL_RADIUS * s + 2
        enabled = self.isEnabled()
        hot = enabled and self.underMouse()
        if self.tone is not None:
            fill = _alpha(VOICE, (.3 if hot else .22) if enabled else .1)
            edge = _alpha(VOICE, .6 if enabled else .28)
            ink = QColor(VOICE if enabled else theme.mix(VOICE, CARD, .5))
            quiet = QColor(theme.mix(VOICE, CARD, .22 if enabled else .55))
        elif enabled:
            fill, edge = QColor(HOVER if hot else RAISED), QColor(HOVER)
            ink, quiet = QColor(TEXT), QColor(QUIET)
        else:
            # theme's one disabled recipe, as push and popup buttons draw it.
            fill, edge = _alpha(theme.WHITE, theme.DISABLED_FILL), _alpha(theme.WHITE, theme.DISABLED_EDGE)
            ink = quiet = QColor(FAINT)
        p.setPen(QPen(edge, 1))
        p.setBrush(fill)
        p.drawRoundedRect(rect, radius, radius)
        if key_focus(self):
            focus_ring(p, QRectF(self.rect()), radius)
        name = PRESETS[self.version].name
        p.setPen(ink)
        p.setFont(theme.font(13 * s, "semibold"))
        p.drawText(QRectF(0, 5 * s, self.width(), 18 * s), int(Qt.AlignmentFlag.AlignCenter), name)
        small = theme.font(11 * s, "medium")
        p.setFont(small)
        p.setPen(quiet)
        p.drawText(QRectF(0, 22 * s, self.width(), 15 * s), int(Qt.AlignmentFlag.AlignCenter),
                   self.sound)
        p.end()



class DrySwitch(Switch):
    """원음 (VER4) as a switch over the tune presets, on the 튠 header's line: no tune, the dry
    voice (with 믹스 when it is on). It answers the controller like a TuneButton (show_state,
    cget, invoke); a click asks the controller, and the knob follows what really happened."""

    def __init__(self, command, parent=None):
        super().__init__(DRY_TITLE, lambda: command(DRY), parent=parent)  # its words at its left
        self.version = DRY
        self.state_text, self._state, self.why = "OFF", "normal", ""
        key = next(k for k, v in VERSION_SHORTCUTS.items() if v == DRY)
        self.setAccessibleName(DRY_TITLE)
        self.setToolTip(f"{PRESETS[DRY].description}\n켜고 끄기: {key_text('Ctrl+' + key.upper())}")

    def show_state(self, text, tone, enabled, why=""):
        why = "" if enabled else why
        if (text, enabled, why) != (self.state_text, self._state != "disabled", self.why):
            self.state_text, self.why = text, why
            self._state = "normal" if enabled else "disabled"
            self.setChecked(tone is not None)
            self.setEnabled(enabled)
            set_why(self, why)

    def configure(self, state=None, text=None, **_options):
        if state is not None:
            self._state = state
            self.setEnabled(state != "disabled")
        if text is not None:
            self.state_text = text

    def cget(self, option):
        if option == "state":
            return self._state
        if option == "text":
            return self.state_text
        raise KeyError(option)

    __getitem__ = cget

    def invoke(self):
        if self._state != "disabled":
            self.click()

class _Canvas(QWidget):
    """A painted area of the view; labels() reports the text it draws at its current size."""

    def __init__(self, paint, parent=None):
        super().__init__(parent)
        self._paint = paint
        self.texts: list[str] = []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.texts = []
        self._paint(p, self)
        p.end()

    def text(self, p, x, y, text, align=Qt.AlignmentFlag.AlignLeft, width=0.0):
        self.texts.append(text)
        _text(p, x, y, text, align, width)

    def labels(self) -> list[str]:
        """The text drawn now (renders offscreen, so it works while hidden too)."""
        if self.width() < 2 or self.height() < 2:
            return []
        image = QImage(self.width(), self.height(), QImage.Format.Format_ARGB32_Premultiplied)
        p = QPainter(image)
        self.texts = []
        self._paint(p, self)
        p.end()
        return list(self.texts)


class _Station(_Canvas):
    """The stage: the record ring (a kit.Ring child, centred) and what the canvas draws in and
    under it. The ring lets the mouse through, so the stage is the button: click, or Tab to it
    and press Space."""

    def __init__(self, view, parent=None):
        super().__init__(view._draw, parent)
        self.view = view
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("녹음")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(round(STAGE_HEIGHT * view.scale))
        self.ring = Ring(RING, TEXT, parent=self)
        self.ring.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.ring.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cx, cy, _ = self.view._geometry()
        self.ring.move(round(cx - RING / 2), round(cy - RING / 2))

    def mouseMoveEvent(self, event):
        self.view._hover(event.position().x(), event.position().y())

    def leaveEvent(self, event):
        self.view._set_hover(False)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.view._click(event.position().x(), event.position().y())

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            cx, cy, _ = self.view._geometry()
            self.view._click(cx, cy)
            event.accept()
            return
        super().keyPressEvent(event)


class _Follow(QObject):
    """Calls back when a widget moves or resizes: a line one column keeps to another's."""

    def __init__(self, widget, callback):
        super().__init__(widget)
        self.callback = callback
        widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize):
            self.callback()
        return False


class _Visibility(QObject):
    """Runs the frame timer only while the studio page is on screen."""

    def __init__(self, view):
        super().__init__(view.body)
        self.view = view

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Show:
            self.view._resume()
        elif event.type() == QEvent.Type.Hide:
            self.view._pause()
        return False


_Row = MarkRow  # a grouped list's row that kit.Marks tints


class KeyAnswerButton(IconButton):
    """키 찾기's own glyph, the sidebar's, as a borderless icon button under the 비트 키 popups:
    back to the answer the key came from. As tall as the line it sits on."""

    W, H = 22, 20

    def __init__(self, scale, command, parent=None):
        super().__init__(scale, KEY_ANSWER, KEY_ANSWER, parent)
        self.setFixedSize(round(self.W * scale), round(self.H * scale))
        self.clicked.connect(lambda: command())

    def sizeHint(self):
        return QSize(round(self.W * self.s), round(self.H * self.s))

    def glyph(self, p, c, s):
        p.save()
        p.translate(c.x() - 8 * s, c.y() - 8 * s)
        p.scale(s, s)
        _glyph_path(p, "keyfind", p.pen().color())
        p.restore()


def _note(var=None, tone="quiet", scale=1.0) -> Label:
    """A grouped list's footnote: 12 px, inset like the rows. Its holder gives it a fixed
    height, so a note that comes and goes never moves what is under it."""
    note = Label(var=var, tone=tone, kind="small")
    note.setWordWrap(True)
    note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    note.setContentsMargins(round(INSET * scale), 0, round(INSET * scale), 0)
    return note


class SongView:
    def __init__(self, root, folder, mode: Mode, actions):
        if QApplication.instance() is None:
            raise RuntimeError("SongView needs a running QApplication")
        self.root = root
        root.title(f"{APP_NAME} – {mode.label}")
        icon = theme.asset("audio-tower.ico")
        if icon.exists():
            root.setWindowIcon(QIcon(str(icon)))
        screen = QApplication.primaryScreen()
        self.scale = s = max(1.0, screen.logicalDotsPerInch() / 96) if screen else 1.0
        px = lambda n: round(n * s)  # noqa: E731

        # State the shared controller writes; the stage and the columns show it.
        self.timer = Var("00:00")
        self.status = Var(IDLE)
        self.rec_text = Var("")
        self.format_text = Var("")
        self.file_text = Var("")
        self.path_text = Var(str(folder))
        self.route_status = Var("")
        self.route_hint = Var("")
        self.key_hint = Var("")
        self.monitor_status = Var(LISTEN_OFF)
        self.engine_ready = True  # ta_tune.dll loaded; the controller says otherwise
        self.tune_why = ""  # what keeps the presets off, said under them
        self.route_why = ""  # what keeps the route buttons off, said under them
        self.mix = Var(True)  # 믹스: optional mixing and reverb after every preset but 에코
        self.out_of_key = Var(False)  # with a key: a held note outside it stays
        self.play_button = None
        self.folder_button = None
        self.local_index = self.cable_index = None
        self.autotune_version = 1
        self.autotune_on = False
        self.manual_key = None
        # The key 키 찾기 put in 비트 키 (set_key_source), while the popups still show it.
        self.key_source = None
        self.key_unsure = False
        self.key_mark = False  # mark the 비트 키 row once, when the studio is next shown
        self.open_key_answer = None

        self.body = body = QWidget()
        body.setObjectName("Page")
        page = QVBoxLayout(body)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        # The three columns start on one line (TOP_LINE under the page's top) and end on one,
        # the page's bottom margin: the settings read top down, their last group (튠) running
        # down to it with its note at its foot; the 음정 and 테이크 cards, what is watched
        # while singing, take the page's height, so a taller window gives the pitch tracks and
        # the takes list the room, not the page's foot.
        # The top margin leaves the record ring's focus ring room over the start line, so the
        # side columns step down to it.
        settings = QWidget()
        row = QWidget()
        row.setMaximumWidth(px(CONTENT_WIDTH + 2 * 24))
        centred = QHBoxLayout()
        centred.setContentsMargins(0, 0, 0, 0)
        centred.setSpacing(0)
        centred.addStretch(0)  # these two share only what the capped row leaves
        centred.addWidget(row, 1)
        centred.addStretch(0)
        page.addLayout(centred, 1)
        columns = QHBoxLayout(row)
        columns.setContentsMargins(px(24), px(TOP_LINE - RING_ROOM), px(24), px(24))
        columns.setSpacing(px(20))

        # ---- settings: input and output, then tune ---------------------------------------
        settings.setObjectName("StudioSettings")
        column = QVBoxLayout(settings)
        column.setContentsMargins(0, px(RING_ROOM), 0, 0)
        column.setSpacing(0)

        refresh = pill("새로고침")
        refresh.setToolTip("마이크와 출력 장치를 다시 찾습니다 (F5)")
        self.refresh_button = Action(actions["refresh_devices"], "새로고침")
        self.refresh_button.attach(refresh)
        self.route_head = self._header("입력과 출력", refresh)
        column.addWidget(self.route_head)

        route = Group()
        self.mic = Combo()
        self.mic.set_empty("마이크 없음")
        self.mic.setAccessibleName("마이크")
        self._add(route, self._row("마이크", self.mic))
        self.monitor_output = Combo()
        self.monitor_output.set_empty("출력 장치 없음")
        self.monitor_output.setAccessibleName("출력")
        self.monitor_output.bind("<<ComboboxSelected>>",
                                 lambda event: actions["monitor_output_changed"]())
        self._add(route, self._row("출력", self.monitor_output))

        # 보낼 곳: where the voice goes, one segmented control (the chosen segment raised in
        # grey), and what it is doing there now at the right of the row's title.
        self.local_button = Button("듣는 장치", lambda: self._switch_output(False))
        self.cable_button = Button("가상 마이크", lambda: self._switch_output(True))
        # Both routes at once; its tooltip says where the voice goes (set before set_on
        # keeps it as the button's own tip).
        self.both_button = Button("두 곳 모두", actions["both_outputs"])
        self.both_button.setToolTip("내 목소리를 듣는 장치와 가상 마이크에 함께 보냅니다")
        self.route_label = Label(var=self.route_status)
        self.route_label.setFont(theme.font(13 * s, "semibold"))
        send = QWidget()
        lines = QVBoxLayout(send)
        lines.setContentsMargins(px(INSET), px(9), px(INSET), px(11))
        lines.setSpacing(px(8))
        top = QHBoxLayout()
        top.addWidget(QLabel("보낼 곳"))
        top.addStretch(1)
        top.addWidget(self.route_label)
        lines.addLayout(top)
        self.routes = Segmented()
        self.routes.setAccessibleName("보낼 곳")
        for button in (self.local_button, self.cable_button, self.both_button):
            self.routes.add(button)
        lines.addWidget(self.routes)
        self.single_output = actions["platform"].console is None
        self.feedback_risk = actions["platform"].devices.feedback_risk
        if self.single_output:
            self.both_button.hide()
        self._add(route, send)

        # The voice's gain follows the active output, so it sits with the outputs.
        self.volume_label = Label("듣기 음량")
        self.voice_db = Label("목소리 꺼짐", tone="quiet", kind="small")
        self.voice_db.setFont(theme.font(12 * s, "regular", tabular=True))
        self.voice_db.setFixedWidth(self.voice_db.fontMetrics().horizontalAdvance("목소리 -99.9 dBFS") + px(6))
        self.voice_db.setToolTip("보정과 음량 적용 후 목소리만 측정합니다 (최근 3초 RMS, 반주 제외).")
        self.monitor_volume = Scale(0, 200, 100, actions["monitor_volume"])
        self.monitor_volume.setAccessibleName("목소리 음량")
        polish(self.monitor_volume, role="voice")
        self.monitor_volume_text = Label("100%")
        self.monitor_volume_text.setFont(theme.font(13 * s, "medium", tabular=True))
        self.monitor_volume_text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.monitor_volume_text.setFixedWidth(px(44))
        volume = self._row(self.volume_label, self.monitor_volume, self.monitor_volume_text,
                           detail=self.voice_db)
        self._add(route, volume)
        column.addWidget(route)
        column.addSpacing(px(NOTE_GAP))
        # What the route needs or does, under the group: amber for a device to connect.
        self.route_hint_label = hint = _note(self.route_hint, scale=s)
        hint.setFixedHeight(px(NOTE_H))
        column.addWidget(hint)
        # The tune group follows input and output at the column's section interval; the room
        # left goes into the tune group, not between the groups.
        column.addSpacing(px(28))

        # 원음 is no tune: its own switch over the presets, at the right of the 튠 header (as
        # 새로고침 sits on 입력과 출력's). On, the voice is heard as sung (with 믹스 when that is
        # on) and no preset is on; a preset turns it off, and it turns a preset off (the
        # controller keeps one version at a time).
        self.dry_switch = DrySwitch(actions["toggle_listen"])
        self.listen_buttons = {DRY: self.dry_switch}
        self.tune_head = self._header("튠", self.dry_switch)
        column.addWidget(self.tune_head)
        tune = Group()
        presets = QWidget()
        grid = QGridLayout(presets)
        grid.setContentsMargins(px(10), px(10), px(10), px(10))
        grid.setHorizontalSpacing(px(8))
        grid.setVerticalSpacing(px(8))
        # Seven presets as 4 + 3 on one fixed column grid: no preset sits alone in a row, and
        # every button keeps the same width whatever row it is in.
        per_row = 4
        self.preset_buttons = {}
        for index, version in enumerate(TUNES):
            button = TuneButton(version, version_label(version), actions["toggle_listen"], s)
            grid.addWidget(button, index // per_row, index % per_row)
            self.preset_buttons[version] = button
        self.listen_buttons.update(self.preset_buttons)
        for col in range(per_row):
            grid.setColumnStretch(col, 1)
        self.listen_row = presets
        self._add(tune, presets)
        # 믹스 adds VER3's chain without its tuner (compression, EQ, reverb; no delay since
        # DLL v20; 무대 gets its long room) after every preset but 에코, whose own chain is
        # the mix: there it is off and says why (mix_state).
        mix_words = "튠 뒤에 컴프, EQ, 리버브"
        self.mix_box = Check(f"믹스: {mix_words}", self.mix,
                             lambda: actions["mix_changed"](self.mix.get()))
        self._add(tune, self._row("믹스", self.mix_box, detail=mix_words, wide=False))
        # Beat key for the tuner: 크로매틱 (all 12 notes, every preset snapping at once), or
        # the key and scale of the beat; the notes in use on their own line under the
        # pickers, in voice green.
        self.key_box = Combo()
        self.key_box.setAccessibleName("비트 키")
        self.key_box.setToolTip(f"{CHROMATIC_RULE}\n키를 고르면 그 키의 음으로, 버전마다 제 방식대로 맞춥니다.")
        self.key_box.setMinimumContentsLength(4)
        self.key_box.set_values([CHROMATIC, *NOTE_NAMES])
        self.key_box.current(0)
        self.scale_box = Combo()
        self.scale_box.setAccessibleName("음계")
        self.scale_box.setMinimumContentsLength(3)
        self.scale_box.set_values(["단조", "장조"])
        self.scale_box.current(0)
        # The line under them: the notes in use at the left; at the right, while the key is
        # one 키 찾기 put in, KEY_FROM (애매함 in yellow when it was) and the way back to it.
        self.keys_hint = keys_hint = Elided(tone="voice", size=12 * s, weight="medium",
                                            tabular=True)
        keys_hint.configure(text=str(self.key_hint.get()))
        self.key_hint.changed.connect(lambda value: keys_hint.configure(text=str(value)))
        under = QWidget()
        line = QHBoxLayout(under)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(px(4))
        line.addWidget(keys_hint, 1)
        line.addStretch(0)  # the right part keeps to the right while the notes are hidden
        line.addSpacing(px(6))
        self.key_from = Label(KEY_FROM, tone="quiet", kind="small")
        self.key_doubt = Label(KEY_DOUBT, tone="amber", kind="small")
        self.key_answer = KeyAnswerButton(s, self._open_key_answer)
        for part in (self.key_from, self.key_doubt, self.key_answer):
            part.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            line.addWidget(part, 0, Qt.AlignmentFlag.AlignVCenter)
            part.hide()
        keys = self.key_row = self._row("비트 키", self.key_box, self.scale_box, wide=False,
                                        under=under)
        self._add(tune, keys)
        self.marks = Marks(body)
        self._key_action = actions["key_changed"]
        for box in (self.key_box, self.scale_box):
            box.bind("<<ComboboxSelected>>", lambda event: self._key_picked())
        self.out_of_key_box = Check("키 밖 음 허용", self.out_of_key,
                                    lambda: actions["out_of_key_changed"](self.out_of_key.get()))
        self._add(tune, self._row("키 밖 음 허용", self.out_of_key_box, wide=False))
        self.tune_group = tune
        # The 튠 group runs down to the page's bottom margin, as the 음정 and 테이크 cards do,
        # so the three columns end on one line; its rows stay at its top. At its foot, one
        # note at a time in one place: the missing engine (red), else what keeps the presets
        # off (amber or quiet), else the listening status. A note's last line sits on the
        # foot's line, so a two-line note grows upward and nothing under it moves.
        tune.list.addStretch(1)
        notes = QWidget()
        notes.setFixedHeight(px(NOTE_H + FOOT_PAD))
        stack = QVBoxLayout(notes)
        stack.setContentsMargins(0, 0, 0, px(FOOT_PAD))
        stack.setSpacing(0)
        stack.addStretch(1)
        self.engine_note = _note(tone="red", scale=s)
        self.engine_note.setText(NO_ENGINE)
        self.engine_note.setToolTip(ENGINE_DETAIL)
        self.engine_note.hide()
        self.tune_note = _note(scale=s)
        self.tune_note.hide()
        self.status_label = _note(scale=s)
        for note in (self.engine_note, self.tune_note, self.status_label):
            note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
            stack.addWidget(note)
        self.monitor_status.changed.connect(self._show_status)
        self._show_status(self.monitor_status.get())
        self.tune_notes = notes
        tune.list.addWidget(notes)
        column.addWidget(tune, 1)

        scroll = QScrollArea()
        scroll.setObjectName("StudioSettingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(settings)
        scroll.viewport().setAutoFillBackground(False)
        settings.setAutoFillBackground(False)
        scroll.setFixedWidth(px(SETTINGS_WIDTH[0]))
        columns.addWidget(scroll, 0)
        self.settings_scroll = scroll
        _Follow(row, lambda: self._fit_settings(row))

        # ---- centre: the record ring, and the pitch under it ------------------------------
        centre = QWidget()
        self.stage = stage = QVBoxLayout(centre)
        stage.setContentsMargins(0, 0, 0, 0)
        stage.setSpacing(0)
        self.canvas = _Station(self)
        self.start_button = Action(actions["start"])
        self.stop_button = Action(actions["stop"])
        self.stop_button.state = "disabled"
        for action in (self.start_button, self.stop_button):
            action.listeners.append(lambda _action: self._show_ring())
        for var in (self.timer, self.status):
            var.changed.connect(lambda _value: self._show_ring())
        self.hovered = False
        self.level = 0.0
        self.t = 0.0
        self.moving = theme.motion()  # the system allows animation (read once, as Qt does)
        stage.addWidget(self.canvas)
        # 음정's header sits on the 튠 header's line, the takes' header on 입력과 출력's: the
        # gap under the ring follows the header wherever the settings column puts it.
        self.pitch_gap = QSpacerItem(0, px(12), QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        stage.addItem(self.pitch_gap)
        _Follow(self.tune_head, self._align_pitch)

        # 음정: the note being sung and where the tuner puts it, on the semitone tracks. Its
        # title is a header over the card, as all four blocks of the page have theirs.
        self.pitch_head = self._header("음정")
        stage.addWidget(self.pitch_head)
        self.pitch_card = pitch = Card(margins=(px(18), px(10), px(8), px(10)), spacing=px(4))
        pitch.setMinimumWidth(px(340))
        self.pitch_canvas = _Canvas(self._draw_pitch)
        pitch.body.addWidget(self.pitch_canvas, 1)
        self.pitch_history = collections.deque(maxlen=PITCH_POINTS)  # (sung midi, target midi)
        self.pitch_now = None      # describe_pitch() of the last voiced moment
        self.pitch_target = None
        self.pitch_quiet = 0       # polls since the voice was last pitched
        self.pitch_live = False
        self.pitch_center = 57.0   # graph centre (midi), follows the singer smoothly
        stage.addWidget(pitch, 1)
        columns.addWidget(centre, 3)
        self.set_listen(1, False, False)

        # ---- takes ----------------------------------------------------------------------
        self.library = SongTakes(actions["platform"].desktop, s)
        console = actions["platform"].console
        if console is not None:  # where Windows picks the output takes and mixes play through
            self.library.choose_output = lambda: console.open_settings("sound")
        self.library.frame.setMinimumWidth(px(TAKES_WIDTH[0]))
        self.library.frame.setMaximumWidth(px(TAKES_WIDTH[1]))
        self.open_folder_button = Action(actions["open_folder"], "폴더")
        self.open_folder_button.attach(self.library.folder_button)
        # The empty list's 녹음 시작 is the record ring's action (Ctrl+R): on and off with it.
        self.record_why = ""  # what keeps recording from starting (the controller knows)
        self.start_button.attach(self.library.record_pill)
        self.start_button.listeners.append(lambda _action: self._show_record_why())
        takes = QWidget()
        takes.setMinimumWidth(px(TAKES_WIDTH[0]))
        takes.setMaximumWidth(px(TAKES_WIDTH[1]))
        lane = QVBoxLayout(takes)
        lane.setContentsMargins(0, px(RING_ROOM), 0, 0)
        lane.setSpacing(0)
        # 테이크 and its count over the card, 폴더 at the right: the page's one header pattern.
        self.takes_head = self._header("테이크", self.library.folder_button,
                                       detail=self.library.count)
        lane.addWidget(self.takes_head)
        lane.addWidget(self.library.frame)
        columns.addWidget(takes, 2)

        root.setCentralWidget(body)
        self._size_window(root)
        self.frame_timer = QTimer(body)
        self.frame_timer.setInterval(FRAME_MS)
        self.frame_timer.timeout.connect(self._tick)
        self._visibility = _Visibility(self)
        body.installEventFilter(self._visibility)
        self.stop_button.listeners.append(lambda _: self._resume())
        self._show_ring()
        self._resume()
        if hasattr(root, "on_destroy"):
            root.on_destroy(self._cancel_tick)
            root.on_destroy(self.library.close)

    # ---- building -------------------------------------------------------------------------
    def _header(self, text, button=None, detail=None) -> QWidget:
        """A block's header, over its group or card (입력과 출력, 튠, 음정, 테이크 alike): its
        title (DESIGN's Title role), a quiet detail beside it, and a quiet action at the
        right."""
        s = self.scale
        head = QWidget()
        head.setFixedHeight(round(32 * s))
        line = QHBoxLayout(head)
        # A pill ends on the group's edge; a switch on the line of the group's own switches.
        right = round(INSET * s) if isinstance(button, Switch) else 0
        line.setContentsMargins(round(INSET * s), 0, right, round(6 * s))
        label = QLabel(text)
        label.setFont(theme.font(15 * s, "semibold"))
        # Centred on the button's line, the button's top on the column's top line.
        line.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)
        if detail is not None:
            line.addSpacing(round(10 * s))
            line.addWidget(detail, 0, Qt.AlignmentFlag.AlignVCenter)
        line.addStretch(1)
        if button is not None:
            line.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        return head

    def _row(self, title, *controls, detail=None, wide=True, under=None) -> QWidget:
        """One row of a grouped list: the title (a secondary line under it when given), then
        the controls. wide: the controls take the row's width (popups, a slider); otherwise
        they keep theirs at the right edge (switches). under: a line under the whole row, its
        height kept whether it says anything or not."""
        s = self.scale
        row = _Row()
        row.setMinimumHeight(round(ROW_HEIGHT * s))
        outer = QVBoxLayout(row)
        outer.setContentsMargins(round(INSET * s), round(7 * s), round(INSET * s), round(7 * s))
        outer.setSpacing(round(3 * s))
        line = QHBoxLayout()
        line.setSpacing(round(10 * s))
        words = QVBoxLayout()
        words.setContentsMargins(0, 0, 0, 0)
        words.setSpacing(round(1 * s))
        label = title if isinstance(title, QLabel) else QLabel(title)
        words.addWidget(label)
        if detail is not None:
            if not isinstance(detail, QLabel):
                detail = Label(detail, tone="quiet", kind="small")
            words.addWidget(detail)
        if wide:
            holder = QWidget()
            holder.setFixedWidth(max(round(66 * s), detail.minimumWidth() if detail else 0))
            holder.setLayout(words)
            line.addWidget(holder)
            for control in controls:
                line.addWidget(control, 0 if isinstance(control, QLabel) else 1)
        else:
            line.addLayout(words, 1)
            for control in controls:
                line.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(line)
        if under is not None:
            slot = QWidget()
            slot.setFixedHeight(round(KeyAnswerButton.H * s))
            box = QHBoxLayout(slot)
            box.setContentsMargins(0, 0, 0, 0)
            box.addWidget(under)
            outer.addWidget(slot)
        return row

    @staticmethod
    def _add(group: Group, row: QWidget) -> QWidget:
        """Add a row of our own to a kit.Group, with the inset separator Group draws."""
        if group.rows:
            rule = QWidget()
            box = QHBoxLayout(rule)
            box.setContentsMargins(Group.INSET, 0, 0, 0)
            box.addWidget(separator())
            group.list.addWidget(rule)
        group.list.addWidget(row)
        group.rows.append(row)
        return row

    def _size_window(self, root):
        """The studio's own window (a mode without the console): clamped to the screen."""
        s = self.scale
        screen = root.screen() or QApplication.primaryScreen()
        area = screen.availableGeometry() if screen else None
        width, height = round(1840 * s), round(940 * s)
        if area is not None and area.width() > 0:
            width, height = min(width, area.width() - 16), min(height, area.height() - 40)
            root.setMinimumSize(min(area.width() - 16, round(1180 * s)),
                                min(area.height() - 80, round(620 * s)))
            root.resize(width, height)
            root.move(area.left() + (area.width() - width) // 2,
                      area.top() + (area.height() - height) // 2)
        else:
            root.resize(width, height)

    def _fit_settings(self, row):
        """The settings column's width: its share of the row (SETTINGS_ROOM and wider give
        it its widest), within SETTINGS_WIDTH. Only the window's width decides it."""
        s = self.scale
        margins = row.layout().contentsMargins()
        content = row.width() - margins.left() - margins.right()
        low, high = (round(n * s) for n in SETTINGS_WIDTH)
        width = max(low, min(high, round(content * SETTINGS_WIDTH[1] / SETTINGS_ROOM)))
        if self.settings_scroll.width() != width:
            self.settings_scroll.setFixedWidth(width)

    def _align_pitch(self):
        gap = max(round(12 * self.scale), self.tune_head.y() - self.canvas.height())
        if gap != self.pitch_gap.sizeHint().height():
            self.pitch_gap.changeSize(0, gap, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            self.stage.invalidate()

    # ---- frames ---------------------------------------------------------------------------
    def _resume(self):
        if not self.body.isVisible() or (not self.pitch_live and self.stop_button.state == "disabled"):
            self._pause()
        elif not self.frame_timer.isActive():
            self.frame_timer.start()

    def _pause(self):
        self.frame_timer.stop()

    def _cancel_tick(self):
        try:
            self.frame_timer.stop()
        except RuntimeError:
            pass  # already deleted with the window

    def _tick(self):
        try:
            self.t += FRAME_MS / 1000
            # The ring eases to its value on the shared clock (kit.Ring); a take's start fills
            # it in one sweep.
            self.canvas.ring.set_fraction(self._ring_target(), sweep=self._recording())
            if self.body.isVisible():
                self.canvas.update()
                if self.pitch_live:
                    self.pitch_canvas.update()
        except RuntimeError:
            pass  # The window is closing.

    # ---- route ----------------------------------------------------------------------------
    def _switch_output(self, cable):
        index = self.cable_index if cable else self.local_index
        if index is not None:
            self.monitor_output.current(index)
            self.monitor_output.event_generate("<<ComboboxSelected>>")

    def set_route(self, local, cable, idle, live, virtual, dual, why=""):
        """why: what keeps every route button off when idle is False (the controller knows)."""
        self.local_index, self.cable_index = local, cable
        current = self.monitor_output.current()
        missing = {self.local_button: "" if local is not None else NO_EARPHONES,
                   self.cable_button: "" if cable is not None else (
                       NO_CABLE if self.single_output else NO_CABLE_INPUT)}
        for button, index in ((self.local_button, local), (self.cable_button, cable)):
            selected = index is not None and not dual and index == current  # one segment
            button.configure(state="normal" if idle and index is not None else "disabled")
            set_on(button, selected, button.isEnabled(), why=why or missing[button])
        self.both_button.configure(
            state="normal" if idle and local is not None and cable is not None else "disabled")
        set_on(self.both_button, dual, self.both_button.isEnabled(),
               why=why or missing[self.local_button] or missing[self.cable_button])
        missing_device = False  # the note under the group names a device to connect: amber
        if dual:
            status = "동시 출력 중" if live else "동시 대기"
            hint = "듣는 장치와 가상 마이크에 같은 목소리를 보냅니다."
        elif current < 0:
            # 보낼 곳 says why no segment is chosen; the note under the group says what to do.
            status, hint = "출력 장치 없음", NO_OUTPUT_HINT
            missing_device = True
        elif virtual:
            status = "송출 중" if live else "송출 대기"
            hint = (say("음성 채팅 입력: CABLE Output 또는 기본 통신 장치")
                    if current == cable else say("가상 마이크에는 일반 CABLE Input을 선택하세요."))
            if local is None and current == cable:
                hint = NO_EARPHONES  # 듣는 장치 is off: say why under the group
                missing_device = True
        else:
            status = "듣는 중" if live else "듣기 대기"
            hint = (NO_CABLE_INPUT
                    if cable is None else "출력에서 이어폰을 고르면 이 창을 닫을 때까지 기억합니다.")
            missing_device = cable is None
        if self.single_output:
            hint = ("통화 앱에서 같은 가상 장치를 마이크로 선택하세요." if virtual else
                    "출력 목록에서 이어폰 또는 설치된 가상 장치를 선택하세요.")
            missing_device = False
            if not virtual and current >= 0 and self.feedback_risk(self.monitor_output.get()):
                hint, missing_device = SPEAKER_FEEDBACK, True
        hint_tone = "amber" if missing_device else "quiet"
        if why and not idle:
            # Every button is off for one reason: the note under the group says it, cause and
            # fix, once for the studio (the tune note and the pitch board do not repeat it).
            hint, hint_tone = why, cause_tone(why)
        route_why = hint if why and not idle else ""
        if route_why != self.route_why:
            self.route_why = route_why
            self._fit_note()  # the tune note may now repeat what this note says
        self.route_status.set(status)
        tone = ("virtual" if virtual and not dual else "voice") if live else "quiet"
        if self.route_label.property("tone") != tone:
            polish(self.route_label, tone=tone)
        if self.route_hint_label.property("tone") != hint_tone:
            polish(self.route_hint_label, tone=hint_tone)
        self.route_hint.set(hint)
        self.volume_label.configure(text="공통 음량" if dual else "송출 음량" if virtual else "듣기 음량")

    # ---- the tune engine ------------------------------------------------------------------
    def set_engine(self, ready: bool) -> None:
        """ready: ta_tune.dll loaded. Without it the presets cannot tune and the pitch board
        stays empty, and the studio says why where each of them shows."""
        self.engine_ready = ready
        self._fit_note()
        self._show_status(self.monitor_status.get())
        # The engine's file only on hover, as under the presets.
        self.pitch_canvas.setToolTip("" if ready else ENGINE_DETAIL)
        self.pitch_canvas.update()

    def _fit_note(self) -> None:
        """One note under the presets, in one place: the missing engine first (red), else the
        controller's reason, else the listening status. Where the route note above already
        says the cause (no output device), the tune note only says what it means here, quiet;
        another cause it says already (the list still loading) is not repeated."""
        engine = not self.engine_ready
        blocked = bool(self.tune_why) and not engine
        said = blocked and self._route_says(self.tune_why)
        output = said and CAUSE.get(self.tune_why) == "output"
        other = blocked and (output or not said)
        text, tone = ((TUNE_NEEDS_OUTPUT, "quiet") if output
                      else (self.tune_why, cause_tone(self.tune_why)))
        if self.tune_note.text() != text:
            self.tune_note.setText(text)
        if self.tune_note.property("tone") != tone:
            polish(self.tune_note, tone=tone)
        self.engine_note.setVisible(engine)
        self.tune_note.setVisible(other)
        self.status_label.setVisible(not (engine or other))
        # Presets that are off show no key: the key line goes even when the note is not needed.
        self.keys_hint.setVisible(not (engine or blocked))

    def _route_says(self, why) -> bool:
        """The note under the route group already says this cause (the list still loading,
        or no output device), so the tune note would repeat it."""
        if not self.route_why or not why:
            return False
        return why == self.route_why or CAUSE.get(why) == CAUSE.get(self.route_why) == "output"

    def _show_status(self, value) -> None:
        missing = value == LISTEN_OFF and not self.engine_ready
        # "튠 버튼을 눌러 시작하세요" is wrong while the presets are off; the note says why.
        blocked = value == LISTEN_OFF and bool(self.tune_why)
        self.status_label.setText(ENGINE_OFF if missing else "" if blocked else str(value))
        tone = "red" if missing else "quiet"
        if self.status_label.property("tone") != tone:
            polish(self.status_label, tone=tone)

    # ---- the presets the controller drives ------------------------------------------------
    def set_listen(self, version: int, on: bool, enabled: bool, why: str = "") -> None:
        """why: what keeps the presets off while enabled is False (the controller knows)."""
        self.autotune_version, self.autotune_on = version, on
        self._show_key_hint()
        for number, button in self.listen_buttons.items():
            active = on and number == version
            button.show_state("ON" if active else "OFF", "voice" if active else None, enabled,
                              why)
        why = "" if enabled else why
        if why != self.tune_why:
            self.tune_why = why
            self._fit_note()  # the note's words and tone
            self._show_status(self.monitor_status.get())
            self.pitch_canvas.update()  # its empty state follows what keeps the presets off
        self.canvas.update()

    def selected_key(self):
        index = self.key_box.current()
        if index <= 0:
            return None
        return (index - 1, self.scale_box.current() == 0)

    def set_key(self, key, enabled: bool) -> None:
        self.key_box.current(0 if key is None else key[0] + 1)
        if key is not None:
            self.scale_box.current(0 if key[1] else 1)
        self.key_box.configure(state="readonly" if enabled else "disabled")
        # Scale only matters once a key is chosen.
        self.scale_box.configure(state="readonly" if enabled and key is not None else "disabled")
        self.out_of_key_box.configure(state="normal" if enabled and key is not None else "disabled")
        # Both wait for a key: say so where they are off (not while tune itself is off).
        why = KEY_FIRST if enabled and key is None else ""
        set_why(self.scale_box, why)
        set_why(self.out_of_key_box, why)
        self.manual_key = key
        self._show_key_source()
        self._show_key_hint()

    def _key_picked(self):
        """The 비트 키 popups chose: the owner's own key, not 키 찾기's (keyfind.apply picks
        through here too, then names itself with set_key_source)."""
        self.key_source = None
        self._key_action(self.selected_key())
        self._show_key_source()

    def set_key_source(self, key, unsure: bool, why: str, open_answer) -> None:
        """키 찾기 put key in 비트 키 (keyfind.apply): the line under the popups says so while
        they show it, 애매함 when the answer was not sure; why (its confidence line) is the
        words' tooltip; open_answer goes back to it. The row is marked when the studio is
        next shown (arrive)."""
        self.key_source, self.key_unsure, self.open_key_answer = key, unsure, open_answer
        self.key_mark = True
        self.key_from.setText(f"{KEY_FROM}," if unsure else KEY_FROM)
        for part in (self.key_from, self.key_doubt):
            part.setToolTip(why)
        self._name_key_answer(KEY_ANSWER)
        self._show_key_source()

    def key_answer_gone(self) -> None:
        """키 찾기 started over: the answer the key came from is gone, so the glyph opens the
        page itself."""
        if self.key_source is not None:
            self._name_key_answer(KEY_PAGE)

    def _name_key_answer(self, words):
        button = self.key_answer
        if button.text() != words:
            button.setText(words)
            button.setToolTip(words)
            button.setAccessibleName(words)

    def _show_key_source(self) -> None:
        """The line's right part while the popups show the key 키 찾기 put in; once they show
        another, it goes (and with it the mark still owed)."""
        if self.key_source is not None and self.key_source != self.manual_key:
            self.key_source, self.key_mark = None, False
        shown = self.key_source is not None
        doubt = shown and self.key_unsure
        said = (f"{KEY_FROM}, {KEY_DOUBT}" if doubt else KEY_FROM) if shown else ""
        for part, on in ((self.key_from, shown), (self.key_doubt, doubt), (self.key_answer, shown)):
            if part.isHidden() == on:
                part.setVisible(on)
        # A screen reader on the key popup hears where its key came from.
        if self.key_box.accessibleDescription() != said:
            self.key_box.setAccessibleDescription(said)
        self.key_answer.setAccessibleDescription(said)

    def _open_key_answer(self):
        if self.open_key_answer is not None:
            self.open_key_answer()

    def arrive(self) -> None:
        """The studio is on screen (console.show_studio): a key 키 찾기 put in since it was last
        shown is marked once, a voice-green tint on the 비트 키 row that fades (kit.Marks)."""
        if self.key_mark and self.key_source is not None:
            self.marks.play({(self.key_row, None): VOICE})
        self.key_mark = False

    def _show_key_hint(self) -> None:
        """The line under the 비트 키 popups: the notes a chosen key tunes to; 크로매틱 says
        반음 단위 while a preset tunes (every preset alike), nothing while none does."""
        manual = self.manual_key
        if manual is not None:
            self.key_hint.set(korean_keys(scale_notes(manual)))  # what the tuner will actually use
        elif self.autotune_on and PRESETS[self.autotune_version].strength:
            self.key_hint.set(CHROMATIC_HINT)
        else:
            self.key_hint.set("")  # off, or 원음: nothing is tuned

    def show_pitch(self, sample) -> None:
        """~20x/s from the controller: (detected Hz, target Hz, confidence), or None when the
        microphone is not being analysed (monitoring off)."""
        live = sample is not None
        if self.pitch_live != live:
            self.pitch_live = live
            self._resume()
            self._show_ring()
            self.pitch_canvas.update()
        if sample is None:
            self.pitch_history.clear()
            self.pitch_now = self.pitch_target = None
            return
        detected, target, _ = sample
        info = describe_pitch(detected)
        if info is None:
            self.pitch_quiet += 1
            self.pitch_history.append((None, None))
            return
        self.pitch_now = info
        self.pitch_target = describe_pitch(target)
        self.pitch_quiet = 0
        self.pitch_history.append((info["exact"],
                                   self.pitch_target["midi"] if self.pitch_target else None))

    def show_level(self, peak: float, output_db: float | None, live: bool) -> None:
        self.voice_db.setText("목소리 " + (db_label(output_db) if live else "꺼짐"))
        tone = "" if live else "quiet"
        if (self.voice_db.property("tone") or "") != tone:
            polish(self.voice_db, tone=tone)
        self.level = max(peak, self.level * 0.85)

    # ---- the record ring ------------------------------------------------------------------
    def set_mix_why(self, why: str) -> None:
        """What keeps 믹스 off (no preset can run, or it would change nothing for the running
        preset): its tooltip and accessible description while it is off."""
        set_why(self.mix_box, why)

    def set_record_why(self, why: str) -> None:
        """What keeps recording from starting now: the tooltip of the empty list's 녹음 시작
        while it is off (the ring's caption says the controller's status instead)."""
        self.record_why = why
        self._show_record_why()

    def _show_record_why(self):
        set_why(self.library.record_pill, self.record_why)

    def _geometry(self):
        """The ring's centre and radius on the stage: centred across, near the top."""
        return self.canvas.width() / 2, RING_ROOM * self.scale + RING / 2, RING / 2

    def _inside(self, x, y):
        cx, cy, r = self._geometry()
        return (x - cx) ** 2 + (y - cy) ** 2 <= r * r

    def _ready(self):
        return self.start_button.state != "disabled" or self.stop_button.state != "disabled"

    def _recording(self) -> bool:
        return self.stop_button.state != "disabled"

    def _ring_target(self) -> float:
        """How much of the record ring is drawn: all of it while recording, else the voice's
        level while it is heard (the shared dB scale), else none."""
        if self._recording():
            return 1.0
        return peak_fraction(self.level) if self.pitch_live else 0.0

    def _ring_figure(self, recording: bool, ready: bool) -> tuple[str, str]:
        """The record ring's centre as (figure, unit): the clock while recording; ready, the
        level its fill shows, in whole dB, or 준비 below the ring's floor or while the voice is
        not heard; unable to record, a dash."""
        if recording:
            return self.timer.get(), ""
        if not ready:
            return "—", ""
        if not self.pitch_live or peak_fraction(self.level) <= 0:
            return READY_WORD, ""
        db = round(20 * math.log10(min(1.0, self.level)))
        return f"{db}" if db < 0 else "0", "dB"

    def _show_ring(self):
        """The ring's colour for the state: red recording; ready, my voice's green level on
        a dark green track (brighter under the pointer); a grey track dimmed into the ground
        when it cannot record. A take's start sweeps the red in (kit.SWEEP); the voice's level
        eases in and out."""
        recording = self._recording()
        ready = self._ready()
        ring = self.canvas.ring
        ring.set_role("record" if recording else "voice" if ready else None)
        ring.set_track(None if recording else (VOICE_TRACK_HOVER if self.hovered else VOICE_TRACK)
                       if ready else DISABLED_TRACK)
        ring.set_fraction(self._ring_target(), sweep=recording)
        if recording:
            words = STOP_TIP
        elif ready:
            words = RECORD_TIP
        else:
            words = self.status.get()
        if self.canvas.accessibleDescription() != words:
            self.canvas.setAccessibleDescription(words)
        self.canvas.update()

    def _set_hover(self, value):
        value = bool(value) and self._ready()
        if value != self.hovered:
            self.hovered = value
            self.canvas.setCursor(Qt.CursorShape.PointingHandCursor if value
                                  else Qt.CursorShape.ArrowCursor)
            self._show_ring()

    def _hover(self, x, y):
        inside = self._inside(x, y)
        self._set_hover(inside)
        # The ring's keys, said where it is pressed; off the ring, no tooltip.
        if not inside:
            tip = ""
        elif self.stop_button.state != "disabled":
            tip = STOP_TIP
        elif self.start_button.state != "disabled":
            tip = RECORD_TIP
        else:
            tip = ""
        if self.canvas.toolTip() != tip:
            self.canvas.setToolTip(tip)

    def _click(self, x, y):
        if not self._inside(x, y):
            return
        if self.stop_button.state != "disabled":
            self.stop_button.invoke()
        else:
            self.start_button.invoke()

    def _draw(self, p: QPainter, c: _Canvas):
        """In the ring: the clock, and the preset tuning the voice. Under it: what a click
        does (or why it cannot record), then the controller's status."""
        w, h = c.width(), c.height()
        if w < 2 or h < 2:
            return
        s = self.scale
        cx, cy, r = self._geometry()
        recording = self.stop_button.state != "disabled"
        ready = self._ready()
        inner = r - RING_STROKES[RING]
        if ready:
            # The record ring is a button: its face is filled, a step of grey (red while
            # recording) that hover raises one more step. 키 찾기's ring, which reads and is
            # never pressed, stays hollow.
            p.setPen(Qt.PenStyle.NoPen)
            face = (.1 if self.hovered else .06) if recording else (.07 if self.hovered else .035)
            p.setBrush(_alpha(RED if recording else WHITE, face))
            p.drawEllipse(QPointF(cx, cy), inner, inner)
        if key_focus(c):
            ring = r + 5.5  # the focus ring's 3 px stroke centred 4 px outside the ring
            focus_ring(p, QRectF(cx - ring, cy - ring, 2 * ring, 2 * ring), ring)

        # The centre says what the fill is: recording, the clock (tabular figures at the Ring
        # Figure's one size); ready, the voice's level in dB, or 준비 while nothing is heard;
        # unable to record, nothing to read.
        figure, unit = self._ring_figure(recording, ready)
        font = theme.font(FIGURE * s, "semibold", tabular=True)
        if not _figure_fits(font, figure, FIGURE_Y * s, inner):
            font = theme.font(FIGURE_SMALL * s, "semibold", tabular=True)
        p.setFont(font)
        p.setPen(QColor(WHITE if ready else QUIET))
        c.text(p, cx, cy + FIGURE_Y * s, figure, Qt.AlignmentFlag.AlignHCenter, inner * 2)
        if unit:
            p.setFont(theme.font(15 * s, "medium"))
            p.setPen(QColor(QUIET))
            c.text(p, cx, cy + UNIT_Y * s, unit, Qt.AlignmentFlag.AlignHCenter, inner * 2)
        # The preset tuning the voice, at the foot of the ring in voice green.
        # Its own name leads; the VER code follows quietly, as in the preset buttons' tooltips.
        if self.autotune_on and PRESETS[self.autotune_version].strength:
            name = PRESETS[self.autotune_version].name
            code = version_code(self.autotune_version)
            lead, small = theme.font(13 * s, "semibold"), theme.font(11 * s, "medium", tabular=True)
            gap = 5 * s
            lead_w = QFontMetricsF(lead).horizontalAdvance(name)
            code_w = QFontMetricsF(small).horizontalAdvance(code)
            left = cx - (lead_w + gap + code_w) / 2
            p.setFont(lead)
            p.setPen(QColor(VOICE))
            c.text(p, left, cy + PRESET_Y * s, name)
            p.setFont(small)
            p.setPen(QColor(QUIET))
            # On the name's baseline: the small code sits down by the fonts' ascent difference.
            big, little = QFontMetricsF(lead), QFontMetricsF(small)
            drop = (big.ascent() - big.descent() - little.ascent() + little.descent()) / 2
            c.text(p, left + lead_w + gap, cy + PRESET_Y * s + drop, code)

        # Under the ring: a red dot, what a click does and its key, centred as one group (the
        # key at every width: the ring is the record control, and Ctrl+R is its other way).
        # While recording the dot blinks once a second (steady without motion).
        caption = theme.font(13 * s, "semibold")
        y = cy + r + 22 * s
        if ready:
            words = STOP_WORDS if recording else RECORD_WORDS
            key = key_text("Ctrl+S" if recording else "Ctrl+R")
            key_font = theme.font(12 * s, "medium", tabular=True)
            dot, gap, key_gap = 4 * s, 7 * s, 9 * s
            lw = QFontMetricsF(caption).horizontalAdvance(words)
            kw = QFontMetricsF(key_font).horizontalAdvance(key)
            left = cx - (2 * dot + gap + lw + key_gap + kw) / 2
            if not recording or not self.moving or (self.t % 1.0) < 0.6:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(RED))
                p.drawEllipse(QPointF(left + dot, y), dot, dot)
            p.setFont(caption)
            p.setPen(QColor(RED if recording else TEXT))
            c.text(p, left + 2 * dot + gap, y, words)
            p.setFont(key_font)
            p.setPen(QColor(QUIET))
            c.text(p, left + 2 * dot + gap + lw + key_gap, y, key)
        else:
            # Off: the caption is the reason (the controller's status: 마이크 없음, …).
            p.setFont(caption)
            p.setPen(QColor(QUIET))
            words = QFontMetricsF(caption).elidedText(self.status.get(), Qt.TextElideMode.ElideRight, w)
            c.text(p, cx, y, words, Qt.AlignmentFlag.AlignHCenter, w)
        # The controller's status, except the plain idle word: the caption already says the
        # ring is ready.
        status = self.status.get()
        if ready and status and (recording or status != IDLE):
            p.setFont(theme.font(12 * s, "regular"))
            p.setPen(QColor(RED if status.startswith(CLIPPING) else QUIET))
            shown = QFontMetricsF(p.font()).elidedText(status, Qt.TextElideMode.ElideRight, w)
            c.text(p, cx, y + 23 * s, shown, Qt.AlignmentFlag.AlignHCenter, w)

    # ---- the pitch tracks -----------------------------------------------------------------
    def _pitch_empty(self) -> str:
        """What the empty pitch board says: the missing engine (red), the list still loading,
        else what will show here (a missing output is said once, under the route group)."""
        if not self.engine_ready:
            return ENGINE_PITCH
        if self.tune_why == NO_TUNE_OUTPUT:
            return PITCH_NO_OUTPUT
        if self.tune_why:
            return self.tune_why  # the device list still loading
        return PITCH_IDLE

    def _pitch_empty_rect(self, w, h):
        """The empty board's words, centred in the board."""
        s = self.scale
        room = QRectF(0, 0, w - 10 * s, h)
        words = QFontMetricsF(theme.font(13 * s, "regular")).boundingRect(
            room, int(Qt.AlignmentFlag.AlignCenter), self._pitch_empty()).height()
        top = max(0.0, h / 2 - 12 * s - words / 2)
        return QRectF(0, top, room.width(), words)

    def _draw_pitch(self, p: QPainter, c: _Canvas):
        w, h = c.width(), c.height()
        if w < 2 or h < 2:
            return
        s = self.scale
        p.fillRect(QRectF(0, 0, w, h), QColor(CARD))
        small = theme.font(12 * s, "regular")
        if not self.pitch_live:
            p.setFont(theme.font(13 * s, "regular"))
            p.setPen(QColor(QUIET if self.engine_ready else RED))
            message = self._pitch_empty()
            c.texts.append(message)
            p.drawText(self._pitch_empty_rect(w, h), int(Qt.AlignmentFlag.AlignCenter),
                       message)
            return
        tuned = self.autotune_on and bool(PRESETS[self.autotune_version].strength)
        accent = VOICE
        x = 0.0
        # Top: the note in words.
        now, fresh = self.pitch_now, self.pitch_quiet < 6  # hold ~0.3 s through breaths
        if now is not None:
            p.setFont(theme.font(20 * s, "semibold"))
            p.setPen(QColor(WHITE if fresh else QUIET))
            c.text(p, x, 20 * s, now["label"])
            p.setFont(theme.font(12 * s, "regular", tabular=True))
            p.setPen(QColor(QUIET))
            c.text(p, x, 50 * s, f"{now['letter']}   {now['hz']:.0f} Hz")
            off = abs(now["cents"])
            tone = VOICE if off <= 10 else (theme.AMBER if off > 25 else TEXT)
            p.setPen(QColor(tone if fresh else QUIET))
            c.text(p, x, 70 * s, f"{now['cents']:+d}센트, {now['advice']}")
            if tuned and self.pitch_target is not None:
                target = PRESETS[self.autotune_version].name
                p.setFont(theme.font(12 * s, "semibold"))
                p.setPen(QColor(accent if fresh else QUIET))
                c.text(p, x, 92 * s, f"→ {target}: {self.pitch_target['label']}")
        else:
            p.setFont(theme.font(13 * s, "regular"))
            p.setPen(QColor(QUIET))
            c.text(p, x, 44 * s, "소리를 내면 음정이 보입니다.")
        # Below: scrolling tracks, one labelled row per semitone.
        x0, x1 = 0.0, w - 12 * s
        top, bottom = 118 * s, h - 10 * s
        if bottom - top < 80 * s or x1 - x0 < 120 * s:
            return
        # As many semitones as fit at ROW_MIN, within SPAN: a short card keeps four each way
        # (closer rows would crowd their 12 px names); a tall one stops at an octave and
        # spends the rest on row height, so a cent off reads larger, not further away.
        span = max(SPAN[0], min(SPAN[1], int((bottom - top) / (ROW_MIN * s) / 2)))
        sung = [m for m, _ in list(self.pitch_history)[-30:] if m is not None]
        if sung:
            middle = sorted(sung)[len(sung) // 2]
            self.pitch_center += (middle - self.pitch_center) * 0.12
        lo, hi = round(self.pitch_center) - span, round(self.pitch_center) + span
        row = (bottom - top) / (hi - lo)

        def y(m):
            return top + (hi - min(max(m, lo - 0.5), hi + 0.5)) * row

        label_w = 84 * s
        target_now = self.pitch_target["midi"] if (self.pitch_target and fresh) else None
        if target_now is not None and lo <= target_now <= hi:
            band = _alpha(accent, .16) if tuned else _alpha(TEXT, .06)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(band)
            p.drawRoundedRect(QRectF(x0 + label_w - 6 * s, y(target_now) - row / 2,
                                     x1 - x0 - label_w + 6 * s, row), 4 * s, 4 * s)
        p.setFont(small)
        for m in range(lo, hi + 1):
            natural = "#" not in SOLFEGE[m % 12]
            p.setPen(_pen(theme.mix(CARD, TEXT, 0.12 if natural else 0.05), 1,
                          Qt.PenCapStyle.FlatCap))
            p.drawLine(QPointF(x0 + label_w, y(m)), QPointF(x1, y(m)))
            # Every semitone is named in the readable secondary grey; only the
            # black-key gridlines are dimmer, so no label falls below 4.5:1.
            p.setPen(QColor(QUIET))
            c.text(p, x0, y(m), note_label(m))
        points = list(self.pitch_history)
        step = (x1 - (x0 + label_w)) / PITCH_POINTS

        def px(i):
            return x1 - (len(points) - 1 - i) * step

        def runs(index, joined):
            """Polylines through consecutive points that belong together."""
            path, started = QPainterPath(), False
            for i in range(len(points)):
                value = points[i][index]
                if value is None:
                    started = False
                    continue
                if started and joined(points[i - 1][index], value):
                    path.lineTo(px(i), y(value))
                else:
                    path.moveTo(px(i), y(value))
                    started = True
            return path

        # Target: where the tuner puts the voice, a paper line (a faint guide when it is off).
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(_pen(TEXT if tuned else theme.mix(CARD, TEXT, 0.28), max(3.0, 4 * s)))
        p.drawPath(runs(1, lambda a, b: a is not None and a == b))
        # The voice itself, in voice green.
        p.setPen(_pen(VOICE, max(2.0, 2.5 * s)))
        p.drawPath(runs(0, lambda a, b: a is not None and abs(a - b) < 3))
        if points and points[-1][0] is not None:
            p.setPen(_pen(WHITE, max(1.5, 2 * s)))
            p.setBrush(QColor(VOICE))
            p.drawEllipse(QPointF(x1, y(points[-1][0])), 5 * s, 5 * s)
