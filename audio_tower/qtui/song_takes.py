"""The studio's takes, a Mac list: newest first, grouped by day, one row per take (number,
time, length, what was done to it). Click a row or its 재생 button to play it (or to mix it,
when the MR was recorded with it); the trash button sends it to the Recycle Bin."""

from __future__ import annotations

import threading
import wave
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core.takes import companions, has_backing, scan_recordings, take_processing
from ..ui.dialogs import messagebox
from . import theme
from .dialogs import explain, output_action
from .kit import focus_ring, key_focus, key_text, pill, separator
from .mixer import MixerWindow
from .theme import CARD, CHROME, FAINT, QUIET, TEXT, VOICE, WHITE, polish, rgba

# The empty list: what lands here; the button under it starts the first take.
EMPTY = "아직 테이크가 없습니다.\n녹음하면 새 테이크가 여기 쌓입니다."
EMPTY_GAP = 14  # px between the empty list's words and its button
BADGES = {"tune": ("튠", VOICE), "mix": ("믹스", QUIET), "gate": ("게이트", QUIET)}
ROW = 40  # one take's row
# The list's columns, unscaled: number, time, length (the header names them).
CELLS = (("", 24, Qt.AlignmentFlag.AlignLeft), ("시각", 44, Qt.AlignmentFlag.AlignLeft),
         ("길이", 44, Qt.AlignmentFlag.AlignRight))
GAP = 12


