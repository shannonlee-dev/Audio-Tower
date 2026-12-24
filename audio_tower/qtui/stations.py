"""Windows 장치: every Windows input and output as a Settings-style grouped list."""

from ..words import say
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QScrollArea, QToolTip, QWidget

from ..core.routes import device_label, device_title
from ..ui.routing import is_virtual_mic
from . import theme
from .kit import focus_ring, key_focus, paint_ring, peak_fraction
from .theme import CHROME, QUIET, RED, TEXT, VOICE

# The list came back empty: one quiet line under the Windows 장치 title says which list
# failed (this one, Windows' endpoints with their volume and mute) and ties it to the warning
# line over the cards, the page's one yellow instruction: the same F5 reads this list again
# too, so the page asks for one step, not two. The rest rides as the note's tooltip and
# accessible description: the cards' mic and output popups come from another list (so they
# may still name a device), and the fallback, by its button's own name (beside the title).
# The list itself stays empty.
NO_DEVICES = "음량 목록도 읽지 못했습니다. F5로 함께 새로고침하세요."
NO_DEVICES_WHY = (say("Windows 장치의 음량 목록을 읽지 못했습니다. 내 목소리의 마이크와 출력은 "
                  "따로 읽습니다. 새로고침해도 비어 있으면 Windows 소리 설정 열기를 누르세요."))

# What the keyboard does here, said to a screen reader while no row is chosen.
KEYS = say("위아래 화살표로 장치를 고르고 Enter 또는 Space를 누르면 Windows 음량과 음소거를 바꿉니다")


