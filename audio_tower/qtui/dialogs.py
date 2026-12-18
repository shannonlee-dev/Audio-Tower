"""Notices and questions as Mac alerts: a rounded panel that drops in under the window's
toolbar, the app's icon (or the kind's symbol) at the left, the title and the message, the
buttons at the bottom right in macOS order: the default one, filled, always rightmost."""

from __future__ import annotations

import errno
import logging
import re
import wave

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .kit import Appear, pill
from .theme import polish

TONES = {"info": theme.CHROME, "warning": theme.AMBER, "error": theme.RED, "question": theme.TEXT}
LOG = logging.getLogger("audio_tower")

# Windows Core Audio results the app meets, in words (Windows SDK audioclient.h, winerror.h).
HRESULTS = {
    "88890004": "장치가 분리되었거나 꺼졌습니다.",
    "80070490": "Windows에서 장치를 찾을 수 없습니다.",
    "80070005": "Windows가 이 변경을 허용하지 않았습니다.",
}
_HANGUL = re.compile("[\uac00-\ud7a3]")


def explain(exc, action, log=True) -> tuple[str, str]:
    """An error in the user's words: (cause and what to do, the raw text for 자세히).

    The app's own errors are already written for the user and stay as they are; system and
    library errors get a plain cause, the caller's next step, and their raw text as detail."""
    raw = str(exc).strip() or type(exc).__name__
    if log:
        LOG.warning("%s: %s", type(exc).__name__, raw)
    code = re.search(r"0x([0-9A-Fa-f]{8})", raw)
    if isinstance(exc, FileNotFoundError):
        cause = "파일을 찾을 수 없습니다."
    elif isinstance(exc, PermissionError):
        cause = "파일에 접근할 권한이 없거나 다른 앱이 쓰고 있습니다."
    elif isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        cause = "디스크 공간이 부족합니다."
    elif isinstance(exc, (wave.Error, EOFError)):
        cause = "WAV 파일이 손상되었거나 지원하지 않는 형식입니다."
    elif type(exc).__name__ == "PortAudioError":
        cause = "오디오 장치를 열지 못했습니다."
    elif raw.startswith("Windows Audio"):
        cause = HRESULTS.get(code.group(1).upper() if code else "", "Windows 오디오가 요청을 처리하지 못했습니다.")
    elif _HANGUL.search(raw) and not raw.startswith("["):
        # Written by the app ("Chrome 창을 먼저 열고 다시 켜세요."): its Korean lines are the
        # message; lines in the system's words (device lists, codes) are the detail.
        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        plain = [line for line in lines if _HANGUL.search(line)]
        return "\n".join(plain), "\n".join(line for line in lines if line not in plain)
    else:
        cause = "예상하지 못한 오류가 났습니다."
    return f"{cause}\n{action}", raw


def _host(parent):
    while parent is not None and not isinstance(parent, QWidget):
        parent = getattr(parent, "window", None) or getattr(parent, "root", None)
    return parent


SHADOW = 28   # the transparent margin the panel's shadow falls into
ICON = 48     # the alert's icon
TEXT_WIDTH = (300, 420)  # the message column, narrowest and widest


