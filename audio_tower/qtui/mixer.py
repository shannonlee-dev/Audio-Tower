"""The mix window: a studio take and the MR recorded with it, each a row of one card.

Per track: its code (V, MR), volume, 음소거, 솔로 and a waveform on the shared timeline (click to
seek). Below, in its own group: the sync nudge for the voice. 내보내기 writes the mix as one
WAV. The voice is drawn in voice green; the MR came from the browser, so it is Chrome's blue.
"""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFontMetricsF,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..core.mix import MAX_VOLUME, RATE, SYNC_RANGE_MS, Mix, Player
from ..core.takes import backing_track
from ..ui.dialogs import filedialog, messagebox
from . import theme
from .dialogs import explain, output_action
from .kit import Card, Group, focus_ring, pill, separator, set_on
from .paths import Code
from .theme import BG, CHROME, INK, TEXT, TRACK, VOICE, WHITE, polish

MR_COLOR = CHROME
TRACKS = (("voice", "목소리", VOICE), ("mr", "MR", MR_COLOR))
# A track's code: V for my voice; MR is no sound code of its own (the codes are V, C and M),
# so its badge is a music-note glyph and its name says MR (NoteCode).
CODES = {"voice": "V", "mr": ""}
ROLES = {"voice": "voice", "mr": "chrome"}
SAVE_DELAY_MS = 600
TICK_MS = 40