class Stations(QWidget):
    """Every Windows input and output as a row of a grouped list: a 14 px ring with its
    level, the name, its roles (기본, 통신) and its volume. Inputs and outputs are two groups
    side by side.

    From the keyboard: Tab reaches the list (while it has rows), Up and Down walk the rows in
    the order they are read (inputs, then outputs), Home and End jump to the first and last,
    and Enter or Space does what a click on that row does."""

    ROW = 44
    HEAD = 24  # a group's name above its list
    GAP = 16  # between the two groups
    INSET = 14

    def __init__(self, on_click):
        super().__init__()
        self.rows = []
        self._snapshot = None
        self.hits = []  # (rect, row)
        self.on_click = on_click
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.hover = None
        self.cursor = None  # the keyboard's row: (capture, name), stable across refreshes
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # TabFocus once there are rows
        self.setAccessibleDescription(KEYS)
        self.setFixedHeight(0)

    def row_at(self, point):
        return next((r for rect, r in self.hits if rect.contains(QPointF(point))), None)

    @staticmethod
    def tip(row):
        """The whole name, its state and what a click does (names are cut to the column)."""
        state = "음소거" if row.muted else ("" if row.percent is None else f"음량 {row.percent}%")
        text = device_label(row.name, device_title(row)) + f"\n{row.name}" + (f"\n{state}" if state else "")
        if row.percent is not None:
            text += say("\n누르면 Windows 음량과 음소거를 바꿉니다")
        return text

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            row = self.row_at(event.pos())
            if row is None:
                QToolTip.hideText()
                event.ignore()
                return True
            QToolTip.showText(event.globalPos(), self.tip(row), self)
            return True
        return super().event(event)

    # --- keyboard ------------------------------------------------------------------------
    @staticmethod
    def group(rows, capture):
        return sorted((d for d in rows if d.capture == capture),
                      key=lambda d: (not d.default, not d.comms, d.name))

    def ordered(self):
        """The rows in the order they are read: inputs, then outputs, defaults first."""
        return self.group(self.rows, True) + self.group(self.rows, False)

    @staticmethod
    def _key(row):
        # Windows' endpoint name, not the title: two of one model share a title.
        return row.capture, row.name

    def _cursor_index(self, rows):
        return next((i for i, r in enumerate(rows) if self._key(r) == self.cursor), None)

    def _show_cursor(self):
        """Say where the keyboard is: scroll the row into view, the tooltip for the eyes,
        the description for a reader."""
        rows = self.ordered()
        index = self._cursor_index(rows)
        if index is None:
            self.setAccessibleDescription(KEYS)
            return
        row = rows[index]
        tip = self.tip(row)
        self.setAccessibleDescription(tip.replace("\n", ", "))
        rect = next((rect for rect, r in self.hits if r is row), None)
        if rect is None:
            return
        scroll = self.parentWidget()
        while scroll is not None and not isinstance(scroll, QScrollArea):
            scroll = scroll.parentWidget()
        if scroll is not None and scroll.widget() is not None:
            centre = self.mapTo(scroll.widget(), rect.center().toPoint())
            scroll.ensureVisible(centre.x(), centre.y(), 0, int(rect.height() / 2) + 8)
        if self.isVisible():
            QToolTip.showText(self.mapToGlobal(QPoint(int(rect.left()), int(rect.bottom()))), tip, self)

    def _step(self, step):
        rows = self.ordered()
        if not rows:
            return
        index = self._cursor_index(rows)
        if index is None:
            index = 0 if step > 0 else len(rows) - 1
        else:
            index = (index + step) % len(rows)
        self.cursor = self._key(rows[index])
        self.update()
        self._show_cursor()

    def keyPressEvent(self, event):
        key = event.key()
        if event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            super().keyPressEvent(event)
            return
        if key == Qt.Key.Key_Down:
            self._step(1)
        elif key == Qt.Key.Key_Up:
            self._step(-1)
        elif key in (Qt.Key.Key_Home, Qt.Key.Key_End):
            self.cursor = None
            self._step(1 if key == Qt.Key.Key_Home else -1)
        elif key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            rows = self.ordered()
            index = self._cursor_index(rows)
            if index is not None:
                QToolTip.hideText()
                self.on_click(rows[index])
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if self._cursor_index(self.ordered()) is None:
            self.cursor = None
            self._step(1)
        elif key_focus(self):
            self._show_cursor()
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        QToolTip.hideText()
        self.update()

    def set_rows(self, rows):
        # The COM adapter updates rows in place. Snapshot displayed values and
        # identity so reconnecting an identical device also replaces click targets.
        snapshot = tuple((id(r), r.name, r.capture, r.default, r.comms, r.percent,
                          r.muted, r.level, device_title(r)) for r in rows)
        if snapshot == self._snapshot:
            return
        self._snapshot = snapshot
        self.rows = list(rows)
        # Empty, the list is no tab stop: there is nothing to reach.
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus if self.rows else Qt.FocusPolicy.NoFocus)
        if self._cursor_index(self.rows) is None:
            self.cursor = None
            self.setAccessibleDescription(KEYS)
        longest = max(len(self.group(self.rows, True)), len(self.group(self.rows, False)))
        # Empty, the list takes no room: the console's note says why, above it.
        self.setFixedHeight(self.HEAD + longest * self.ROW + 2 if self.rows else 0)
        self._layout()
        self.update()

    def _layout(self):
        """Where each row sits: inputs on the left, outputs on the right."""
        self.hits = []
        width = (self.width() - self.GAP) / 2
        for column, capture in enumerate((True, False)):
            x = column * (width + self.GAP)
            for index, row in enumerate(self.group(self.rows, capture)):
                self.hits.append((QRectF(x, self.HEAD + 1 + index * self.ROW, width, self.ROW), row))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout()

    def mousePressEvent(self, event):
        row = self.row_at(event.position())
        if row is not None:
            self.cursor = self._key(row)  # the keyboard carries on from the row last pressed
            self.on_click(row)

    def mouseMoveEvent(self, event):
        hover = next((i for i, (rect, _) in enumerate(self.hits)
                      if rect.contains(event.position())), None)
        if hover != self.hover:
            self.hover = hover
            self.update()

    def leaveEvent(self, _event):
        self.hover = None
        self.update()

    def paintEvent(self, _event):
        if not self.rows:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        name_font, small = theme.font(13, "medium"), theme.font(12)
        number = theme.font(12, tabular=True)
        nf, sf, numbers = QFontMetricsF(name_font), QFontMetricsF(small), QFontMetricsF(number)
        width = (self.width() - self.GAP) / 2
        focus = self.cursor if key_focus(self) else None
        for column, (capture, title, color) in enumerate(((True, "입력", VOICE), (False, "출력", CHROME))):
            group = self.group(self.rows, capture)
            if not group:
                continue
            x = column * (width + self.GAP)
            p.setFont(theme.font(11, "semibold"))
            p.setPen(QColor(QUIET))
            p.drawText(QRectF(x + 2, 0, width, 16), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                       f"{title}  {len(group)}")
            box = QRectF(x + .5, self.HEAD + .5, width - 1, len(group) * self.ROW + 1)
            p.setPen(QPen(QColor(theme.EDGE), 1))
            p.setBrush(QColor(theme.CARD))
            p.drawRoundedRect(box, theme.GROUP_RADIUS, theme.GROUP_RADIUS)
            for index, row in enumerate(group):
                rect = QRectF(x, self.HEAD + 1 + index * self.ROW, width, self.ROW)
                hit = next((i for i, (_, r) in enumerate(self.hits) if r is row), None)
                if hit is not None and hit == self.hover:
                    plate = QColor(theme.WHITE)
                    plate.setAlphaF(.05)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(plate)
                    p.drawRoundedRect(rect.adjusted(4, 3, -4, -3), 7, 7)
                if index:
                    p.setPen(QPen(QColor(theme.LINE), 1))
                    p.drawLine(QPointF(rect.left() + self.INSET + 24, rect.top()),
                               QPointF(rect.right(), rect.top()))
                level = 0 if row.muted else row.level
                paint_ring(p, QPointF(rect.left() + self.INSET + 7, rect.center().y()), 14,
                           peak_fraction(level), color if level > 1e-3 else None)
                role = ", ".join(r for r, on in (("기본", row.default), ("통신", row.comms)) if on)
                value = "음소거" if row.muted else ("—" if row.percent is None else f"{row.percent}%")
                right = rect.right() - self.INSET
                vw = numbers.horizontalAdvance(value)
                p.setFont(number)
                # Muted reads quiet; red only for a muted virtual mic, the error that silences
                # the voice in voice chat.
                p.setPen(QColor(RED if row.muted and is_virtual_mic(row) else QUIET))
                p.drawText(QRectF(right - vw, rect.top(), vw, rect.height()),
                           int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), value)
                rw = sf.horizontalAdvance(role)
                p.setFont(small)
                p.setPen(QColor(QUIET))
                p.drawText(QRectF(right - vw - 14 - rw, rect.top(), rw, rect.height()),
                           int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), role)
                left = rect.left() + self.INSET + 24
                room = right - vw - 14 - (rw + 14 if role else 0) - left
                p.setFont(name_font)
                p.setPen(QColor(TEXT))
                p.drawText(QRectF(left, rect.top(), max(0.0, room), rect.height()),
                           int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                           nf.elidedText(device_label(row.name, device_title(row)),
                                         Qt.TextElideMode.ElideMiddle, max(0.0, room)))
                if focus is not None and self._key(row) == focus:
                    focus_ring(p, rect.adjusted(2, 1, -2, -1), 8)
        p.end()