class Sheet(QDialog):
    """A modal alert in a rounded panel with a soft shadow, placed as a Mac sheet: centred
    across the window it belongs to, just under its toolbar, where it fades in as it drops
    the last few px into place (kit.Appear). Esc closes it with no answer; Enter presses the
    default button, which sits rightmost whatever order the buttons were added in."""

    def __init__(self, parent, title, message, kind, detail="", rows=()):
        host = _host(parent)
        super().__init__(host)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(title)
        self.setAccessibleName(title)
        self.setAccessibleDescription(message)
        self.setModal(True)
        self.setObjectName("Sheet")
        self.answer = None
        self.buttons: list = []  # left to right as shown
        self.primary = None
        self.appear = Appear(self, drop=8)
        frame = QVBoxLayout(self)
        frame.setContentsMargins(SHADOW, SHADOW // 2, SHADOW, SHADOW)
        self.panel = panel = QFrame()
        panel.setObjectName("AlertPanel")
        panel.setStyleSheet(
            f"QFrame#AlertPanel {{ background: {theme.mix(theme.CARD, theme.WHITE, .03)};"
            f" border: 1px solid {theme.rgba(theme.WHITE, .12)}; border-radius: 12px; }}")
        shadow = QGraphicsDropShadowEffect(panel)
        shadow.setBlurRadius(42)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(0, 0, 0, 150))
        panel.setGraphicsEffect(shadow)
        frame.addWidget(panel)

        outer = QVBoxLayout(panel)
        outer.setContentsMargins(20, 20, 20, 16)
        outer.setSpacing(0)
        top = QHBoxLayout()
        top.setSpacing(16)
        top.addWidget(Symbol(kind), 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(0)
        heading = QLabel(title)
        heading.setFont(theme.font(15, "semibold"))
        heading.setStyleSheet(f"color: {theme.WHITE};")
        heading.setWordWrap(True)
        words.addWidget(heading)
        words.addSpacing(6)
        if rows:
            words.addSpacing(6)
            words.addLayout(key_grid(rows))
            words.addSpacing(14)
        body = QLabel(message)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setMinimumWidth(TEXT_WIDTH[0])
        body.setMaximumWidth(TEXT_WIDTH[1])
        words.addWidget(body)
        self.detail = None
        if detail:
            # The system's own words, for a report: kept out of the way until asked for.
            words.addSpacing(10)
            self.detail = QLabel(detail)
            self.detail.setWordWrap(True)
            self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.detail.setMaximumWidth(TEXT_WIDTH[1])
            self.detail.setFont(theme.font(12, "regular", tabular=True))
            polish(self.detail, tone="quiet")
            self.detail.hide()
            words.addWidget(self.detail)
        top.addLayout(words, 1)
        outer.addLayout(top)
        outer.addSpacing(20)
        self.row = QHBoxLayout()
        self.row.setSpacing(8)
        if detail:
            self.more = pill("자세히", self._toggle_detail)
            self.more.setToolTip("오류의 원래 문구를 보여 줍니다")
            self.row.addWidget(self.more)
        self.row.addStretch(1)
        outer.addLayout(self.row)

    def _toggle_detail(self):
        shown = not self.detail.isVisible()
        self.detail.setVisible(shown)
        self.more.setText("간단히" if shown else "자세히")
        self.adjustSize()
        self._place()

    def add(self, text, answer, primary=False, danger=False):
        """A button; the primary one is the default (filled, Enter presses it) and is placed
        rightmost, as macOS orders an alert's buttons: the others keep their order to its
        left, and Tab walks them left to right. danger: a destructive action, in red."""
        button = pill(text, lambda: self._done(answer), role="paper", on=primary,
                      **({"danger": True} if danger else {}))
        button.setMinimumWidth(76)
        if primary:
            self.primary = button
            self.buttons.append(button)
        elif self.primary is not None:
            self.buttons.insert(self.buttons.index(self.primary), button)
        else:
            self.buttons.append(button)
        self.row.insertWidget(self.row.count() - len(self.buttons) + 1 +
                              self.buttons.index(button), button)
        for before, after in zip(self.buttons, self.buttons[1:], strict=False):
            QWidget.setTabOrder(before, after)
        if primary:
            button.setDefault(True)
            button.setFocus()
        return button

    def _done(self, answer):
        self.answer = answer
        self.accept()

    def showEvent(self, event):
        super().showEvent(event)
        self.adjustSize()
        self.appear.open(self._spot())

    def _place(self):
        spot = self._spot()
        if spot is not None:
            self.appear.place(spot)

    def _spot(self):
        """Centred across the window it belongs to, its top just under that window's
        toolbar (a window without one: a little under its top); on screen either way."""
        host = self.parentWidget().window() if self.parentWidget() else None
        if host is not None and host.isVisible():
            bar = host.findChild(QWidget, "Toolbar")
            below = bar.mapToGlobal(QPoint(0, bar.height())).y() if bar else \
                host.mapToGlobal(QPoint(0, 0)).y() + 24
            left = host.mapToGlobal(QPoint(0, 0)).x() + (host.width() - self.width()) // 2
            top = below - SHADOW // 2 + 8
        else:
            screen = QApplication.primaryScreen()
            area = screen.availableGeometry() if screen else None
            if area is None:
                return None
            left = area.left() + (area.width() - self.width()) // 2
            top = area.top() + (area.height() - self.height()) // 3
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            left = max(area.left(), min(left, area.right() - self.width()))
            top = max(area.top(), min(top, area.bottom() - self.height()))
        return QPoint(left, top)


class Symbol(QWidget):
    """An alert's icon: the app's own for a notice or a question, as macOS shows it; a
    yellow triangle for a warning and a red circle for an error, each with its exclamation
    mark in ink."""

    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.setFixedSize(ICON, ICON)
        self.setAccessibleName({"warning": "경고", "error": "오류"}.get(kind, "알림"))
        path = theme.asset("audio-tower.ico")
        self.app = QIcon(str(path)) if path.exists() else QIcon()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.kind not in ("warning", "error"):
            self.app.paint(p, self.rect())
            p.end()
            return
        k = ICON / 28
        p.scale(k, k)
        color = QColor(TONES[self.kind])
        if self.kind == "warning":
            shape = QPainterPath(QPointF(14, 3))
            shape.lineTo(26, 24.5)
            shape.lineTo(2, 24.5)
            shape.closeSubpath()
            p.setPen(QPen(color, 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            p.setBrush(color)
            p.drawPath(shape)
            mark_top, dot = 10.0, 20.6
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(QRectF(1, 1, 26, 26))
            mark_top, dot = 7.5, 19.8
        p.setPen(QPen(QColor(theme.INK), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(14, mark_top), QPointF(14, dot - 4.2))
        p.drawPoint(QPointF(14, dot))
        p.end()


def key_grid(rows):
    """Groups of (key, action) as two aligned columns: the keys in semibold paper, the actions
    beside them; a gap between groups."""
    grid = QGridLayout()
    grid.setHorizontalSpacing(20)
    grid.setVerticalSpacing(6)
    grid.setColumnStretch(1, 1)
    line = 0
    for index, group in enumerate(rows):
        if index:
            grid.setRowMinimumHeight(line, 8)
            line += 1
        for key, action in group:
            name = QLabel(key)
            name.setFont(theme.font(13, "semibold", tabular=True))
            grid.addWidget(name, line, 0, Qt.AlignmentFlag.AlignTop)
            what = QLabel(action)  # one line each: the sheet widens to the longest
            polish(what, tone="quiet")
            grid.addWidget(what, line, 1, Qt.AlignmentFlag.AlignTop)
            line += 1
    return grid


def notice(parent, title, message, kind="info", detail="", rows=()):
    sheet = Sheet(parent, title, message, kind, detail, rows)
    sheet.add("확인", "ok", primary=True)
    sheet.exec()
    return "ok"


def ask(parent, title, message, cancel=False, kind="question", default="yes", yes="예",
        no="아니요"):
    """Yes/No (and Cancel): True, False, or None for Cancel and the window's close box.
    yes and no name the two answers by their action, as a Mac alert does (휴지통으로 보내기,
    취소). default "no" makes the no answer the default button (a question that deletes
    something): it takes the rightmost place, the yes answer, then destructive and in red,
    moving to its left. kind "warning" shows the yellow triangle."""
    sheet = Sheet(parent, title, message, kind)
    if cancel:
        sheet.add("취소", None)
    safe = default == "no"
    sheet.add(no, False, primary=safe)
    sheet.add(yes, True, primary=not safe, danger=safe)
    sheet.exec()
    return sheet.answer if (sheet.answer is not None or cancel) else False