class NoteCode(Code):
    """MR's badge: the code's rounded square with a music note in place of a letter (a second
    letter code would read as a sound code beside V, C and M). Tinted while the track is
    heard, grey while it is not, as Code."""

    def __init__(self, color, size=20, name="MR"):
        super().__init__("", color, size=size, name=name)

    def paintEvent(self, event):
        super().paintEvent(event)  # the square
        n = self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = QColor(self.color if self.on else theme.QUIET)
        p.setPen(QPen(ink, max(1.3, n * .075), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        x = (self.width() - n) / 2
        stem = x + n * .58
        p.drawLine(QPointF(stem, n * .68), QPointF(stem, n * .24))
        flag = QPainterPath(QPointF(stem, n * .24))
        flag.cubicTo(QPointF(stem + n * .04, n * .36), QPointF(stem + n * .2, n * .34),
                     QPointF(stem + n * .18, n * .5))
        p.drawPath(flag)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink)
        p.translate(x + n * .45, n * .7)
        p.rotate(-20)
        p.drawEllipse(QPointF(0, 0), n * .15, n * .11)
        p.end()


class _KeyFocus:
    """Draw the focus ring only when focus came from the keyboard."""

    keyed = False

    def focusInEvent(self, event):
        self.keyed = event.reason() in (Qt.FocusReason.TabFocusReason,
                                        Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.keyed = False
        super().focusOutEvent(event)


class Fader(_KeyFocus, QWidget):
    """A flat line slider: the groove, the part filled from ``origin`` in the line colour,
    a paper knob. Click or drag to set, wheel to step, double-click for ``default``."""

    def __init__(self, low, high, command, color, length, scale, origin=None, default=None,
                 step=1, parent=None):
        super().__init__(parent)
        self.low, self.high, self.command, self.color, self.step = low, high, command, color, step
        self.origin = low if origin is None else origin
        self.default = self.origin if default is None else default
        self.value = self.default
        self.scale = scale
        self.setMinimumWidth(length)
        self.setFixedHeight(round(28 * scale))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self):
        return QSize(self.minimumWidth(), round(28 * self.scale))

    def get(self):
        return self.value

    def set(self, value):
        self.value = round(min(max(value, self.low), self.high))
        self.update()
        self.command(self.value)

    def _span(self):
        pad = round(12 * self.scale)
        return pad, max(pad + 1, self.width() - pad)

    def _x(self, value):
        left, right = self._span()
        return left + (value - self.low) / (self.high - self.low) * (right - left)

    def _pointer(self, x):
        left, right = self._span()
        self.set(self.low + (x - left) / (right - left) * (self.high - self.low))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pointer(event.position().x())

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pointer(event.position().x())

    def mouseDoubleClickEvent(self, _event):
        self.set(self.default)

    def wheelEvent(self, event):
        self.set(self.value + (self.step if event.angleDelta().y() > 0 else -self.step))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Up):
            self.set(self.value + self.step)
        elif event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Down):
            self.set(self.value - self.step)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):
        """A Mac slider: a thin track, the part from origin filled in the track's colour, a
        white knob with a soft shadow; Apple's focus ring around the knob from the keyboard."""
        s = self.scale
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = self.height() / 2
        left, right = self._span()
        width = max(3.0, 4 * s)
        p.setPen(QPen(QColor(TRACK), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(left, middle), QPointF(right, middle))
        x = self._x(self.value)
        p.setPen(QPen(QColor(self.color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(self._x(self.origin), middle), QPointF(x, middle))
        r = 9 * s
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawEllipse(QPointF(x, middle + 1 * s), r + 0.5, r + 0.5)
        shade = QColor(INK)
        shade.setAlphaF(.35)
        p.setPen(QPen(shade, 1))
        p.setBrush(QColor(WHITE if self.underMouse() else TEXT))
        p.drawEllipse(QPointF(x, middle), r, r)
        if self.hasFocus() and self.keyed:
            focus_ring(p, QRectF(x - r - 4, middle - r - 4, 2 * r + 8, 2 * r + 8), r + 4)
        p.end()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)


class Waveform(QWidget):
    """One track's peaks on the shared timeline, with the playhead. Click to seek."""

    def __init__(self, window, key, scale, parent=None):
        super().__init__(parent)
        self.window, self.key, self.scale = window, key, scale
        self._wave = None
        self.setMinimumHeight(round(64 * scale))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.window.seek_click(self, event.position().x())

    def paintEvent(self, _event):
        s, w, h = self.scale, self.width(), self.height()
        if w < 4 or h < 4:
            return
        ratio = self.devicePixelRatioF()
        if self._wave is None or self._wave[0] != (w, h, ratio):
            self._wave = (w, h, ratio), self._render_wave(w, h, ratio)
        p = QPainter(self)
        p.drawPixmap(0, 0, self._wave[1])
        inset = round(6 * s)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Playhead: a white line with a round head, as a Mac editor draws it.
        length = self.window.mix.length() or 1
        x = inset + min(self.window.player.position / length, 1.0) * (w - 2 * inset)
        p.setPen(QPen(QColor(WHITE), max(1.5, 2 * s), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x, 9 * s), QPointF(x, h - 6 * s))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(WHITE))
        p.drawEllipse(QPointF(x, 7 * s), 3.5 * s, 3.5 * s)
        p.end()

    def _render_wave(self, w, h, ratio):
        """Only the playhead changes between ticks. Cache one raster per track."""
        s = self.scale
        pixmap = QPixmap(self.size() * ratio)
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(BG))
        p.drawRoundedRect(QRectF(0, 0, w, h), 8 * s, 8 * s)  # a well in the card
        gain = self.window.mix.settings.gains()[0 if self.key == "voice" else 1]
        color = dict((k, c) for k, _, c in TRACKS)[self.key] if gain else TRACK
        step = max(2, round(3 * s))
        inset = round(6 * s)
        peaks = self.window.mix.peaks(self.key, max(1, (w - 2 * inset) // step))
        top = max(peaks, default=0.0)
        middle, reach = h / 2, h / 2 - 8 * s
        bars = QPainterPath()
        bar = max(1.0, step - 1.0)
        for column, peak in enumerate(peaks):
            if peak <= 0 or not top:
                continue
            half = max(1.0, peak / top * reach)
            x = inset + column * step
            bars.addRoundedRect(QRectF(x, middle - half, bar, half * 2), bar / 2, bar / 2)
        p.setBrush(QColor(color))
        p.drawPath(bars)
        p.end()
        return pixmap


class PlayButton(_KeyFocus, QAbstractButton):
    """The transport: a white disc with a drawn play triangle or pause bars in ink."""

    def __init__(self, scale, parent=None):
        super().__init__(parent)
        self.scale = scale
        self.playing = False
        size = round(36 * scale)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("재생")

    def sizeHint(self):
        return QSize(self.width(), self.height())

    def set_playing(self, playing):
        if playing != self.playing:
            self.playing = playing
            self.setAccessibleName("일시정지" if playing else "재생")
            self.update()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event):
        s = self.scale
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.hasFocus() and self.keyed:
            focus_ring(p, QRectF(self.rect()), self.width() / 2)
            rect = rect.adjusted(3, 3, -3, -3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(WHITE if self.underMouse() else TEXT))
        p.drawEllipse(rect)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(INK))
        c = rect.center()
        if self.playing:
            bar_w, bar_h, gap = 3.5 * s, 13 * s, 2.5 * s
            p.drawRoundedRect(QRectF(c.x() - gap - bar_w, c.y() - bar_h / 2, bar_w, bar_h), 1, 1)
            p.drawRoundedRect(QRectF(c.x() + gap, c.y() - bar_h / 2, bar_w, bar_h), 1, 1)
        else:
            k = 6.5 * s
            path = QPainterPath(QPointF(c.x() - k * 0.6, c.y() - k))
            path.lineTo(QPointF(c.x() + k, c.y()))
            path.lineTo(QPointF(c.x() - k * 0.6, c.y() + k))
            path.closeSubpath()
            p.drawPath(path)
        p.end()


