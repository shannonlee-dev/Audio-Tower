"""녹음실: the record ring at the centre, what it needs at the left, the takes at the right.

The controller is shared with the console and predates Qt, so this view keeps the attribute
names and Tk-style calls it always exposed (``view.timer.set``, ``button.cget("state")``,
``box.configure(state=...)``). Controls it leaves out are None.

Layout, left to right, in the Mac world (theme.py):

    입력과 출력  [마이크 ▾]              ( record ring )          테이크          폴더
                 [출력 ▾]                 ( 00:00  )           12월 18일
                 보낼 곳 [내 출력][가상][두 곳]  ● 클릭해서 녹음      01  21:04  00:42  재생 🗑
                 듣기 음량 ─────o──      ┌ 음정 ───────────┐
    튠           [스냅][에코][원음]       │ the sung note    │
                 [그립][글라이드][클린]   │ semitone tracks  │
                 믹스, 비트 키, 키 밖 음  └──────────────────┘    재생 음량 ──o──

The record control is kit.Ring at its 220 px size, on the dB scale every ring reads: ready,
a paper ring that shows the voice's level while it is heard; recording, red, sweeping full
round as the take starts; grey when it cannot record (the caption under it says why). The ring
eases to each new value, unless the system asks for no animation.
"""

from __future__ import annotations

import collections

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
    QVBoxLayout,
    QWidget,
)

