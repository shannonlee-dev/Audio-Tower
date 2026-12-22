"""Notices and questions as Mac alerts: a rounded panel that drops in under the window's
toolbar, the app's icon (or the kind's symbol) at the left, the title and the message, the
buttons at the bottom right in macOS order: the default one, filled, always rightmost."""

from __future__ import annotations

from ..words import say
import errno
import logging
import re
import wave

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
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
from .kit import Appear, focus_ring, key_focus, pill
from .theme import polish

TONES = {"info": theme.CHROME, "warning": theme.AMBER, "error": theme.RED, "question": theme.TEXT}
LOG = logging.getLogger("audio_tower")

# Windows Core Audio results the app meets, in words (Windows SDK audioclient.h, winerror.h).
HRESULTS = {
    "88890004": "장치가 분리되었거나 꺼졌습니다.",
    "80070490": say("Windows에서 장치를 찾을 수 없습니다."),
    "80070005": say("Windows가 이 변경을 허용하지 않았습니다."),
}
_HANGUL = re.compile("[\uac00-\ud7a3]")


def explain(exc, action, log=True) -> tuple[str, str]:
    """An error in the user's words: (cause and what to do, the raw text for 자세히 보기).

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
    elif raw.startswith(say("Windows Audio")):
        cause = HRESULTS.get(code.group(1).upper() if code else "", say("Windows 오디오가 요청을 처리하지 못했습니다."))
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
# The sheet's detail toggle: it shows, then hides, the system's own words for an error.
MORE, LESS = "자세히 보기", "간단히 보기"


class Sheet(QDialog):
    """A modal alert in a rounded panel with a soft shadow, placed as a Mac sheet: centred
    across the window it belongs to, just under its toolbar, where it fades in as it drops
    the last few px into place (kit.Appear). Esc closes it with no answer; Enter presses the
    default button, which sits rightmost whatever order the buttons were added in.

    The app's one sheet: a setting's sheet (a device's volume, a scene's name) is the same
    panel with no symbol (kind None), its controls laid out in words under the message."""

    def __init__(self, parent, title, message, kind, detail="", rows=(), guides=(), about=()):
        """guides: (situation, what to check, the view it opens, action) rows that answer a
        moment ("Discord가 내 목소리를 못 들어요"): a click closes the sheet and runs the
        action (chosen). about: (word, meaning) rows under them. With guides the sheet has
        two columns: the guides and about at the left, rows (the keys) at the right."""
        host = _host(parent)
        self.chosen = None
        self.keyed = False  # the guide was chosen from the keyboard
        super().__init__(host)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(title)
        self.setAccessibleName(title)
        self.setAccessibleDescription(message)
        self.setModal(True)
        self.setObjectName("Sheet")
        self.answer = None
        self.placed: list = []  # the buttons, left to right as shown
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
        if kind is not None:
            top.addWidget(Symbol(kind), 0, Qt.AlignmentFlag.AlignTop)
        words = self.words = QVBoxLayout()
        words.setSpacing(0)
        heading = QLabel(title)
        heading.setFont(theme.font(15, "semibold"))
        heading.setStyleSheet(f"color: {theme.WHITE};")
        heading.setWordWrap(True)
        words.addWidget(heading)
        words.addSpacing(6)
        if guides:
            words.addSpacing(10)
            columns = QHBoxLayout()
            columns.setSpacing(36)
            column = QWidget()
            column.setFixedWidth(GuideRow.WIDTH + 2)  # the list's width: about wraps under it
            left = QVBoxLayout(column)
            left.setContentsMargins(0, 0, 0, 0)
            left.setSpacing(0)
            left.addWidget(_caption("이럴 때"))
            left.addSpacing(8)
            left.addWidget(GuideList(guides, self._guide))
            if about:
                left.addSpacing(18)
                left.addLayout(key_grid([about], wrap=True))
            left.addStretch(1)
            columns.addWidget(column)
            right = QVBoxLayout()
            right.setSpacing(0)
            right.addWidget(_caption("단축키"))
            right.addSpacing(8)
            right.addLayout(key_grid(rows))
            right.addSpacing(14)
            columns.addLayout(right)
            words.addLayout(columns)
        elif rows:
            words.addSpacing(6)
            words.addLayout(key_grid(rows))
            words.addSpacing(14)
        body = QLabel(message)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setMinimumWidth(TEXT_WIDTH[0])
        body.setMaximumWidth(TEXT_WIDTH[1])
        if guides:
            # What the message says is about the keys: it closes their column.
            body.setMaximumWidth(16777215)
            right.addWidget(body)
            right.addStretch(1)
        else:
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
            self.more = pill(MORE, self._toggle_detail)
            self.more.setToolTip("오류의 원래 문구를 보여 줍니다")
            # One width for both labels, so the row does not shift when it is pressed.
            self.more.ensurePolished()
            widths = []
            for words in (LESS, MORE):
                self.more.setText(words)
                widths.append(self.more.sizeHint().width())
            self.more.setFixedWidth(max(widths))
            self.row.addWidget(self.more)
        self.row.addStretch(1)
        outer.addLayout(self.row)

    def _toggle_detail(self):
        shown = not self.detail.isVisible()
        self.detail.setVisible(shown)
        self.more.setText(LESS if shown else MORE)
        self.adjustSize()
        self._place()

    def add(self, text, answer, primary=False, danger=False, action=None):
        """A button; the primary one is the default (filled, Enter presses it) and is placed
        rightmost, as macOS orders an alert's buttons: the others keep their order to its
        left, and Tab walks them left to right. danger: a destructive action, in red.
        action: run in place of closing with answer (a setting's sheet closes itself)."""
        button = pill(text, action or (lambda: self._done(answer)), role="paper", on=primary,
                      **({"danger": True} if danger else {}))
        button.setMinimumWidth(76)
        if primary:
            self.primary = button
            self.placed.append(button)
        elif self.primary is not None:
            self.placed.insert(self.placed.index(self.primary), button)
        else:
            self.placed.append(button)
        self.row.insertWidget(self.row.count() - len(self.placed) + 1 +
                              self.placed.index(button), button)
        for before, after in zip(self.placed, self.placed[1:], strict=False):
            QWidget.setTabOrder(before, after)
        if primary:
            button.setDefault(True)
            button.setFocus()
        return button

    @property
    def buttons(self) -> list:
        """The buttons, left to right as shown (a setting's sheet adds them with buttons())."""
        return self.placed

    def _done(self, answer):
        self.answer = answer
        self.accept()

    def _guide(self, action, keyed=False):
        """A guide row chosen: the sheet closes, then its action runs (see notice)."""
        self.chosen, self.keyed = action, keyed
        self._done("guide")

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
            # The panel ends inside the window (8 px over its bottom) when the window is tall
            # enough: a tall sheet (the F1 sheet on a short window) rises over the toolbar
            # rather than run past the window's foot. The panel's top stays in the window.
            foot = host.mapToGlobal(QPoint(0, host.height())).y() - 8
            head = host.mapToGlobal(QPoint(0, 0)).y() + 8
            top = max(head - SHADOW // 2, min(top, foot - (self.height() - SHADOW)))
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


def _caption(text):
    """A column's name in the help sheet: 13 px semibold, as the section names on the pages."""
    label = QLabel(text)
    label.setFont(theme.font(13, "semibold"))
    label.setStyleSheet(f"color: {theme.WHITE};")
    return label


class GuideRow(QAbstractButton):
    """One moment in the help sheet as a grouped-list row: the situation in the owner's own
    words, under it what to check and where (the card or line), and at the right the view a
    click opens, with a chevron. The whole row is the button; Tab reaches it, Space and Enter
    press it."""

    WIDTH = 372
    PAD_X, PAD_Y = 14, 10
    PLACE_GAP = 16

    def __init__(self, situation, check, place, action, run, parent=None):
        super().__init__(parent)
        self.situation, self.check, self.place = situation, check, place
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAccessibleName(situation)
        self.setAccessibleDescription(f"{check} {place} 열기")
        self.setToolTip(f"{place} 열기")
        self.title_font = theme.font(13, "semibold")
        self.body_font, self.place_font = theme.font(13), theme.font(11, "medium")
        # From the keyboard (Space or Enter on a ringed row), the view it opens takes the
        # keyboard to what the row names.
        self.clicked.connect(lambda: run(action, key_focus(self)))
        self.setFixedWidth(self.WIDTH)
        self.setFixedHeight(self._layout()[-1])

    def _layout(self):
        """(title rect, body rect, place rect, height) at the row's width."""
        title, body = QFontMetrics(self.title_font), QFontMetrics(self.body_font)
        place_w = QFontMetrics(self.place_font).horizontalAdvance(self.place) + 14
        text_w = self.WIDTH - 2 * self.PAD_X - place_w - self.PLACE_GAP
        top = self.PAD_Y
        head = QRectF(self.PAD_X, top, text_w, title.lineSpacing())
        wrapped = body.boundingRect(0, 0, text_w, 1000, int(Qt.TextFlag.TextWordWrap), self.check)
        lines = QRectF(self.PAD_X, head.bottom() + 3, text_w, wrapped.height())
        place = QRectF(self.WIDTH - self.PAD_X - place_w, top, place_w, title.lineSpacing())
        return head, lines, place, round(lines.bottom() + self.PAD_Y)

    def sizeHint(self):
        return QSize(self.WIDTH, self.height())

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isDown() or self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.rgba(theme.WHITE, .1 if self.isDown() else .06)))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(4, 4, -4, -4), 6, 6)
        if key_focus(self):
            focus_ring(p, QRectF(self.rect()), 8)
        head, lines, place, _height = self._layout()
        p.setFont(self.title_font)
        p.setPen(QColor(theme.WHITE))
        p.drawText(head, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.situation)
        p.setFont(self.body_font)
        p.setPen(QColor(theme.QUIET))
        p.drawText(lines, int(Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap), self.check)
        # The view it opens, quiet, then a chevron: a row that goes somewhere.
        p.setFont(self.place_font)
        p.drawText(place.adjusted(0, 0, -14, 0),
                   int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), self.place)
        x, y = place.right() - 4, place.center().y()
        p.setPen(QPen(QColor(theme.QUIET), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        chevron = QPainterPath(QPointF(x - 3, y - 4))
        chevron.lineTo(x + 1, y)
        chevron.lineTo(x - 3, y + 4)
        p.drawPath(chevron)
        p.end()


class GuideList(QFrame):
    """The guide rows as one grouped list: a rounded group with hairlines between rows."""

    def __init__(self, guides, run):
        super().__init__()
        self.setObjectName("GuideList")
        self.setStyleSheet(
            f"QFrame#GuideList {{ background: {theme.rgba(theme.WHITE, .04)};"
            f" border: 1px solid {theme.rgba(theme.WHITE, .08)}; border-radius: 10px; }}")
        box = QVBoxLayout(self)
        box.setContentsMargins(1, 1, 1, 1)
        box.setSpacing(0)
        self.rows = []
        for index, (situation, check, place, action) in enumerate(guides):
            if index:
                rule = QFrame()
                rule.setFixedHeight(1)
                rule.setStyleSheet(f"background: {theme.LINE}; margin: 0 14px;")
                box.addWidget(rule)
            row = GuideRow(situation, check, place, action, run)
            box.addWidget(row)
            self.rows.append(row)


def key_grid(rows, wrap=False):
    """Groups of (key, action) as two aligned columns: the keys in semibold paper, the actions
    beside them; a gap between groups. A group with a title (KeyGroup) starts with it as a
    section label: 11 px semibold secondary. wrap: the actions wrap to the column's width (the
    help sheet's left column) instead of widening the sheet."""
    grid = QGridLayout()
    grid.setHorizontalSpacing(20)
    grid.setVerticalSpacing(5 if any(getattr(g, "title", "") for g in rows) else 6)
    grid.setColumnStretch(1, 1)
    line = 0
    for index, group in enumerate(rows):
        title = getattr(group, "title", "")
        if index:
            grid.setRowMinimumHeight(line, 10 if title else 8)
            line += 1
        if title:
            head = QLabel(title)
            head.setFont(theme.font(11, "semibold"))
            head.setStyleSheet(f"color: {theme.QUIET};")
            grid.addWidget(head, line, 0, 1, 2)
            line += 1
        for key, action in group:
            name = QLabel(key)
            name.setFont(theme.font(13, "semibold", tabular=True))
            grid.addWidget(name, line, 0, Qt.AlignmentFlag.AlignTop)
            what = QLabel(action)  # one line each: the sheet widens to the longest
            what.setWordWrap(wrap)
            polish(what, tone="quiet")
            grid.addWidget(what, line, 1, Qt.AlignmentFlag.AlignTop)
            line += 1
    return grid


def notice(parent, title, message, kind="info", detail="", rows=(), action=None, guides=(),
           about=()):
    """action: (label, callback), a way to fix what the alert says (출력 장치 고르기), placed
    left of 확인; chosen, the sheet closes and the callback runs. guides and about: as Sheet
    takes them; a guide chosen closes the sheet and then runs its action, with keyed=True
    when it was chosen from the keyboard."""
    sheet = Sheet(parent, title, message, kind, detail, rows, guides, about)
    if action is not None:
        sheet.add(action[0], "action")
    sheet.add("확인", "ok", primary=True)
    sheet.exec()
    if sheet.answer == "guide" and sheet.chosen is not None:
        sheet.chosen(**({"keyed": True} if sheet.keyed else {}))
        return "guide"
    if action is not None and sheet.answer == "action":
        action[1]()
        return "action"
    return "ok"


def output_action(choose):
    """출력 장치 고르기, offered by a failed playback: choose opens Windows' own output picker
    (takes and mixes play through the Windows output). None when there is no way to open it."""
    if choose is None:
        return None

    def run():
        try:
            choose()
        except OSError as exc:
            text, detail = explain(exc, say("Windows 설정 → 시스템 → 소리를 직접 여세요."))
            notice(None, say("Windows 소리 설정"), text, "warning", detail)

    return ("출력 장치 고르기", run)


def ask(parent, title, message, cancel=False, kind="question", default="yes", yes="예",
        no="아니요", rows=()):
    """Yes/No (and Cancel): True, False, or None for Cancel and the window's close box.
    yes and no name the two answers by their action, as a Mac alert does (휴지통으로 보내기,
    취소). default "no" makes the no answer the default button (a question that deletes
    something): it takes the rightmost place, the yes answer, then destructive and in red,
    moving to its left. kind "warning" shows the yellow triangle. rows: groups of (key,
    words) shown under the heading, as key_grid lays them out (what the answer changes)."""
    sheet = Sheet(parent, title, message, kind, rows=rows)
    if cancel:
        sheet.add("취소", None)
    safe = default == "no"
    sheet.add(no, False, primary=safe)
    sheet.add(yes, True, primary=not safe, danger=safe)
    sheet.exec()
    return sheet.answer if (sheet.answer is not None or cancel) else False