class IconButton(QAbstractButton):
    """A borderless icon button of a take row (28 px): a drawn glyph, a soft grey hover, the
    keyboard's focus ring. Its text is its accessible name and is not drawn."""

    def __init__(self, scale, name, tip, parent=None):
        super().__init__(parent)
        self.s = scale
        self.setFixedSize(round(28 * scale), round(28 * scale))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setText(name)
        self.setToolTip(tip)
        self.setAccessibleName(name)

    def sizeHint(self):
        return QSize(round(28 * self.s), round(28 * self.s))

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def ink(self, hot) -> str:
        return TEXT if hot else (QUIET if self.isEnabled() else FAINT)

    def paintEvent(self, _event):
        s = self.s
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        hot = self.underMouse() and self.isEnabled()
        box = QRectF(self.rect())
        if hot:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 26))
            p.drawRoundedRect(box.adjusted(1, 1, -1, -1), 6 * s, 6 * s)
        if key_focus(self):
            focus_ring(p, box, 7 * s)
        p.setPen(QPen(QColor(self.ink(hot)), max(1.3, 1.4 * s), Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        self.glyph(p, box.center(), s)
        p.end()

    def glyph(self, p, c, s):
        raise NotImplementedError


class PlayButton(IconButton):
    """재생: a play triangle; while the take plays, a stop square in voice green (재생 중)."""

    def __init__(self, scale, parent=None):
        super().__init__(scale, "재생", "재생 (멈추기: Esc)", parent)
        self.playing = False

    def set_playing(self, playing):
        if playing != self.playing:
            self.playing = playing
            self.update()
        name = "재생 중" if playing else "재생"
        if self.text() != name:
            self.setText(name)
            self.setAccessibleName(name)
        tip = "다시 누르거나 Esc를 누르면 멈춥니다" if playing else "재생 (멈추기: Esc)"
        if self.toolTip() != tip:
            self.setToolTip(tip)

    def ink(self, hot) -> str:
        return VOICE if self.playing and self.isEnabled() else super().ink(hot)

    def glyph(self, p, c, s):
        if self.playing:
            p.drawRoundedRect(QRectF(c.x() - 4 * s, c.y() - 4 * s, 8 * s, 8 * s), 1.5 * s, 1.5 * s)
            return
        tri = QPainterPath(QPointF(c.x() - 3.2 * s, c.y() - 5.2 * s))
        tri.lineTo(c.x() + 5.2 * s, c.y())
        tri.lineTo(c.x() - 3.2 * s, c.y() + 5.2 * s)
        tri.closeSubpath()
        p.drawPath(tri)


class MixButton(IconButton):
    """믹스: three faders on their lines, for the take with its MR in the mix window."""

    def __init__(self, scale, parent=None):
        super().__init__(scale, "믹스", "MR과 함께 믹스 창에서 엽니다", parent)

    def glyph(self, p, c, s):
        p.setBrush(p.pen().color())
        for dy, knob in ((-4.5, 2.4), (0, -2.6), (4.5, 0.8)):
            y = c.y() + dy * s
            p.drawLine(QPointF(c.x() - 6 * s, y), QPointF(c.x() + 6 * s, y))
            p.drawEllipse(QPointF(c.x() + knob * s, y), 1.9 * s, 1.9 * s)


class TrashButton(IconButton):
    """A drawn trash can: send the take to the Recycle Bin."""

    def __init__(self, scale, parent=None):
        super().__init__(scale, "삭제", "휴지통으로 보내기", parent)

    def glyph(self, p, c, s):
        # The lid with its handle, then the can narrowing a little to a rounded foot.
        top = c.y() - 5.5 * s
        p.drawLine(QPointF(c.x() - 6 * s, top), QPointF(c.x() + 6 * s, top))
        handle = QPainterPath(QPointF(c.x() - 2.5 * s, top))
        handle.lineTo(c.x() - 2.5 * s, top - 1.8 * s)
        handle.lineTo(c.x() + 2.5 * s, top - 1.8 * s)
        handle.lineTo(c.x() + 2.5 * s, top)
        p.drawPath(handle)
        can = QPainterPath(QPointF(c.x() - 4.6 * s, top + 2 * s))
        can.lineTo(c.x() - 3.9 * s, c.y() + 5.2 * s)
        can.quadTo(c.x() - 3.8 * s, c.y() + 6.5 * s, c.x() - 2.6 * s, c.y() + 6.5 * s)
        can.lineTo(c.x() + 2.6 * s, c.y() + 6.5 * s)
        can.quadTo(c.x() + 3.8 * s, c.y() + 6.5 * s, c.x() + 3.9 * s, c.y() + 5.2 * s)
        can.lineTo(c.x() + 4.6 * s, top + 2 * s)
        p.drawPath(can)
        for dx in (-1.6, 1.6):
            p.drawLine(QPointF(c.x() + dx * s, top + 4 * s), QPointF(c.x() + dx * s, c.y() + 4 * s))


def _cell(row, text, width, color, s, weight="regular", align=Qt.AlignmentFlag.AlignLeft):
    label = QLabel(text)
    label.setFont(theme.font(13 * s, weight, tabular=True))
    label.setStyleSheet(f"color: {color};")
    label.setFixedWidth(round(width * s))
    label.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
    row.addWidget(label)
    return label


def badge(text, color, s) -> QLabel:
    """A small tinted tag in a role colour: MR (Chrome's blue), 튠 (voice green), 믹스."""
    tag = QLabel(text)
    tag.setFont(theme.font(11 * s, "semibold"))
    tint = rgba(color, .18) if color != QUIET else rgba(WHITE, .08)
    tag.setStyleSheet(f"color: {color}; background: {tint}; border-radius: {round(4 * s)}px;"
                      f" padding: 0 {round(6 * s)}px;")
    tag.setFixedHeight(round(18 * s))
    return tag


class TakeRow(QFrame):
    """One take on the list. A click anywhere on it plays the take, or opens a take with its
    MR in the mix window; its buttons do each on their own."""

    def __init__(self, takes, record, number, newest, scale):
        super().__init__()
        self.takes, self.record = takes, record
        s = scale
        playing = record.path == takes.playing
        self.newest = newest
        self.setObjectName("TakeRow")
        self.setFixedHeight(round(ROW * s))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(round(10 * s), 0, round(4 * s), 0)
        row.setSpacing(round(GAP * s))
        when = datetime.fromtimestamp(record.modified)
        seconds = int(record.seconds)
        bright = playing or newest
        (_, number_w, _), (_, time_w, _), (_, length_w, right) = CELLS
        self.number = _cell(row, f"{number:02d}", number_w, TEXT if bright else QUIET, s)
        _cell(row, f"{when:%H:%M}", time_w, TEXT, s, "medium")
        _cell(row, f"{seconds // 60:02d}:{seconds % 60:02d}", length_w, QUIET, s, align=right)
        row.addSpacing(round(2 * s))
        # "gate": a take processed by the removed noise gate (its record still says so).
        backing, effect = takes.details[record.path]
        tags = [("MR", CHROME)] if backing else []
        processing = BADGES.get(effect)
        if processing:
            tags.append(processing)
        for text, color in tags:
            row.addWidget(badge(text, color, s))
        row.addStretch(1)
        # The actions in fixed 28 px columns, so nothing moves from row to row or as a take
        # plays: 믹스 (a take with its MR, when there is a sound card for the mix window;
        # otherwise an empty slot of its width), then 재생 on every take, then the trash.
        about = f"{when:%m월 %d일 %H:%M} 테이크"
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(0)
        self.mix = None
        if takes.audio is not None and backing:
            self.mix = MixButton(s)
            self.mix.setAccessibleDescription(about)
            self.mix.clicked.connect(lambda: takes.mix(record))
            actions.addWidget(self.mix)
        else:
            actions.addSpacing(round(28 * s))
        self.play = PlayButton(s)
        self.play.setAccessibleDescription(about)
        self.play.clicked.connect(lambda: takes.play(record))
        actions.addWidget(self.play)
        self.delete = TrashButton(s)
        self.delete.setAccessibleDescription(about)
        self.delete.clicked.connect(lambda: takes.delete(record.path))
        actions.addWidget(self.delete)
        row.addLayout(actions)
        self.set_playing(playing)

    def set_playing(self, playing):
        """The take that plays is tinted in voice green, as its 재생 button's stop square."""
        background = rgba(VOICE, .12) if playing else "transparent"
        hover = rgba(VOICE, .16) if playing else rgba(WHITE, .05)
        radius = round(7 * self.takes.scale)
        self.setStyleSheet(
            f"QFrame#TakeRow {{ background: {background}; border-radius: {radius}px; }}"
            f"QFrame#TakeRow:enabled:hover {{ background: {hover}; }}")
        self.number.setStyleSheet(f"color: {TEXT if playing or self.newest else QUIET};")
        self.play.set_playing(playing)

    def mousePressEvent(self, event):
        event.accept()  # the release comes back here, not to the list behind

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
                event.position().toPoint()):
            self.takes.toggle(self.record)


class SongTakes:
    """Newest-first list of takes on a card: click to play or mix, the trash to send a take to
    the Recycle Bin, 재생 음량 at the foot."""

    def __init__(self, desktop, scale=1.0, parent=None):
        self.desktop = desktop
        s = self.scale = scale
        px = lambda n: round(n * s)  # noqa: E731
        self.frame = QFrame(parent)
        self.frame.setObjectName("Card")
        self.frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.records = []
        self.details = {}
        self.row_widgets: list[TakeRow] = []
        self.folder = None
        self._worker = None
        self._cancel = threading.Event()
        self._result = None
        self._closed = False
        self.idle = True
        self.playing = None
        self.play_timer = None
        self.on_deleted = lambda path: None
        self.audio = None  # the sound card for the mixer (set by the app)
        self.mixer = None  # the open MixerWindow
        # Opens where the Windows output is picked (set by the app; None off Windows): takes
        # and mixes play through it, so a failed playback offers it beside 확인.
        self.choose_output = None
        outer = QVBoxLayout(self.frame)
        outer.setContentsMargins(px(14), px(12), px(14), px(14))
        outer.setSpacing(0)
        # The count and 폴더 go on the 테이크 header over the card (the studio places them,
        # as its other blocks' headers).
        self.count = QLabel("")
        polish(self.count, tone="quiet", kind="small")
        self.folder_button = pill("폴더")
        self.folder_button.setToolTip(key_text("테이크 폴더 열기 (Ctrl+O)"))
        # The list's column names, a Mac table's header: over the list only while it shows.
        self.columns = QWidget()
        names = QHBoxLayout(self.columns)
        names.setContentsMargins(px(10), 0, px(4), px(4))
        names.setSpacing(px(GAP))
        for text, width, align in CELLS:
            label = QLabel(text)
            polish(label, kind="section")
            label.setFixedWidth(px(width))
            label.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
            names.addWidget(label)
        names.addStretch(1)
        outer.addWidget(self.columns)
        self.columns_rule = separator()  # under the column names, shown and hidden with them
        outer.addWidget(self.columns_rule)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.rows = QWidget()
        self.rows.setObjectName("TakeRows")
        self.rows.setStyleSheet(f"QWidget#TakeRows {{ background: {CARD}; }}")
        self.rows_layout = QVBoxLayout(self.rows)
        self.rows_layout.setContentsMargins(0, px(4), px(4), 0)
        self.rows_layout.setSpacing(px(1))
        self.scroll.setWidget(self.rows)
        self.scroll.verticalScrollBar().valueChanged.connect(self._scroll)
        # Scoped to the viewport itself: a bare rule would reach every label in the rows and
        # paint CARD over a playing (or hovered) row's tint, between its cells.
        self.scroll.viewport().setObjectName("TakeViewport")
        self.scroll.viewport().setStyleSheet(f"QWidget#TakeViewport {{ background: {CARD}; }}")
        outer.addWidget(self.scroll, 1)
        # The empty list, in the list's place: what will be here and the way to the first
        # take, centred. Built once and kept: the studio's record action holds its button.
        self.empty = QWidget()
        empty_layout = QVBoxLayout(self.empty)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_layout.setSpacing(0)
        empty_layout.addStretch(1)
        self.empty_text = QLabel(EMPTY)
        polish(self.empty_text, tone="quiet")
        self.empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_text)
        empty_layout.addSpacing(px(EMPTY_GAP))
        self.record_pill = pill("녹음 시작")
        self.record_pill.setToolTip(key_text("녹음 시작 (Ctrl+R)"))
        empty_layout.addWidget(self.record_pill, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch(1)
        self.empty.hide()
        outer.addWidget(self.empty, 1)
        outer.addWidget(separator())
        outer.addSpacing(px(10))
        foot = QHBoxLayout()
        foot.setContentsMargins(px(4), 0, px(4), 0)
        foot.setSpacing(px(12))
        label = QLabel("재생 음량")
        polish(label, tone="quiet")
        foot.addWidget(label)
        self.volume_scale = QSlider(Qt.Orientation.Horizontal)
        self.volume_scale.setRange(0, 100)
        self.volume_scale.setValue(100)
        self.volume_scale.setPageStep(10)
        self.volume_scale.setAccessibleName("재생 음량")
        self.volume_scale.setCursor(Qt.CursorShape.PointingHandCursor)
        self.volume_scale.valueChanged.connect(self.volume_changed)
        foot.addWidget(self.volume_scale, 1)
        self.volume_text = QLabel("100%")
        self.volume_text.setFont(theme.font(13 * s, "medium", tabular=True))
        self.volume_text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.volume_text.setFixedWidth(px(44))
        foot.addWidget(self.volume_text)
        outer.addLayout(foot)
        self.volume_changed(100)
        self.render()

    def volume_changed(self, value):
        percent = int(float(value))
        self.volume_text.setText(f"{percent}%")
        try:
            self.desktop.set_playback_volume(percent / 100)
        except OSError:
            self.volume_text.setText("—")

    def load(self, folder):
        self.folder = folder
        self.refresh()

    def refresh(self):
        if self.folder is None or self._closed:
            return
        if self._worker is not None:
            # Coalesce changes into one fresh scan after the previous reader exits.
            self._cancel.set()
            return
        self._cancel.clear()
        self._worker = threading.Thread(target=self._scan, args=(self.folder,),
                                        name="Take library", daemon=True)
        self._worker.start()

    def _scan(self, folder):
        try:
            records = scan_recordings(folder, cancel=self._cancel)
            details = {}
            for record in records:
                if self._cancel.is_set():
                    return
                path = record.path
                details[path] = has_backing(path), take_processing(path)
            self._result = records, details
        except OSError:
            self._result = [], {}

    def poll(self):
        if self._closed or self._worker is None or self._worker.is_alive():
            return
        self._worker = None
        result, self._result = self._result, None
        if self._cancel.is_set():
            self.refresh()
        elif result is not None:
            self.records, self.details = result
            self.render()

    def close(self):
        self._closed = True
        self._cancel.set()
        self._cancel_timer()
        if self._worker is not None:
            self._worker.join(timeout=.5)  # don't hang the UI on an unavailable drive

    def set_idle(self, idle):
        if idle != self.idle:
            self.idle = idle
            self.rows.setEnabled(idle)

    def _clear(self):
        while self.rows_layout.count():
            item = self.rows_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self.row_widgets = []

    def render(self):
        self._clear()
        total = len(self.records)
        self.count.setText(f"{total}개의 테이크" if total else "")
        # Centred where the list goes, the column names over the list only.
        self.empty.setVisible(not total)
        self.scroll.setVisible(bool(total))
        self.columns.setVisible(bool(total))
        self.columns_rule.setVisible(bool(total))
        if not total:
            return
        self.scroll.verticalScrollBar().setValue(0)
        self._append_rows()

    def _scroll(self, value):
        bar = self.scroll.verticalScrollBar()
        if value > 0 and bar.maximum() - value < round(200 * self.scale):
            self._append_rows()

    def _append_rows(self):
        start, total = len(self.row_widgets), len(self.records)
        if start >= total:
            return
        s = self.scale
        day = None
        if start:
            self.rows_layout.takeAt(self.rows_layout.count() - 1)  # trailing stretch
            day = datetime.fromtimestamp(self.records[start - 1].modified).date()
        batch = max(24, self.scroll.viewport().height() // round(ROW * s) + 6)
        for position in range(start, min(total, start + batch)):
            record = self.records[position]
            when = datetime.fromtimestamp(record.modified)
            if when.date() != day:
                day = when.date()
                heading = QLabel(f"{when:%m월 %d일}")
                heading.setFont(theme.font(12 * s, "semibold"))
                heading.setStyleSheet(f"color: {QUIET};")
                heading.setContentsMargins(round(10 * s), round(12 * s) if position else round(4 * s),
                                           0, round(4 * s))
                self.rows_layout.addWidget(heading)
            row = TakeRow(self, record, total - position, position == 0, s)
            self.rows_layout.addWidget(row)
            self.row_widgets.append(row)
        self.rows_layout.addStretch(1)

    def toggle(self, record):
        """A click on a row: a take with its MR opens in the mix window, any other plays."""
        if not self.idle:
            return
        if self.audio is not None and has_backing(record.path):
            self.open_mixer(record.path)
            return
        self.play(record)

    def mix(self, record):
        """The row's 믹스: the take with its MR in the mix window."""
        if self.idle:
            self.open_mixer(record.path)

    def play(self, record):
        """The row's 재생: the take's own file, with or without an MR; again, it stops."""
        if not self.idle:
            return
        if self.playing == record.path:
            self.stop()
            return
        try:
            if not record.path.is_file():
                raise OSError("파일이 이동되었거나 삭제되었습니다.")
            self.desktop.play_file(record.path)
        except (OSError, RuntimeError) as exc:
            text, detail = explain(exc, "출력 장치를 확인하고 다시 재생하세요.")
            messagebox.showerror("재생 실패", text, parent=self.frame, detail=detail,
                                 action=output_action(self.choose_output))
            return
        self._set_playing(record.path)
        self._cancel_timer()
        # winsound has no end event; clear the highlight when the take should be over.
        self.play_timer = QTimer(self.frame)
        self.play_timer.setSingleShot(True)
        self.play_timer.timeout.connect(self._ended)
        self.play_timer.start(int(record.seconds * 1000) + 300)

    def _set_playing(self, path):
        previous, self.playing = self.playing, path
        for row in self.row_widgets:
            if row.record.path in (previous, path):
                row.set_playing(row.record.path == path)

    def _cancel_timer(self):
        if self.play_timer is not None:
            self.play_timer.stop()
            self.play_timer.deleteLater()
            self.play_timer = None

    def open_mixer(self, path):
        if self.mixer is not None and self.mixer.take == path:
            self.mixer.focus()
            return
        self.close_mixer()
        if self.playing is not None:
            self.stop()
        try:
            mixer = MixerWindow(self.frame.window(), path, self.audio, self.scale)
        except (OSError, ValueError, EOFError, wave.Error) as exc:
            text, detail = explain(exc, "테이크와 MR 파일이 그대로 있는지 확인하세요.")
            messagebox.showerror("믹스 열기 실패", text, parent=self.frame, detail=detail)
            return
        mixer.choose_output = self.choose_output
        mixer.on_exported = lambda exported: self.refresh()
        mixer.on_closed = lambda: setattr(self, "mixer", None)
        self.mixer = mixer

    def close_mixer(self):
        if self.mixer is not None:
            self.mixer.close()

    def _ended(self):
        if self.play_timer is not None:
            self.play_timer.deleteLater()
        self.play_timer = None
        self._set_playing(None)

    def stop(self):
        self.desktop.stop_playback()
        self._cancel_timer()
        self._set_playing(None)

    def delete(self, path):
        if not self.idle:
            return
        if not messagebox.askyesno("테이크 삭제", f"이 테이크를 휴지통으로 보내시겠습니까?\n\n{path.name}",
                                   parent=self.frame, icon="warning", default="no",
                                   yes="휴지통으로 보내기", no="취소"):
            return
        try:
            if self.playing == path:
                self.stop()
            if self.mixer is not None and self.mixer.take == path:
                self.close_mixer()
            extras = companions(path)  # the untuned original, the MR and their records
            self.desktop.recycle_file(path)
            for extra in extras:
                self.desktop.recycle_file(extra)
        except (OSError, RuntimeError) as exc:
            text, detail = explain(exc, "이 파일을 쓰는 앱을 닫고 다시 시도하세요.")
            messagebox.showerror("삭제 실패", text, parent=self.frame, detail=detail)
            return
        self.records = [r for r in self.records if r.path != path]
        self.on_deleted(path)
        self.render()
        self.refresh()