class _Window(QDialog):
    def __init__(self, owner, parent):
        super().__init__(parent)
        self.owner = owner
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setModal(False)
        self.setObjectName("MixWindow")
        self.setStyleSheet(f"QDialog#MixWindow {{ background: {BG}; }}")

    def title(self):
        return self.windowTitle()

    def closeEvent(self, event):
        event.accept()
        self.owner.close()


def clock(frames: int) -> str:
    seconds = int(frames // RATE)
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def _toggle(text, command, s):
    """A bordered Mac push button for 음소거 and 솔로: paper when muted, the track's colour on
    solo. Its box fits its word and never changes with its state."""
    button = pill(text, command)
    height = round(24 * s)
    metrics = QFontMetricsF(theme.font(12 * s, "semibold"))
    width = math.ceil(metrics.horizontalAdvance(text)) + round(20 * s)
    button.setFixedSize(width, height)
    button.setStyleSheet(f"QPushButton {{ min-height: {height - 2}px; max-height: {height - 2}px;"
                         f" padding: 0; font-size: {round(12 * s)}px; font-weight: 600; }}"
                         f"QPushButton[keyfocus=\"true\"] {{ min-height: {height - 6}px;"
                         f" max-height: {height - 6}px; padding: 0; }}")
    return button


class MixerWindow:
    def __init__(self, parent, take: Path, audio, scale=1.0):
        """Raises OSError/ValueError when the take or its MR cannot be read."""
        self.take = take
        when = datetime.fromtimestamp(take.stat().st_mtime)
        self.mix = Mix(take)
        self.player = Player(audio, self.mix)
        self.scale = s = scale
        self.on_exported = lambda path: None
        self.choose_output = None  # opens the Windows output picker (SongTakes sets it)
        self.on_closed = lambda: None
        self.closed = False
        self.ready = False  # no saving while the faders take their first values
        self.audible = {}
        px = lambda n: round(n * s)  # noqa: E731

        self.window = window = _Window(self, parent if isinstance(parent, QWidget) else None)
        window.setWindowTitle(f"믹스 – {when:%m월 %d일 %H:%M}")
        window.resize(px(880), px(440))
        window.setMinimumSize(px(600), px(380))
        self.save_timer = QTimer(window)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self.save)
        space = QShortcut(QKeySequence(Qt.Key.Key_Space), window)
        space.activated.connect(self.toggle)

        outer = QVBoxLayout(window)
        outer.setContentsMargins(px(24), px(18), px(24), px(18))
        outer.setSpacing(0)
        head = QHBoxLayout()
        head.setSpacing(px(12))
        self.play_button = PlayButton(s)
        self.play_button.setToolTip("재생과 일시정지 (Space)")
        self.play_button.clicked.connect(self.toggle)
        head.addWidget(self.play_button)
        title = QLabel("믹스")
        polish(title, kind="heading")
        head.addWidget(title)
        head.addSpacing(px(4))
        self.time = QLabel("")
        self.time.setFont(theme.font(15 * s, "medium", tabular=True))
        polish(self.time, tone="quiet")
        head.addWidget(self.time)
        head.addStretch(1)
        self.status = QLabel("")
        polish(self.status, tone="quiet", kind="small")
        head.addWidget(self.status)
        self.export_button = pill("내보내기…", self.export, role="paper", on=True)
        self.export_button.setToolTip("믹스를 WAV 파일 하나로 저장합니다")
        head.addWidget(self.export_button)
        outer.addLayout(head)
        outer.addSpacing(px(16))

        # The two tracks, rows of one card: code and name, 음소거 and 솔로, the waveform, the volume.
        tracks = Card(margins=(px(14), px(12), px(16), px(12)), spacing=0)
        self.canvases, self.mute_buttons, self.solo_buttons, self.codes = {}, {}, {}, {}
        self.volume_scales, self.volume_texts = {}, {}
        for row, (key, label, color) in enumerate(TRACKS):
            if row:
                tracks.body.addSpacing(px(10))
                tracks.body.addWidget(separator())
                tracks.body.addSpacing(px(10))
            line = QHBoxLayout()
            line.setSpacing(px(8))
            names = QHBoxLayout()
            names.setSpacing(px(8))
            # The track's code, as every view names the sound: V for my voice; MR, which came
            # from the browser, a note glyph in the apps' blue. Tinted while the track is heard.
            if CODES[key]:
                code = Code(CODES[key], color, size=round(20 * s), name=label)
            else:
                code = NoteCode(color, size=round(20 * s), name=label)
            names.addWidget(code)
            name = QLabel(label)
            name.setFont(theme.font(13 * s, "semibold"))
            name.setFixedWidth(px(48))
            names.addWidget(name)
            line.addLayout(names)
            mute = _toggle("음소거", lambda k=key: self.toggle_flag(k, "mute"), s)
            mute.setToolTip(f"{label} 트랙을 끕니다")
            mute.setAccessibleName(f"{label} 음소거")
            line.addWidget(mute)
            solo = _toggle("솔로", lambda k=key: self.toggle_flag(k, "solo"), s)
            solo.setToolTip(f"{label} 트랙만 듣습니다")
            solo.setAccessibleName(f"{label} 솔로")
            line.addWidget(solo)
            line.addSpacing(px(6))
            canvas = Waveform(self, key, s)
            canvas.setAccessibleName(f"{label} 파형")
            line.addWidget(canvas, 1)
            line.addSpacing(px(10))
            volume = Fader(0, round(MAX_VOLUME * 100),
                           lambda value, k=key: self.volume_changed(k, value), color,
                           px(150), s, default=100, step=5)
            volume.setAccessibleName(f"{label} 음량")
            line.addWidget(volume)
            text = QLabel("")
            text.setFont(theme.font(13 * s, "medium", tabular=True))
            text.setFixedWidth(px(48))
            text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            line.addWidget(text)
            tracks.body.addLayout(line, 1)
            self.codes[key] = code
            self.canvases[key], self.mute_buttons[key], self.solo_buttons[key] = canvas, mute, solo
            self.volume_scales[key], self.volume_texts[key] = volume, text
        outer.addWidget(tracks, 1)
        outer.addSpacing(px(12))

        # 싱크: the voice nudged against the MR, in its own group.
        group = Group()
        sync_row = QWidget()
        sync = QHBoxLayout(sync_row)
        sync.setContentsMargins(px(14), px(8), px(16), px(8))
        sync.setSpacing(px(10))
        sync_label = QLabel("싱크")
        sync_label.setFont(theme.font(13 * s, "semibold"))
        sync_label.setFixedWidth(px(48))
        sync.addWidget(sync_label)
        before = QLabel("목소리 앞으로")
        polish(before, tone="quiet", kind="small")
        sync.addWidget(before)
        self.sync_scale = Fader(-SYNC_RANGE_MS, SYNC_RANGE_MS, self.sync_changed, VOICE,
                                px(300), s, origin=0, step=5)
        self.sync_scale.setAccessibleName("싱크")
        sync.addWidget(self.sync_scale, 1)
        after = QLabel("뒤로")
        polish(after, tone="quiet", kind="small")
        sync.addWidget(after)
        self.sync_text = QLabel("")
        self.sync_text.setFont(theme.font(13 * s, "medium", tabular=True))
        self.sync_text.setFixedWidth(px(64))
        self.sync_text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        sync.addWidget(self.sync_text)
        group.list.addWidget(sync_row)
        group.rows.append(sync_row)
        outer.addWidget(group)
        # Set the faders once every widget their commands touch exists.
        for key, _, _ in TRACKS:
            self.volume_scales[key].set(round(getattr(self.mix.settings, key) * 100))
        self.sync_scale.set(round(self.mix.settings.sync_ms))
        self.ready = True
        outer.addSpacing(px(8))
        hint = QLabel("파형 클릭: 그 위치부터 재생,   Space: 재생과 일시정지,   "
                      "슬라이더 더블클릭: 기본값,   목소리가 늦게 들리면 싱크를 앞으로")
        polish(hint, tone="quiet", kind="small")
        hint.setContentsMargins(px(14), 0, px(14), 0)
        hint.setWordWrap(True)
        outer.addWidget(hint)

        self.paint_buttons()
        self.tick_timer = QTimer(window)
        self.tick_timer.setInterval(TICK_MS)
        self.tick_timer.timeout.connect(self.tick)
        self.show_time()
        window.show()
        window.raise_()
        window.activateWindow()

    # ---- settings -----------------------------------------------------------------
    def schedule_save(self):
        if not self.ready:
            return
        self.save_timer.start(SAVE_DELAY_MS)

    def save(self):
        self.save_timer.stop()
        try:
            self.mix.save()
        except OSError:
            self.status.setText("설정을 저장하지 못했습니다")

    def volume_changed(self, key, value):
        percent = int(float(value))
        setattr(self.mix.settings, key, percent / 100)
        self.volume_texts[key].setText(f"{percent}%")
        self.refresh_tracks()
        self.schedule_save()

    def toggle_flag(self, key, flag):
        name = f"{key}_{flag}"
        setattr(self.mix.settings, name, not getattr(self.mix.settings, name))
        self.paint_buttons()
        self.refresh_tracks()
        if flag == "mute":
            self.schedule_save()

    def sync_changed(self, value):
        ms = int(float(value))
        self.mix.settings.sync_ms = float(ms)
        self.sync_text.setText(f"{ms:+d} ms")
        for key, _, _ in TRACKS:
            self.draw(key)
        self.schedule_save()

    def paint_buttons(self):
        """Mute lights paper (the line is out of service); solo lights the track's own line."""
        settings = self.mix.settings
        for key, _, _ in TRACKS:
            set_on(self.mute_buttons[key], getattr(settings, f"{key}_mute"), role="paper")
            set_on(self.solo_buttons[key], getattr(settings, f"{key}_solo"), role=ROLES[key])

    def refresh_tracks(self):
        """Redraw a track whose waveform flips between heard and silent."""
        for key, gain in zip(("voice", "mr"), self.mix.settings.gains(), strict=True):
            if self.audible.get(key) != bool(gain):
                self.draw(key)

    # ---- waveforms and playhead -----------------------------------------------------
    def draw(self, key):
        canvas = self.canvases[key]
        canvas._wave = None  # sync, mute or solo changed the displayed waveform
        gain = self.mix.settings.gains()[0 if key == "voice" else 1]
        self.audible[key] = bool(gain)
        if key in self.codes:
            self.codes[key].paint(bool(gain))
        canvas.update()

    def move_playhead(self):
        for canvas in self.canvases.values():
            canvas.update()

    def seek_click(self, canvas, x):
        width = canvas.width() or 1
        self.player.seek(min(max(x / width, 0.0), 1.0) * self.mix.length())
        self.move_playhead()
        self.show_time()

    def show_time(self):
        self.time.setText(f"{clock(self.player.position)} / {clock(self.mix.length())}")

    def tick(self):
        if self.player.ended():
            self.tick_timer.stop()
            self.play_button.set_playing(False)
        self.show_time()
        self.move_playhead()

    # ---- transport, export, close ----------------------------------------------------
    def toggle(self):
        if self.player.playing:
            self.player.pause()
            self.tick_timer.stop()
            self.tick()
            self.play_button.set_playing(False)
            return
        try:
            self.player.play()
        except Exception as exc:
            text, detail = explain(exc, "출력 장치 연결을 확인하고 다시 재생하세요.")
            messagebox.showerror("재생 실패", text, parent=self.window, detail=detail,
                                 action=output_action(self.choose_output))
            return
        self.play_button.set_playing(True)
        self.tick_timer.start()

    def export(self):
        chosen = filedialog.asksaveasfilename(
            parent=self.window, title="믹스 내보내기", initialdir=str(self.take.parent),
            initialfile=f"{self.take.stem}_mix.wav", defaultextension=".wav",
            filetypes=[("WAV 파일", "*.wav")])
        if not chosen:
            return
        destination = Path(chosen)
        if destination.resolve() in (self.take.resolve(), backing_track(self.take).resolve()):
            messagebox.showerror("내보내기", "원본 테이크나 MR 파일에는 덮어쓸 수 없습니다.\n"
                                 "다른 이름을 고르세요.", parent=self.window)
            return
        try:
            self.save()
            self.mix.export(destination)
        except (OSError, ValueError) as exc:
            text, detail = explain(exc, "저장할 폴더와 남은 공간을 확인하고 다시 내보내세요.")
            messagebox.showerror("내보내기 실패", text, parent=self.window, detail=detail)
            return
        self.status.setText(f"내보냄: {destination.name}")
        self.on_exported(destination)

    def focus(self):
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.player.pause()
        self.tick_timer.stop()
        self.save()
        self.window.close()
        self.window.deleteLater()
        self.on_closed()