from ..config import APP_NAME, Mode
from ..core.meter_text import db_label
from ..tune import NOTE_NAMES, SOLFEGE, describe_pitch, note_label, notes_name, scale_notes
from ..tune.presets import PRESETS, version_label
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
from .kit import (
    DISABLED_TRACK,
    RING_STROKES,
    VOICE_TRACK,
    VOICE_TRACK_HOVER,
    Action,
    Card,
    Combo,
    Group,
    Ring,
    Segmented,
    Switch,
    Var,
    focus_ring,
    key_focus,
    peak_fraction,
    pill,
    separator,
    set_on,
    set_why,
)
from .song_takes import SongTakes
from .theme import (
    BG,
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
LISTEN_OFF = "출력 꺼짐, 튠 버튼을 눌러 시작하세요"
# Without ta_tune.dll every tune preset falls back to 원음 and nothing analyses the pitch;
# the studio says so in red, in the same words as the map's warning line.
ENGINE_OFF = "튠 엔진을 불러오지 못해 튠 없이 내 목소리만 들을 수 있습니다"
ENGINE_PITCH = "튠 엔진을 불러오지 못해\n음정을 표시할 수 없습니다.\n앱을 다시 설치하세요."
PITCH_IDLE = "튠을 켜면\n지금 부르는 음이 여기 보입니다."

# The pitch board while the presets are off for want of an output. The cause (출력 장치) is
# said once, in the route note at the left; the board gives the steps in their order (that
# note, then the studio's one 새로고침, over the group at the left, or F5), and only then what
# turning tune on will show here, so it never opens by asking for presets that are off.
PITCH_NO_OUTPUT = "왼쪽 안내대로 연결하고 F5 또는 왼쪽 위 새로고침을 누른 뒤\n튠을 켜면 부르는 음이 여기 보입니다."
# The route note while no output is listed: the cause is the popup's, the way out is the
# 새로고침 over the group (the studio's only one) or F5.
NO_OUTPUT_HINT = "장치를 연결한 뒤 F5 또는 위 새로고침을 누르세요."


def korean_keys(text: str) -> str:
    """The tuner's key names in the words the 비트 키 popups use: C Major -> C장조, A Minor ->
    A단조 (tune names keys in English for its presets)."""
    return text.replace(" Major", "장조").replace(" Minor", "단조")


# Ctrl+<key> switches a tune preset on or off (the controller binds them; the presets show them).
VERSION_SHORTCUTS = {"t": 1, "u": 3, "i": 4, "k": 5, "j": 7, "9": 9}
CLIPPING = "입력이 너무 큽니다"  # the controller's clipping warning starts with this
IDLE = "대기"  # the controller's status with nothing to report
WIDE_KEYS = 1600  # window width from which the record caption names its key (the tabs' rule)

# What a click on the ring does; a desktop app is clicked, not tapped.
RECORD_WORDS, STOP_WORDS = "클릭해서 녹음", "클릭해서 멈추기"
# The scale and 키 밖 음 허용 wait for a beat key.
KEY_FIRST = "비트 키를 고르면 바꿀 수 있습니다"
RECORD_TIP, STOP_TIP = "녹음 시작 (Ctrl+R)", "녹음 종료 및 저장 (Ctrl+S)"

RING = 220           # the record control: kit.Ring at its largest size
SETTINGS_WIDTH = 372  # the settings column (unscaled)
TAKES_WIDTH = (320, 440)  # the takes card, narrowest and widest
STAGE_HEIGHT = 292    # the ring, its caption and the status line under it
ROW_HEIGHT = 40       # one row of a grouped list
TOP_LINE = 20         # the page's top to the line the three columns start on
RING_ROOM = 8         # over the record ring: its focus ring's room (drawn 7 px outside it)
NOTE_GAP, NOTE_H = 6, 34  # a note under a group: the gap over it and its fixed height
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
    it, quietly, the version and the shortcut. It is checkable for a screen reader, but a click
    only asks the controller (show_state says what really happened)."""

    def __init__(self, version, label, command, scale, parent=None):
        super().__init__(parent)
        self.version = version
        self.mark = f"VER{version}" if PRESETS[version].strength else ""
        self.state_text, self.tone, self._state, self.why = "OFF", None, "normal", ""
        self.s = scale
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(round(42 * scale))
        self.setMinimumWidth(round(84 * scale))
        self.setAccessibleName(label)
        self.setAccessibleDescription("꺼짐")
        key = next((k for k, v in VERSION_SHORTCUTS.items() if v == version), None)
        self.key_text = f"Ctrl+{key.upper()}" if key else ""
        self.setToolTip(PRESETS[version].description
                        + (f"\n켜고 끄기: {self.key_text}" if key else ""))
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
            self.setAccessibleDescription(f"{state}. {why}" if why else state)
            self.update()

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
            fill, edge = QColor(theme.mix(RAISED, BG, .55)), QColor(theme.mix(HOVER, BG, .55))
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
        small = theme.font(11 * s, "medium", tabular=True)
        words = "   ".join(part for part in (self.mark, self.key_text) if part)
        if QFontMetricsF(small).horizontalAdvance(words) > self.width() - 12 * s:
            words = self.mark or self.key_text
        p.setFont(small)
        p.setPen(quiet)
        p.drawText(QRectF(0, 22 * s, self.width(), 15 * s), int(Qt.AlignmentFlag.AlignCenter), words)
        p.end()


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
        self.mix = Var(True)  # 믹스: optional mixing and reverb on Snap and No Tune
        self.out_of_key = Var(False)  # with a key: a held note outside it stays
        self.play_button = None
        self.folder_button = None
        self.local_index = self.cable_index = None
        self.autotune_version = 1
        self.autotune_on = False
        self.manual_key = None

        self.body = body = QWidget()
        body.setObjectName("Page")
        columns = QHBoxLayout(body)
        # The three columns start on one line (TOP_LINE under the page's top) and their last
        # cards end on one line, NOTE_BAND over the page's bottom: under the tune group that
        # band holds its note. The page's top margin leaves the record ring's focus ring room
        # over that line, so the side columns step down to it.
        columns.setContentsMargins(px(24), px(TOP_LINE - RING_ROOM), px(24), px(24))
        columns.setSpacing(px(20))
        band = px(NOTE_GAP + NOTE_H)

        # ---- settings: input and output, then tune ---------------------------------------
        settings = QWidget()
        settings.setObjectName("StudioSettings")
        column = QVBoxLayout(settings)
        column.setContentsMargins(0, px(RING_ROOM), 0, 0)
        column.setSpacing(0)

        refresh = pill("새로고침")
        refresh.setToolTip("마이크와 출력 장치를 다시 찾습니다 (F5)")
        self.refresh_button = Action(actions["refresh_devices"], "새로고침")
        self.refresh_button.attach(refresh)
        column.addWidget(self._header("입력과 출력", refresh))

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
        column.addSpacing(px(8))
        # The room left goes between the two groups: input and output stays at the top, and
        # the tune group ends on the pitch and takes cards' bottom line.
        column.addStretch(1)

        column.addWidget(self._header("튠"))
        tune = Group()
        presets = QWidget()
        grid = QGridLayout(presets)
        grid.setContentsMargins(px(10), px(10), px(10), px(10))
        grid.setHorizontalSpacing(px(8))
        grid.setVerticalSpacing(px(8))
        self.listen_buttons = {}
        for index, version in enumerate(PRESETS):
            button = TuneButton(version, version_label(version), actions["toggle_listen"], s)
            grid.addWidget(button, index // 3, index % 3)
            self.listen_buttons[version] = button
        self.listen_row = presets
        self._add(tune, presets)
        self.mix_box = Check("믹스: 컴프, EQ, 리버브 (스냅과 원음에서)", self.mix,
                             lambda: actions["mix_changed"](self.mix.get()))
        self._add(tune, self._row("믹스", self.mix_box, detail="컴프, EQ, 리버브 (스냅과 원음에서)",
                                  wide=False))
        # Beat key for the tuner: automatic, or the key and scale of the beat; the notes in
        # use on their own line under the pickers, in voice green.
        self.key_box = Combo()
        self.key_box.setAccessibleName("비트 키")
        self.key_box.setMinimumContentsLength(4)
        self.key_box.set_values(["자동", *NOTE_NAMES])
        self.key_box.current(0)
        self.scale_box = Combo()
        self.scale_box.setAccessibleName("음계")
        self.scale_box.setMinimumContentsLength(3)
        self.scale_box.set_values(["단조", "장조"])
        self.scale_box.current(0)
        self.keys_hint = keys_hint = Label(var=self.key_hint, tone="voice", kind="small")
        keys_hint.setFont(theme.font(12 * s, "medium", tabular=True))
        keys = self._row("비트 키", self.key_box, self.scale_box, wide=False, under=keys_hint)
        self._add(tune, keys)
        self._key_action = actions["key_changed"]
        for box in (self.key_box, self.scale_box):
            box.bind("<<ComboboxSelected>>", lambda event: self._key_action(self.selected_key()))
        self.out_of_key_box = Check("키 밖 음 허용", self.out_of_key,
                                    lambda: actions["out_of_key_changed"](self.out_of_key.get()))
        self._add(tune, self._row("키 밖 음 허용", self.out_of_key_box, wide=False))
        column.addWidget(tune)
        column.addSpacing(px(NOTE_GAP))
        # Under the presets, one note at a time in one place: the missing engine (red), else
        # what keeps the presets off (amber or quiet), else the listening status.
        notes = QWidget()
        notes.setFixedHeight(px(NOTE_H))
        stack = QVBoxLayout(notes)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(0)
        self.engine_note = _note(tone="red", scale=s)
        self.engine_note.setText(NO_ENGINE)
        self.engine_note.setToolTip(ENGINE_DETAIL)
        self.engine_note.hide()
        self.tune_note = _note(scale=s)
        self.tune_note.hide()
        self.status_label = _note(scale=s)
        for note in (self.engine_note, self.tune_note, self.status_label):
            stack.addWidget(note)
        stack.addStretch(1)
        self.monitor_status.changed.connect(self._show_status)
        self._show_status(self.monitor_status.get())
        column.addWidget(notes)

        scroll = QScrollArea()
        scroll.setObjectName("StudioSettingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(settings)
        scroll.viewport().setAutoFillBackground(False)
        settings.setAutoFillBackground(False)
        scroll.setFixedWidth(px(SETTINGS_WIDTH))
        columns.addWidget(scroll, 0)

        # ---- centre: the record ring, and the pitch under it ------------------------------
        centre = QWidget()
        stage = QVBoxLayout(centre)
        stage.setContentsMargins(0, 0, 0, band)
        stage.setSpacing(px(12))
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

        # 음정: the note being sung and where the tuner puts it, on the semitone tracks.
        pitch = Card(margins=(px(18), px(14), px(8), px(10)), spacing=px(4))
        pitch.setMinimumWidth(px(340))
        pitch.body.addWidget(Label("음정", kind="title"))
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
        lane.setContentsMargins(0, px(RING_ROOM), 0, band)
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
    def _header(self, text, button=None) -> QWidget:
        """A grouped list's header: its section label, and a quiet action at the right."""
        s = self.scale
        head = QWidget()
        head.setFixedHeight(round(32 * s))
        line = QHBoxLayout(head)
        line.setContentsMargins(round(INSET * s), 0, 0, round(6 * s))
        label = QLabel(text)
        label.setFont(theme.font(13 * s, "semibold"))
        # Centred on the button's line, so the label and the button's word share a baseline
        # (both 13 px), the button's top on the column's top line.
        line.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)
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
        row = QWidget()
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
            slot.setFixedHeight(round(16 * s))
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
            # The empty popup already reads 출력 장치 없음; the note under the group says
            # what to do, so the status stays empty.
            status, hint = "", NO_OUTPUT_HINT
            missing_device = True
        elif virtual:
            status = "송출 중" if live else "송출 대기"
            hint = ("음성 채팅 입력: CABLE Output 또는 기본 통신 장치"
                    if current == cable else "가상 마이크에는 일반 CABLE Input을 선택하세요.")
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
        controller's reason unless the route note above says the same cause (the device list
        still loading, no output device), else the listening status."""
        engine = not self.engine_ready
        blocked = bool(self.tune_why) and not engine
        other = blocked and not self._route_says(self.tune_why)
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
        for number, button in self.listen_buttons.items():
            active = on and number == version
            button.show_state("ON" if active else "OFF", "voice" if active else None, enabled,
                              why)
        why = "" if enabled else why
        if why != self.tune_why:
            self.tune_why = why
            self.tune_note.setText(why)
            if self.tune_note.property("tone") != cause_tone(why):
                polish(self.tune_note, tone=cause_tone(why))
            self._fit_note()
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

    def show_notes_in_use(self, major_tonic) -> None:
        """Auto mode: show the key the tuner detected so it can be matched to the beat."""
        manual = self.manual_key
        if manual is not None:
            self.key_hint.set(korean_keys(scale_notes(manual)))  # what the tuner will actually use
        elif not self.autotune_on:
            self.key_hint.set("")
        elif (key := PRESETS[self.autotune_version].default_key) is not None:
            self.key_hint.set(f"{version_label(self.autotune_version)} 기본 음계: " + korean_keys(notes_name(key[0])))
        elif major_tonic is None:
            self.key_hint.set("")
        elif major_tonic < 0:
            # Only Snap estimates the key automatically.
            chromatic = self.autotune_version != 1
            self.key_hint.set("반음 단위" if chromatic else "키 듣는 중…")
        else:
            self.key_hint.set("감지: " + korean_keys(notes_name(major_tonic)))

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
        """What keeps 믹스 off while no preset can run: its tooltip while it is off."""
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
        if self.hovered and ready:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_alpha(RED if recording else WHITE, .1 if recording else .07))
            p.drawEllipse(QPointF(cx, cy), inner, inner)
        if key_focus(c):
            ring = r + 5.5  # the focus ring's 3 px stroke centred 4 px outside the ring
            focus_ring(p, QRectF(cx - ring, cy - ring, 2 * ring, 2 * ring), ring)

        # The clock in tabular figures, a little above the centre; it shrinks only when an
        # hour-long take would not fit inside the ring.
        clock = self.timer.get()
        size = 44.0  # the Ring Figure
        while size > 28 and QFontMetricsF(theme.font(size * s, "semibold", tabular=True)) \
                .horizontalAdvance(clock) > inner * 1.7:
            size -= 2
        p.setFont(theme.font(size * s, "semibold", tabular=True))
        p.setPen(QColor(WHITE if ready else QUIET))
        c.text(p, cx, cy - 8 * s, clock, Qt.AlignmentFlag.AlignHCenter, inner * 2)
        # The preset tuning the voice, under the clock in voice green.
        if self.autotune_on and PRESETS[self.autotune_version].strength:
            p.setFont(theme.font(13 * s, "semibold"))
            p.setPen(QColor(VOICE))
            c.text(p, cx, cy + 32 * s, version_label(self.autotune_version),
                   Qt.AlignmentFlag.AlignHCenter, inner * 1.8)

        # Under the ring: a red dot, what a click does and its key (on a wide window), centred
        # as one group. While recording the dot blinks once a second (steady without motion).
        caption = theme.font(13 * s, "semibold")
        y = cy + r + 22 * s
        if ready:
            words = STOP_WORDS if recording else RECORD_WORDS
            key = ("Ctrl+S" if recording else "Ctrl+R") if c.window().width() >= WIDE_KEYS else ""
            key_font = theme.font(12 * s, "medium", tabular=True)
            dot, gap, key_gap = 4 * s, 7 * s, 9 * s
            lw = QFontMetricsF(caption).horizontalAdvance(words)
            kw = QFontMetricsF(key_font).horizontalAdvance(key) if key else 0.0
            left = cx - (2 * dot + gap + lw + (key_gap + kw if key else 0)) / 2
            if not recording or not self.moving or (self.t % 1.0) < 0.6:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(RED))
                p.drawEllipse(QPointF(left + dot, y), dot, dot)
            p.setFont(caption)
            p.setPen(QColor(RED if recording else TEXT))
            c.text(p, left + 2 * dot + gap, y, words)
            if key:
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
        span = max(5, min(12, int((bottom - top) / (ROW_MIN * s) / 2)))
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
            # Every semitone is named; the black-key ones a little dimmer.
            p.setPen(QColor(QUIET if natural else theme.mix(CARD, QUIET, 0.62)))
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
