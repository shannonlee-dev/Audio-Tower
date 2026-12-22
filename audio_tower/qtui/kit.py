"""Qt widgets that answer the Tk calls RecorderApp already makes, and the Mac-world parts
every view builds from.

The controller predates Qt and speaks Tk: ``root.after``, ``combo.current()``,
``button.configure(state="disabled")``, ``var.set(text)``. These thin wrappers keep that
vocabulary so the same controller drives the UI without a rewrite.

The Mac parts: Ring (an Activity-style level ring at exactly three sizes on one dB scale),
Card (a rounded card), Group (a Settings-style grouped list), section() (a section label),
Switch (a green switch that shows the model's state, not the last click).

Motion: everything that moves (a ring easing to its level, a switch's knob, a connector
drawing in, a sheet arriving) asks the one shared frame clock for frames through a Motion
and lets go when it settles; the clock's timer runs only while something moves. With the
system's animation effects off (theme.motion()), or while a widget is not on screen, values
are set at once.
"""

from __future__ import annotations

import math
import sys
import time
from types import SimpleNamespace

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAccessible,
    QAccessibleAnnouncementEvent,
    QColor,
    QFontMetricsF,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QRegion,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSlider,
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGraphicsEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionButton,
    QStyleOptionComboBox,
    QStyleOptionViewItem,
    QStylePainter,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .theme import FAINT, FOCUS, QUIET, ROLE_COLORS, TRACK, polish

# How long a button that just turned several things off offers 다시 켜기 in its place
# (모두 중지 on the toolbar, 증폭 모두 해제 on 앱별 믹서).
UNDO_MS = 10_000

# Windows virtual-key codes the controller reads (event.keycode) for Ctrl shortcuts, so they
# work while the Korean IME is composing.
_VK = {Qt.Key.Key_R: 82, Qt.Key.Key_S: 83, Qt.Key.Key_P: 80, Qt.Key.Key_O: 79,
       Qt.Key.Key_T: 84, Qt.Key.Key_N: 78, Qt.Key.Key_U: 85, Qt.Key.Key_I: 73,
       Qt.Key.Key_K: 75, Qt.Key.Key_J: 74, Qt.Key.Key_8: 56, Qt.Key.Key_9: 57,
       Qt.Key.Key_F: 70}

# Ctrl+Shift+digit (장면 1 to 4): Windows' virtual key of the digit row survives Shift and
# the Korean IME; without one (a synthesized key) the digit or the symbol Shift makes of it.
_SHIFTED_DIGITS = {Qt.Key.Key_1: 1, Qt.Key.Key_Exclam: 1, Qt.Key.Key_2: 2, Qt.Key.Key_At: 2,
                   Qt.Key.Key_3: 3, Qt.Key.Key_NumberSign: 3, Qt.Key.Key_4: 4,
                   Qt.Key.Key_Dollar: 4}
# Alt+digit (the tune presets, Alt+1 to Alt+7 in the 튠 grid's reading order): the digit row
# only, by Windows' virtual key where there is one, so the Korean IME cannot hide it; Alt with
# the number pad's digits stays Windows' own character entry.
_DIGITS = {getattr(Qt.Key, f"Key_{n}"): n for n in range(10)}

# The native key codes behind event.nativeVirtualKey(), as (letters, digits): native code ->
# the Windows virtual key the controller reads, and native code -> the digit-row digit.
# Windows' own codes are ASCII. macOS sends its keyboard's position codes (kVK_ANSI_*), where
# 82 is the number pad's 0 and 0x31 the space bar, so they are never read as Windows'.
WINDOWS_KEYS = ({code: code for code in _VK.values()}, {0x30 + n: n for n in range(10)})
MAC_KEYS = ({0x0F: 82, 0x01: 83, 0x23: 80, 0x1F: 79, 0x11: 84, 0x2D: 78, 0x20: 85, 0x22: 73,
             0x28: 75, 0x26: 74, 0x1C: 56, 0x19: 57, 0x03: 70},
            {0x1D: 0, 0x12: 1, 0x13: 2, 0x14: 3, 0x15: 4, 0x17: 5, 0x16: 6, 0x1A: 7, 0x1C: 8,
             0x19: 9})
NATIVE_KEYS = MAC_KEYS if sys.platform == "darwin" else WINDOWS_KEYS

MAC = sys.platform == "darwin"


def key_text(label: str) -> str:
    """A shortcut as this desktop writes it. On macOS Qt's Ctrl is the Command key and Alt is
    Option, so "Ctrl+R" is shown as ⌘R and "Alt+1" as ⌥1; elsewhere the label as it is."""
    if not MAC:
        return label
    return label.replace("Ctrl+Shift+", "⇧⌘").replace("Ctrl+", "⌘").replace("Alt+", "⌥")


_KEYED = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
          Qt.FocusReason.ShortcutFocusReason)
# Focus that leaves and returns with the window or a popup keeps the ring it had.
_KEEP = (Qt.FocusReason.ActiveWindowFocusReason, Qt.FocusReason.PopupFocusReason)
_STYLED = (QPushButton, QComboBox, QAbstractSlider, QCheckBox)


def key_focus(widget) -> bool:
    """The widget has focus and it came from the keyboard: draw the focus ring."""
    return widget.hasFocus() and widget.property("keyfocus") == "true"


def _track_focus(widget, event) -> None:
    """Mark where focus came from. Window activation and mouse clicks give focus too, and
    must not leave a ring (the first tab would look selected on every page)."""
    reason = event.reason()
    if reason in _KEEP:
        return
    keyed = event.type() == QEvent.Type.FocusIn and reason in _KEYED
    value = "true" if keyed else "false"
    if widget.property("keyfocus") != value:
        if isinstance(widget, _STYLED):
            polish(widget, keyfocus=keyed)
        else:
            widget.setProperty("keyfocus", value)


def first_stop(widget):
    """The first control inside widget that Tab reaches (shown and enabled), or None."""
    tab = Qt.FocusPolicy.TabFocus.value
    other = widget.nextInFocusChain()
    while other is not None and other is not widget:
        if (widget.isAncestorOf(other) and other.isVisible() and other.isEnabled()
                and other.focusPolicy().value & tab):
            return other
        other = other.nextInFocusChain()
    return None


def hand_keyboard(widget) -> None:
    """Give widget the keyboard as Tab would, its focus ring on: the window may still be
    getting its focus back from a sheet (that return keeps the ring it finds)."""
    if widget is None:
        return
    for one, keyed in ((widget.window().focusWidget(), False), (widget, True)):
        # The ring leaves the control that had the keyboard (it may get no focus-out while
        # its window is inactive) and comes to this one.
        if one is None or (not keyed and (one is widget or one.property("keyfocus") != "true")):
            continue
        if isinstance(one, _STYLED):
            polish(one, keyfocus=keyed)
        else:
            one.setProperty("keyfocus", "true" if keyed else "false")
            one.update()
    widget.setFocus(Qt.FocusReason.TabFocusReason)
    widget.update()


# --- motion ----------------------------------------------------------------------------------

FRAME_MS = 16  # the shared clock's frame: ~60 a second, only while something moves


def ease_out(k: float) -> float:
    """Progress 0..1 decelerating to rest (cubic ease-out): no overshoot, no bounce."""
    k = min(1.0, max(0.0, k))
    return 1 - (1 - k) ** 3


class _Clock(QObject):
    """The one frame timer behind every Motion. It runs while at least one Motion is active
    and stops when the last one settles, so an idle window costs no timer at all."""

    def __init__(self):
        super().__init__()
        self.motions: list[Motion] = []
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(FRAME_MS)
        self.timer.timeout.connect(self.frame)

    def add(self, motion) -> None:
        if motion not in self.motions:
            self.motions.append(motion)
        if not self.timer.isActive():
            self.timer.start()

    def remove(self, motion) -> None:
        if motion in self.motions:
            self.motions.remove(motion)
        if not self.motions:
            self.timer.stop()

    def frame(self) -> None:
        for motion in list(self.motions):
            try:
                motion.step()
            except RuntimeError:
                self.remove(motion)  # its widget was deleted with the window
            except Exception:
                self.remove(motion)
                raise
        if not self.motions:
            self.timer.stop()


_CLOCK: _Clock | None = None


def clock() -> _Clock:
    global _CLOCK
    if _CLOCK is None:
        _CLOCK = _Clock()
    return _CLOCK


class Motion:
    """Frames from the shared clock: start() calls step() every frame until stop(). The step
    decides when it has settled and stops itself."""

    def __init__(self, step):
        self.step = step

    def start(self) -> None:
        clock().add(self)

    def stop(self) -> None:
        clock().remove(self)

    def isActive(self) -> bool:  # noqa: N802 - QTimer's name, which the board's tests read
        return self in clock().motions


def moving(widget: QWidget) -> bool:
    """Whether a change on this widget may animate: the system allows it and the widget is
    on screen (not hidden, not in a minimised window)."""
    if not theme.motion() or not widget.isVisible():
        return False
    window = widget.window()
    return window is None or not window.isMinimized()


class Appear:
    """A window arriving: it fades in over APPEAR_S while it drops `drop` px into place, as a
    Mac sheet slides out from under the toolbar. Nothing inside it moves or reflows. Without
    motion it is simply there."""

    APPEAR_S = 0.16

    def __init__(self, window: QWidget, drop: int = 0):
        self.window, self.drop = window, drop
        self.rest: QPoint | None = None
        self.began = 0.0
        self.motion = Motion(self._step)

    def open(self, rest: QPoint | None) -> None:
        """Start arriving at rest (None: where the window already is)."""
        self.rest = rest
        if not theme.motion():
            self._finish()
            return
        self.began = time.monotonic()
        self.window.setWindowOpacity(0.0)
        if rest is not None:
            self.window.move(rest.x(), rest.y() - self.drop)
        self.motion.start()

    def place(self, rest: QPoint) -> None:
        """Where it rests now (the sheet grew): moves it there unless it is still arriving."""
        self.rest = rest
        if not self.motion.isActive():
            self.window.move(rest)

    def _finish(self) -> None:
        self.motion.stop()
        self.window.setWindowOpacity(1.0)
        if self.rest is not None:
            self.window.move(self.rest)

    def _step(self) -> None:
        if not self.window.isVisible():
            self._finish()
            return
        k = (time.monotonic() - self.began) / self.APPEAR_S
        if k >= 1:
            self._finish()
            return
        e = ease_out(k)
        self.window.setWindowOpacity(e)
        if self.rest is not None and self.drop:
            self.window.move(self.rest.x(), round(self.rest.y() - self.drop * (1 - e)))


class Marks:
    """What a change of several things at once (a scene's load) changed, marked where each
    thing is shown: a tint behind the card, row or band part, in the colour of the line that
    turned on (white for one that turned off), as a 듣는 장치 row is tinted while its line is
    pointed at. It holds while the connectors draw in, then fades; nothing moves or resizes.
    With the system's animation effects off it holds steady for as long and then goes at
    once. play() replaces what is shown; a page that is hidden drops its marks.

    targets: (widget, region) -> colour or None; the widget's set_flash(region, colour,
    strength) paints it (strength 0 takes it away)."""

    HOLD_S = 0.6  # at full while the connectors draw in (DRAW_IN, 0.36 s) and settle
    FADE_S = 1.4
    STEADY_MS = round((HOLD_S + FADE_S) * 1000)  # without motion: the same time, no fade

    def __init__(self, page: QWidget):
        self.page = page
        self.targets: dict = {}
        self.began = 0.0
        self.motion = Motion(self._step)
        self.timer = QTimer(page)  # the page owns it: it goes with the window
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.clear)

    def play(self, targets) -> None:
        self.clear()
        self.targets = dict(targets)
        if not self.targets:
            return
        self._paint(1.0)
        if moving(self.page):
            self.began = time.monotonic()
            self.motion.start()
        else:
            self.timer.start(self.STEADY_MS)

    def active(self) -> bool:
        return bool(self.targets)

    def clear(self) -> None:
        self.motion.stop()
        self.timer.stop()
        self._paint(0.0)
        self.targets = {}

    def _paint(self, strength: float) -> None:
        for (widget, region), color in self.targets.items():
            widget.set_flash(region, color, strength)

    def _step(self) -> None:
        if not self.page.isVisible():
            self.clear()
            return
        t = time.monotonic() - self.began
        if t >= self.HOLD_S + self.FADE_S:
            self.clear()
            return
        self._paint(1.0 if t < self.HOLD_S else 1 - ease_out((t - self.HOLD_S) / self.FADE_S))


class MarkRow(QWidget):
    """A grouped list's row that kit.Marks can tint (set_flash) behind its controls, as a
    듣는 장치 row is marked on 소리 길. The tint keeps the list's rounded corners where the
    row is its first or last."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.flash = None  # (colour, strength)

    def set_flash(self, _region, color, strength):
        flash = (color, strength) if strength > 0 else None
        if flash != self.flash:
            self.flash = flash
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.flash is None:
            return
        color, strength = self.flash
        tint = QColor(color or theme.WHITE)
        tint.setAlphaF((.12 if color else .08) * max(0.0, min(1.0, strength)))
        rect = QRectF(self.rect())
        shape = QPainterPath()
        shape.addRoundedRect(rect, 9, 9)  # inside the list's 10 px corner and 1 px edge
        group = self.parentWidget()
        half = rect.height() / 2
        if group is None or self.y() > 2:
            shape = shape.united(_box(rect.adjusted(0, 0, 0, -half)))
        if group is None or self.geometry().bottom() < group.height() - 3:
            shape = shape.united(_box(rect.adjusted(0, half, 0, 0)))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.fillPath(shape, tint)
        p.end()


def _box(rect: QRectF) -> QPainterPath:
    path = QPainterPath()
    path.addRect(rect)
    return path


def paint_flash(painter: QPainter, rect: QRectF, radius: float, color, strength: float) -> None:
    """One mark of Marks: the line's colour at 12% (white 8% for a line that turned off),
    a step quieter than the hover tint of a 듣는 장치 row (it may cover a whole card),
    times strength."""
    tint = QColor(color or theme.WHITE)
    tint.setAlphaF((.12 if color else .08) * max(0.0, min(1.0, strength)))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(tint)
    painter.drawRoundedRect(rect, radius, radius)



class Fade:
    """A value easing to a target on the shared frame clock (cubic ease-out); callback(value)
    each frame. Without motion (moving(widget) is false) it is at the target at once."""

    def __init__(self, widget: QWidget, callback, value: float = 1.0):
        self.widget, self.callback = widget, callback
        self.value = self.target = self.start = value
        self.began = self.duration = 0.0
        self.motion = Motion(self._step)

    def to(self, target: float, duration: float) -> None:
        if target == self.target:
            return
        self.target = target
        if not moving(self.widget) or duration <= 0:
            self.motion.stop()
            self.value = target
            self.callback(target)
            return
        self.start, self.began, self.duration = self.value, time.monotonic(), duration
        self.motion.start()

    def _step(self) -> None:
        k = (time.monotonic() - self.began) / self.duration
        if k >= 1 or not self.widget.isVisible():
            self.motion.stop()
            self.value = self.target
        else:
            self.value = self.start + (self.target - self.start) * ease_out(k)
        self.callback(self.value)


class HushEffect(QGraphicsEffect):
    """A part at an opacity, as one layer (an opacity effect's look), with the sentences
    it keeps left out of the layer and drawn over it at full: what a part says stays
    readable while it dims."""

    def __init__(self, widget: QWidget, keep=()):
        super().__init__(widget)
        self.widget, self.keep, self.level = widget, tuple(keep), 1.0
        self.layering = False  # while the part is drawn into its layer, without the sentences
        for words in self.keep:
            words.installEventFilter(self)

    def eventFilter(self, obj, event):  # noqa: N802 - Qt's name
        return self.layering and event.type() == QEvent.Type.Paint

    def opacity(self) -> float:
        return self.level

    def setOpacity(self, value: float) -> None:  # noqa: N802 - Qt's name
        if value != self.level:
            self.level = value
            self.update()

    def draw(self, painter: QPainter) -> None:
        offset = QPoint()  # filled in by Qt
        self.layering = True
        try:
            pixmap = self.sourcePixmap(Qt.CoordinateSystem.LogicalCoordinates, offset)
        finally:
            self.layering = False
        painter.save()
        painter.setOpacity(self.level)
        painter.drawPixmap(offset, pixmap)
        painter.restore()
        for words in self.keep:
            if words.isVisibleTo(self.widget):
                words.render(painter, words.mapTo(self.widget, QPoint()), QRegion(),
                             QWidget.RenderFlag.DrawChildren)


class Hush(QObject):
    """A part of a page that has nothing to do until something else is fixed (a device to
    connect) dims into the ground, as a switch that cannot be pressed does, so the fix is
    what the eye finds: the whole part at LEVEL, but for the sentences it keeps (keep: what
    the part says, at its own secondary colour), so a second real problem stays readable.
    Pointed at or holding the keyboard focus it reads at full again, and its controls work
    as before. It dims on a connector's drain (220 ms) and comes back on its draw-in
    (360 ms), a pointer's lift on a switch's 150 ms; without motion it is simply there.
    Nothing moves or resizes."""

    LEVEL = 0.4
    DIM_S, LIFT_S, POINT_S = 0.22, 0.36, 0.15

    def __init__(self, widget: QWidget, keep=()):
        super().__init__(widget)
        self.widget = widget
        self.effect = HushEffect(widget, keep)
        self.effect.setEnabled(False)  # at full it costs nothing: no offscreen rendering
        widget.setGraphicsEffect(self.effect)
        self.fade = Fade(widget, self._show)
        self.quiet = self.pointed = self.focused = False
        widget.installEventFilter(self)
        QApplication.instance().focusChanged.connect(self._focus)

    def hold(self, quiet: bool) -> None:
        """Dim (True) or bring back (False) the part."""
        if quiet != self.quiet:
            self.quiet = quiet
            self._go(self.DIM_S if quiet else self.LIFT_S)

    def level(self) -> float:
        return self.LEVEL if self.quiet and not (self.pointed or self.focused) else 1.0

    def _go(self, duration: float) -> None:
        self.fade.to(self.level(), duration)

    def _show(self, value: float) -> None:
        self.effect.setOpacity(value)
        self.effect.setEnabled(value < .999)

    def eventFilter(self, obj, event):  # noqa: N802 - Qt's name
        kind = event.type()
        if obj is self.widget and kind in (QEvent.Type.Enter, QEvent.Type.Leave):
            self.pointed = kind == QEvent.Type.Enter
            if self.quiet:
                self._go(self.POINT_S)
        return False

    def _focus(self, _old, new) -> None:
        try:
            focused = new is not None and self.widget.isAncestorOf(new)
        except RuntimeError:  # the part is gone with its window
            return
        if focused != self.focused:
            self.focused = focused
            if self.quiet:
                self._go(self.POINT_S)


class Root(QMainWindow):
    """The main window, with the handful of Tk root methods the controller calls."""

    def __init__(self, platform=None):
        super().__init__()
        self._style_frame = getattr(getattr(platform, "desktop", None), "dark_frame", None)
        self._timers: dict[int, QTimer] = {}
        self._next = 0
        self._close = None
        self._control = None
        self._shifted = {}  # digit -> callback, for Ctrl+Shift+digit
        self._alt = {}  # digit -> callback, for Alt+digit
        self._destroyed = False
        self._closing = []
        self.setObjectName("Root")
        QApplication.instance().installEventFilter(self)

    # --- timers -------------------------------------------------------------------------
    def after(self, ms, callback):
        self._next += 1
        ident = self._next
        timer = QTimer(self)
        timer.setSingleShot(True)

        def fire():
            self._timers.pop(ident, None)
            timer.deleteLater()
            callback()

        timer.timeout.connect(fire)
        self._timers[ident] = timer
        timer.start(max(0, int(ms)))
        return ident

    def after_cancel(self, ident):
        timer = self._timers.pop(ident, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    # --- window -------------------------------------------------------------------------
    def protocol(self, name, callback):
        if name == "WM_DELETE_WINDOW":
            self._close = callback

    def title(self, text=None):
        if text is None:
            return self.windowTitle()
        self.setWindowTitle(text)
        return None

    def on_destroy(self, callback):
        """Run callback once when the window goes away (Tk's <Destroy> on the root)."""
        self._closing.append(callback)

    def closeEvent(self, event):
        if self._close is not None and not self._destroyed:
            event.ignore()
            self._close()
            return
        event.accept()

    def destroy(self):
        if self._destroyed:
            return
        self._destroyed = True
        for timer in self._timers.values():
            timer.stop()
        self._timers.clear()
        for callback in self._closing:
            try:
                callback()
            except Exception:
                pass
        QApplication.instance().removeEventFilter(self)
        self.close()
        self.deleteLater()

    def grab_current(self):
        """A modal dialog is open (Tk's grab): shortcuts must not reach the window behind."""
        return QApplication.activeModalWidget()

    # --- keys ---------------------------------------------------------------------------
    def bind(self, sequence, callback, add=None):
        if sequence == "<Control-KeyPress>":
            self._control = callback
            return
        if sequence.startswith("<Control-Shift-Key-"):
            # Read in the event filter by the key's code, like the Ctrl letters, so the
            # Korean IME and Shift's symbols (!, @) do not hide the digit.
            self._shifted[int(sequence.removeprefix("<Control-Shift-Key-").rstrip(">"))] = callback
            return
        if sequence.startswith("<Alt-Key-"):
            self._alt[int(sequence.removeprefix("<Alt-Key-").rstrip(">"))] = callback
            return
        keys = {"<F5>": "F5", "<F1>": "F1", "<Escape>": "Escape",
                "<Control-Shift-X>": "Ctrl+Shift+X",
                **{f"<Control-Key-{n}>": f"Ctrl+{n}" for n in range(1, 6)}}
        if sequence in keys:
            shortcut = QShortcut(QKeySequence(keys[sequence]), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(lambda: callback(SimpleNamespace(widget=self)))

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut) and isinstance(obj, QWidget):
            _track_focus(obj, event)
        elif event.type() == QEvent.Type.MouseButtonPress:
            # Pills take no focus from a click, so the keyboard's ring would stay on a tab the
            # mouse just left. Using the mouse puts the ring away until Tab brings it back.
            focused = QApplication.focusWidget()
            if focused is not None and focused.property("keyfocus") == "true":
                if isinstance(focused, _STYLED):
                    polish(focused, keyfocus=False)
                else:
                    focused.setProperty("keyfocus", "false")
                    focused.update()
        if (event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow()
                and not obj.property("darkFrame")):
            obj.setProperty("darkFrame", True)
            try:
                if self._style_frame:
                    self._style_frame(obj)
            except (OSError, AttributeError):
                pass  # older Windows: the system frame stays
        if (event.type() == QEvent.Type.KeyPress and self._control is not None
                and isinstance(obj, QWidget) and obj.window() is self and not event.isAutoRepeat()):
            mods = event.modifiers()
            if mods & Qt.KeyboardModifier.ControlModifier and not mods & (
                    Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.AltModifier):
                # The Korean IME can hide the letter; the virtual key survives it.
                code = _VK.get(event.key()) or NATIVE_KEYS[0].get(event.nativeVirtualKey())
                if code:
                    text = chr(code).lower()
                    if self._control(SimpleNamespace(keycode=code, state=0, keysym=text)) == "break":
                        return True
        if (event.type() == QEvent.Type.KeyPress and self._shifted and isinstance(obj, QWidget)
                and obj.window() is self and not event.isAutoRepeat()):
            mods = event.modifiers()
            if (mods & Qt.KeyboardModifier.ControlModifier and mods & Qt.KeyboardModifier.ShiftModifier
                    and not mods & Qt.KeyboardModifier.AltModifier):
                digit = NATIVE_KEYS[1].get(event.nativeVirtualKey())
                if digit is None:
                    digit = _SHIFTED_DIGITS.get(event.key())
                callback = self._shifted.get(digit)
                if callback is not None:
                    callback(SimpleNamespace(widget=self))
                    return True
        if (event.type() == QEvent.Type.KeyPress and self._alt and isinstance(obj, QWidget)
                and obj.window() is self and not event.isAutoRepeat()):
            mods = event.modifiers()
            if (mods & Qt.KeyboardModifier.AltModifier and not mods & (
                    Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
                    | Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.KeypadModifier)):
                code = event.nativeVirtualKey()
                digit = NATIVE_KEYS[1].get(code)
                if digit is None and (not code or sys.platform == "darwin"):
                    # No native code (a synthesized key), or macOS, whose code 0 is the A key.
                    digit = _DIGITS.get(event.key())
                callback = self._alt.get(digit)
                if callback is not None:
                    if callback(SimpleNamespace(widget=self)) == "break":
                        return True
        return False


class Watch(QObject):
    """Call back when an event of one kind reaches a widget (resize, relayout). later=True
    waits until queued events ran: rows added to a shown list are shown on a later pass,
    so only then does their height count."""

    def __init__(self, widget, kind, callback, later=False):
        super().__init__(widget)
        self.kind, self.callback, self.later = kind, callback, later
        widget.installEventFilter(self)

    def eventFilter(self, _obj, event):
        if event.type() == self.kind:
            if self.later:
                QTimer.singleShot(0, self, self.callback)
            else:
                self.callback()
        return False


class Var(QObject):
    """StringVar / BooleanVar / IntVar: get, set and a change signal for the widgets showing it."""

    changed = Signal(object)

    def __init__(self, value=""):
        super().__init__()
        self._value = value

    def get(self):
        return self._value

    def set(self, value):
        if value != self._value:
            self._value = value
            self.changed.emit(value)


class Action:
    """A command with Tk's button surface (configure/cget/invoke) and any number of Qt
    buttons showing it: the studio's record button and the dock's record pill stay in step."""

    def __init__(self, command, text=""):
        self.command = command
        self.state = "normal"
        self.text = text
        self.buttons: list[QPushButton] = []
        self.listeners = []

    def attach(self, button: QPushButton):
        self.buttons.append(button)
        button.clicked.connect(lambda: self.invoke())
        button.setEnabled(self.state != "disabled")
        return button

    def configure(self, state=None, text=None, **_options):
        if state is not None and state != self.state:
            self.state = state
            for button in self.buttons:
                button.setEnabled(state != "disabled")
        if text is not None and text != self.text:
            self.text = text
            for button in self.buttons:
                button.setText(text)
        for listener in self.listeners:
            listener(self)

    config = configure

    def cget(self, option):
        return self.state if option == "state" else self.text

    def __getitem__(self, option):
        return self.cget(option)

    def invoke(self):
        if self.state != "disabled":
            return self.command()
        return None


class _Shown(QStyledItemDelegate):
    """A popup's list rows in their display names (Combo.set_display); the value stays raw."""

    def __init__(self, combo):
        super().__init__(combo)
        self.combo = combo

    def displayText(self, value, locale):  # noqa: N802 - Qt's name
        text = super().displayText(value, locale)
        return self.combo.shown(text) if self.combo.shown else text


class _Aside(QStyledItemDelegate):
    """A popup's list rows as Combo.set_aside splits them: the lead in the row's own colour,
    the aside right-aligned in quiet 11 px, as a menu sets its key equivalents."""

    GAP = 18

    def __init__(self, combo):
        super().__init__(combo)
        self.combo = combo

    def sizeHint(self, option, index):  # noqa: N802 - Qt's name
        size = super().sizeHint(option, index)
        _lead, aside = self.combo.aside(index.data() or "")
        if aside:
            size.setWidth(size.width() + self.GAP
                          + math.ceil(QFontMetricsF(aside_font()).horizontalAdvance(aside)))
        return size

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        lead, aside = self.combo.aside(opt.text)
        opt.text = lead
        widget = opt.widget
        style = widget.style() if widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)
        if not aside:
            return
        rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, widget)
        painter.save()
        painter.setFont(aside_font())
        painter.setPen(QColor(FAINT if not opt.state & QStyle.StateFlag.State_Enabled else QUIET))
        painter.drawText(QRectF(rect).adjusted(0, 0, -2, 0),
                         int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), aside)
        painter.restore()


def aside_font():
    """The quiet second words of a popup's value (빠르게 딱 beside 스냅)."""
    return theme.font(11, "medium", tabular=True)


class Combo(QComboBox):
    """ttk.Combobox calls: current(i), get(), set(text), ["values"], configure(state=...),
    bind("<<ComboboxSelected>>"). Choosing in the list runs the bound handlers; current()
    and set() from code do not, as in Tk.

    set_display(fn) shows every value as fn(value) (a device's display name) while get(),
    set() and the handlers keep the raw value; the raw one is each row's tooltip. face, when
    set, is what the closed popup always says (장치 추가…): a popup used as a menu."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._handlers = []
        self._quiet = False
        self._state = "readonly"
        self.shown = None  # value -> display name
        self.face = ""
        self.aside = None  # value -> (lead, aside): the aside follows the lead quietly
        self.empty = ""  # what an empty list says in place of a blank field ("출력 장치 없음")
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        self.activated.connect(self._chosen)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _event):
        """Long device names lose their middle, not their end: "Main Left/Ri…Start)"."""
        painter = QStylePainter(self)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option)
        field = self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                            QStyle.SubControl.SC_ComboBoxEditField, self)
        if self.count() == 0 and not self._loose and self.empty:
            # Nothing to choose: say so, in the quiet (or disabled) tone, not a bare chevron.
            option.currentText = self.empty
            tone = QColor(FAINT if not self.isEnabled() else QUIET)
            for role in (QPalette.ColorRole.ButtonText, QPalette.ColorRole.Text):
                option.palette.setColor(role, tone)
        if self.face:
            option.currentText = self.face
        elif self.shown and option.currentText:
            option.currentText = self.shown(option.currentText)
        aside = ""
        if self.aside and not self.face and option.currentText:
            option.currentText, aside = self.aside(option.currentText)
        small = aside_font()
        room = field.width() - 4
        if aside:
            room -= QFontMetricsF(small).horizontalAdvance(aside) + 5
        option.currentText = self.fontMetrics().elidedText(
            option.currentText, Qt.TextElideMode.ElideMiddle, max(0, int(room)))
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, option)
        if aside:
            # The lead's own baseline, 5 px after it (the label starts 1 px into the field).
            lead = self.fontMetrics()
            x = field.left() + 1 + lead.horizontalAdvance(option.currentText) + 5
            base = field.top() + (field.height() + lead.ascent() - lead.descent()) / 2
            painter.setFont(small)
            painter.setPen(QColor(FAINT if not self.isEnabled() else QUIET))
            painter.drawText(QPointF(x, base), aside)

    def _chosen(self, _index):
        for handler in list(self._handlers):
            handler(SimpleNamespace(widget=self))

    def bind(self, sequence, handler, add=None):
        if sequence == "<<ComboboxSelected>>":
            self._handlers.append(handler)

    def event_generate(self, sequence):
        if sequence == "<<ComboboxSelected>>":
            self._chosen(self.currentIndex())

    def current(self, index=None):
        if index is None:
            return self.currentIndex()
        self.setCurrentIndex(int(index))
        return None

    def get(self):
        return self.currentText() if self.currentIndex() >= 0 else self._loose

    _loose = ""

    def set(self, text):
        index = self.findText(text)
        self._loose = "" if index >= 0 else text
        self.setCurrentIndex(index)
        if self.shown:
            self._describe()

    def values(self):
        return [self.itemText(i) for i in range(self.count())]

    def set_empty(self, text):
        if text != self.empty:
            self.empty = text
            self.setAccessibleDescription(text if self.count() == 0 else "")
            self.update()

    def set_display(self, shown):
        """Show each value as shown(value); None shows the raw values."""
        self.shown = shown
        if shown is not None and not isinstance(self.itemDelegate(), _Shown):
            self.setItemDelegate(_Shown(self))
        self._describe()
        self.update()

    def set_aside(self, aside):
        """Show each value as aside(value) = (lead, aside): the aside after the lead, quiet
        and small, in the closed popup and right-aligned in the list (a preset's sound
        beside its name). get(), set() and the handlers keep the whole value."""
        self.aside = aside
        if aside is not None and not isinstance(self.itemDelegate(), _Aside):
            self.setItemDelegate(_Aside(self))
        self.update()

    def _describe(self):
        """Each row's tooltip is its raw value; the closed popup's accessible description too."""
        for i in range(self.count()):
            raw = self.itemText(i)
            self.setItemData(i, raw if self.shown and self.shown(raw) != raw else None,
                             Qt.ItemDataRole.ToolTipRole)
        current = self.currentText() if self.currentIndex() >= 0 else ""
        if self.shown and current and not self.face:
            self.setToolTip(current if self.shown(current) != current else "")
            self.setAccessibleDescription(current)

    def set_values(self, values):
        values = list(values)
        if values == self.values():
            return
        keep = self.currentText()
        self.blockSignals(True)
        self.clear()
        self.addItems(values)
        self.setCurrentIndex(values.index(keep) if keep in values else -1)
        self.blockSignals(False)
        self.setAccessibleDescription(self.empty if not values else "")
        if self.shown:
            self._describe()

    def __getitem__(self, option):
        if option == "values":
            return tuple(self.values())
        if option == "state":
            return self._state
        raise KeyError(option)

    def __setitem__(self, option, value):
        self.configure(**{option: value})

    def configure(self, state=None, values=None, **_options):
        if values is not None:
            self.set_values(values)
        if state is not None:
            self._state = state
            self.setEnabled(state != "disabled")

    config = configure

    def cget(self, option):
        return self[option]


def pill(text, action=None, role=None, on=False, parent=None, **props) -> QPushButton:
    """The app's one button shape. role picks the line colour it fills with when on."""
    button = QPushButton(text, parent)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    # Tab reaches it; a mouse click does not leave a focus ring behind.
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    if action is not None:
        button.clicked.connect(lambda: action())
    polish(button, on=on, **({"role": role} if role else {}), **props)
    return button


class _EnterPresses(QObject):
    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Type.KeyPress and not event.isAutoRepeat()
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
                and obj.isEnabled()):
            obj.click()
            return True
        return False


def press_on_enter(button: QPushButton) -> QPushButton:
    """Enter presses the button as Space does (a push button outside a dialog takes Space
    only): for an offer the keyboard is moved onto, such as 되돌리기."""
    button._enter = _EnterPresses(button)
    button.installEventFilter(button._enter)
    return button


class Segmented(QWidget):
    """A macOS segmented control: buttons joined on one sunken track, the chosen one raised
    in grey (set_on on a segment). add(button) appends a segment; the buttons keep their own
    actions, states and tooltips."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Segmented")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(2, 2, 2, 2)
        self.row.setSpacing(2)

    def add(self, button: QPushButton) -> QPushButton:
        polish(button, segment=True)
        self.row.addWidget(button, 1)
        return button


def set_on(button: QPushButton, on: bool, enabled: bool = True, role: str | None = None,
           why: str | None = None):
    """Light a pill in its line colour (or clear it) and enable it; restyle only on change.
    why: what blocks the pill, its tooltip while it is off (see set_why)."""
    want = "true" if on else "false"
    if button.property("on") != want or (role and button.property("role") != role):
        polish(button, on=on, **({"role": role} if role else {}))
    if button.isEnabled() != enabled:
        button.setEnabled(enabled)
    if why is not None:
        set_why(button, why)


def announce(widget: QWidget, text: str) -> None:
    """Say text to a screen reader (Narrator, NVDA) as a polite announcement from widget:
    nothing is drawn and nothing moves, and without a screen reader running it costs nothing.
    For words that change where the keyboard is not (the toolbar's notice, the status, 키 찾기):
    a sighted owner reads them where they are; a screen reader would never hear them."""
    if text:
        _send(widget, text)


def _send(widget: QWidget, text: str) -> None:
    event = QAccessibleAnnouncementEvent(widget, text)
    event.setPoliteness(QAccessible.AnnouncementPoliteness.Polite)
    QAccessible.updateAccessibility(event)


class Announcer:
    """announce() for words that settle: say() waits until the words have held for HOLD_MS
    (a status passing through a state for a moment, 키 찾기 losing the music for a beat is
    not read out), and the same words are never said twice in a row. quiet() takes back
    what is waiting (the page went away)."""

    HOLD_MS = 700

    def __init__(self, widget: QWidget):
        self.widget = widget
        self.said = None  # None until the first words: those are on screen as it opens
        self.waiting = ""
        self.timer = QTimer(widget)
        self.timer.setSingleShot(True)
        self.timer.setInterval(self.HOLD_MS)
        self.timer.timeout.connect(self._say)

    def say(self, text: str) -> None:
        if self.said is None:
            self.said = text
            return
        if text == self.waiting and self.timer.isActive():
            return
        self.waiting = text
        if text == self.said:
            self.timer.stop()
            return
        self.timer.start()

    def quiet(self) -> None:
        self.timer.stop()

    def _say(self) -> None:
        self.timer.stop()
        self.said = self.waiting
        announce(self.widget, self.waiting)


def set_why(widget: QWidget, why: str):
    """A control that is off says what blocks it: the reason is its tooltip (Qt shows tooltips
    on disabled widgets) and its accessible description. Enabled, it has its own tooltip back.
    A pill that is off for a reason keeps its place in the Tab order (see Reason)."""
    base = widget.property("ownTip")
    if base is None:
        base = widget.toolTip()
        widget.setProperty("ownTip", base)
    off = bool(why) and not widget.isEnabled()
    tip = why if off else base
    if widget.toolTip() != tip:
        widget.setToolTip(tip)
        widget.setAccessibleDescription(why if off else "")
    stand_in = getattr(widget, "_reason", None)
    if stand_in is None and off and isinstance(widget, QAbstractButton) and widget.parentWidget():
        stand_in = widget._reason = Reason(widget)
    if stand_in is not None:
        stand_in.say(why if off else "")


class Reason(QWidget):
    """Stands in for a button or switch that is off for a reason. Qt leaves disabled widgets out of the
    Tab order, so a keyboard user would never reach the reason: Tab stops here instead, right
    where the pill is, draws the pill's focus ring and shows the reason as a tooltip (and as
    the accessible description). The mouse passes through to the pill, whose own tooltip
    says the same. Once the pill works again, focus that was here moves onto it."""

    def __init__(self, control: QAbstractButton):
        super().__init__(control.parentWidget())
        self.control, self.why = control, ""
        self.setObjectName("Reason")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.hide()
        control.installEventFilter(self)
        QWidget.setTabOrder(control, self)

    def say(self, why: str) -> None:
        self.why = why
        name = self.control.accessibleName() or self.control.text()
        if self.accessibleName() != name:
            self.setAccessibleName(name)
        if self.accessibleDescription() != why:
            self.setAccessibleDescription(why)
        if self.hasFocus() and why and QToolTip.isVisible():
            self._tip()
        self.follow()

    def follow(self) -> None:
        control = self.control
        if self.parentWidget() is not control.parentWidget():
            if control.parentWidget() is None:
                self.hide()
                return
            self.setParent(control.parentWidget())
            QWidget.setTabOrder(control, self)
        wanted = bool(self.why) and not control.isEnabled() and not control.isHidden()
        if wanted:
            if self.geometry() != control.geometry():
                self.setGeometry(control.geometry())
            self.raise_()
        if self.isHidden() == wanted:
            focused = self.hasFocus()
            self.setVisible(wanted)
            if focused and not wanted and control.isEnabled() and control.isVisible():
                control.setFocus(Qt.FocusReason.TabFocusReason)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show,
                            QEvent.Type.Hide, QEvent.Type.EnabledChange,
                            QEvent.Type.ParentChange):
            self.follow()
        return False

    def _tip(self) -> None:
        QToolTip.showText(self.mapToGlobal(QPoint(0, self.height())), self.why, self)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if self.why and event.reason() in _KEYED:
            self._tip()
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        QToolTip.hideText()
        self.update()

    def keyPressEvent(self, event):
        # Space or Enter would press the pill: it cannot run now, so say again why.
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.why:
                self._tip()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event):
        if not key_focus(self):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        focus_ring(painter, QRectF(self.rect()), theme.CONTROL_RADIUS)


# --- the Mac world's parts -------------------------------------------------------------------

def focus_ring(painter: QPainter, rect: QRectF, radius: float) -> None:
    """Apple's keyboard focus ring: 3 px of the accent at half strength, hugging rect."""
    color = QColor(FOCUS)
    color.setAlphaF(.55)
    painter.save()
    painter.setPen(QPen(color, 3))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    inner = rect.adjusted(1.5, 1.5, -1.5, -1.5)
    painter.drawRoundedRect(inner, max(0.0, radius - 1.5), max(0.0, radius - 1.5))
    painter.restore()


# Every ring reads one scale: silence (RING_FLOOR dB and below) is an empty ring, 0 dBFS a
# full one, linear in dB between. A ring is drawn at exactly one of three sizes, each with its
# own stroke: 14 (status), 44 (a card's level), 220 (the studio's record control).
RING_FLOOR = -60.0
RING_STROKES = {14: 3.0, 44: 6.0, 220: 22.0}


def ring_fraction(db) -> float:
    """dBFS -> how much of a ring is drawn (0 to 1). No reading draws nothing."""
    if db is None:
        return 0.0
    return min(1.0, max(0.0, (float(db) - RING_FLOOR) / -RING_FLOOR))


def peak_fraction(peak) -> float:
    """A linear peak (0 to 1, as the meters report) on the same dB scale as ring_fraction."""
    if not peak or peak <= 0:
        return 0.0
    return ring_fraction(20 * math.log10(min(1.0, float(peak))))


def ring_color(role) -> QColor:
    """A role's colour (theme.ROLE_COLORS), a colour itself, or None for no service (grey)."""
    if role is None:
        return QColor(TRACK)
    return QColor(ROLE_COLORS.get(role, role))


# A ring that is a control (the studio's record ring) reads its state from its track before
# anything fills it: ready, a step brighter than the grey track (halfway from TRACK to
# IDLE_RING); unable to act, dimmed into the ground as a disabled switch's track is.
READY_TRACK = theme.mix(TRACK, theme.IDLE_RING, .5)
DISABLED_TRACK = theme.mix(TRACK, theme.BG, .5)
# The record ring ready, as my voice everywhere else: a dark green track the voice's level
# fills in green (a step brighter under the pointer); red only while it records.
VOICE_TRACK = theme.mix(theme.VOICE, theme.BG, .78)
VOICE_TRACK_HOVER = theme.mix(theme.VOICE, theme.BG, .66)

# How a ring follows its level: an exponential ease toward it with no overshoot, quick up and
# slow down, as an Apple meter moves. ATTACK and RELEASE are time constants (seconds): a rise
# is 95% there in ~75 ms, a fall in ~330 ms. SWEEP is a deliberate fill (the record ring as a
# take starts), cubic ease-out. A ring within SETTLED of its level stops asking for frames.
ATTACK, RELEASE, SWEEP = 0.025, 0.11, 0.35
SETTLED = 0.002


def paint_ring(painter: QPainter, center: QPointF, size: int, fraction: float, role=None,
               track=None) -> None:
    """Draw an Activity-style ring: a thick, round-capped arc from twelve o'clock, clockwise,
    over a track of its own colour at 20%. role None draws the grey track only. track, a
    colour, replaces the track (READY_TRACK)."""
    stroke = RING_STROKES.get(size, max(2.0, size / 7))
    radius = (size - stroke) / 2
    rect = QRectF(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius)
    color = ring_color(role)
    if track is not None:
        track = QColor(track)
    else:
        track = QColor(color)
        if role is not None:
            track.setAlphaF(.2)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(track, stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
    painter.drawEllipse(rect)
    if role is not None and fraction > 0:
        painter.setPen(QPen(color, stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        span = -max(1.0, min(1.0, fraction) * 360) * 16
        if fraction >= 1:
            painter.drawEllipse(rect)
        else:
            painter.drawArc(rect, 90 * 16, round(span))
    painter.restore()


DOT = 8  # a list row's mark with no service: a filled grey dot inside the 14 px ring's box


def db_words(db) -> str:
    """A ring's reading in words, for its label and a screen reader."""
    if db is None:
        return "측정 없음"
    return "무음" if db <= -100 else f"{db:.0f} dB"


class Ring(QWidget):
    """A level ring (paint_ring) as a widget: Ring(44, "voice", name="내 목소리 레벨").

    set_db(db) shows a dBFS reading on the shared scale; set_role(role) recolours it (None:
    no service, a grey track). label=True writes the reading inside the ring in tabular
    figures (44 and 220 only). The accessible name says what it measures; the description
    says the reading.

    The arc sweeps to each new reading (ATTACK up, RELEASE down) on the shared clock, driven
    by the readings the meter tick already sends; set_fraction(f, sweep=True) fills it in one
    deliberate SWEEP instead. fraction is what is drawn now, target where it is going. With
    motion off, or off screen, the arc is set at once."""

    def __init__(self, size=44, role=None, name="", label=False, parent=None, dot=False):
        super().__init__(parent)
        if size not in RING_STROKES:
            raise ValueError(f"a ring is 14, 44 or 220 px, not {size}")
        self.size, self.role, self.label = size, role, label and size >= 44
        # dot: a list row's 14 px mark. With no service it is a filled grey dot, not an empty
        # ring (an empty ring beside a name reads as an unselected radio button).
        self.dot = dot and size == 14
        self.db, self.fraction, self.target = None, 0.0, 0.0
        self.track = None
        self._sweep = None  # (began, from, to) while a deliberate fill runs
        self._last = 0.0
        self.motion = Motion(self._step)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        if name:
            self.setAccessibleName(name)
        self.setAccessibleDescription(db_words(None))

    def sizeHint(self):
        return QSize(self.size, self.size)

    def set_db(self, db) -> None:
        if db == self.db:
            return
        self.db = db
        self.setAccessibleDescription(db_words(db))
        self.set_fraction(ring_fraction(db))
        if self.label:
            self.update()

    def set_fraction(self, fraction: float, sweep: bool = False) -> None:
        fraction = min(1.0, max(0.0, fraction))
        changed = abs(fraction - self.target) > 1e-4
        self.target = fraction
        if not moving(self):
            self._settle()
            return
        if sweep and changed:
            self._sweep = (time.monotonic(), self.fraction, fraction)
        elif changed:
            self._sweep = None  # a new reading takes over from a fill
        if self._sweep is None and abs(self.fraction - fraction) <= SETTLED:
            self._settle()
            return
        if not self.motion.isActive():
            self._last = time.monotonic()
            self.motion.start()

    def _settle(self) -> None:
        self._sweep = None
        self.motion.stop()
        self._show(self.target)

    def _show(self, value: float) -> None:
        if value != self.fraction:
            self.fraction = value
            self.update()

    def _step(self) -> None:
        if not moving(self):
            self._settle()
            return
        now = time.monotonic()
        if self._sweep is not None:
            began, start, end = self._sweep
            k = (now - began) / SWEEP
            value = start + (end - start) * ease_out(k)
            if k >= 1:
                self._sweep = None
        else:
            tau = ATTACK if self.target > self.fraction else RELEASE
            value = self.target + (self.fraction - self.target) * math.exp(-(now - self._last) / tau)
        self._last = now
        if self._sweep is None and abs(value - self.target) <= SETTLED:
            self._settle()
            return
        self._show(value)

    def hideEvent(self, event):
        super().hideEvent(event)
        self._settle()

    def set_role(self, role) -> None:
        if role != self.role:
            self.role = role
            self.update()

    def set_track(self, track) -> None:
        """A track colour of its own (READY_TRACK), or None for the role's."""
        if track != self.track:
            self.track = track
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QPointF(self.width() / 2, self.height() / 2)
        if self.dot and self.role is None:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.IDLE_RING))
            p.drawEllipse(center, DOT / 2, DOT / 2)
            p.end()
            return
        paint_ring(p, center, self.size, self.fraction, self.role, self.track)
        if self.label:
            number = "—" if self.db is None else "무음" if self.db <= -100 else f"{self.db:.0f}"
            big = self.size >= 220
            p.setPen(QColor(theme.WHITE if self.role else QUIET))
            p.setFont(theme.font(44 if big else 12, "semibold", tabular=True))
            box = QRectF(self.rect())
            if big:
                box.adjust(0, -14, 0, -14)
            p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), number)
            if big and self.db is not None and self.db > -100:
                p.setPen(QColor(QUIET))
                p.setFont(theme.font(15, "medium"))
                p.drawText(QRectF(self.rect()).adjusted(0, 46, 0, 46),
                           int(Qt.AlignmentFlag.AlignCenter), "dB")
        p.end()


class PlayState(QWidget):
    """Whether an app plays, as one form on every view (소리 길's 다른 앱 rows and 앱별 믹서's
    state column): the 14 px ring and the words. Playing, the ring is whole in apps blue and
    the words are apps blue lifted toward white (4.5:1 or more); waiting, muted or ended, the
    ring is a grey dot and the words secondary. A state that needs a look (증폭 중) or an
    error says so in its words' colour, yellow or red, while the ring still says whether it
    plays. The words keep one width (the widest of `words`), right-aligned, so the ring never
    moves when they change."""

    GAP = 8

    def __init__(self, words=("재생 중", "음소거", "대기"), parent=None):
        super().__init__(parent)
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(self.GAP)
        self.ring = Ring(14, None, dot=True)
        line.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignVCenter)
        self.words = QLabel("")
        self.words.setFont(theme.font(12, tabular=True))
        self.words.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.words.setFixedWidth(self.words_width(words))
        line.addWidget(self.words, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setFixedSize(self.width_for(words), 22)
        self.tone = None

    @staticmethod
    def words_width(words) -> int:
        metrics = QFontMetricsF(theme.font(12, tabular=True))
        return math.ceil(max(metrics.horizontalAdvance(w) for w in words)) + 4

    @classmethod
    def width_for(cls, words) -> int:
        """The whole width a PlayState saying `words` takes, so a column can be laid out to
        hold it before one is made (the words' width depends on the font found)."""
        return 14 + cls.GAP + cls.words_width(words)

    def text(self) -> str:
        return self.words.text()

    def show_state(self, text: str, playing: bool, tone: str = "") -> None:
        """text: 재생 중, 대기, 음소거, ...; playing: the sound is heard (the ring whole in
        apps blue); tone: "" (blue while playing, secondary otherwise), "check" or "error"."""
        tone = tone or ("play" if playing else "quiet")
        if tone != self.tone:
            self.tone = tone
            base = {"play": theme.CHROME, "check": theme.AMBER, "error": theme.RED}.get(tone)
            ink = theme.mix(base, theme.WHITE, .35) if base else QUIET
            self.words.setStyleSheet(f"color: {ink};")
        if self.words.text() != text:
            self.words.setText(text)
        self.ring.set_role(theme.CHROME if playing else None)
        self.ring.set_fraction(1.0 if playing else 0.0)
        self.setAccessibleName(text)


def section(text, parent=None) -> QLabel:
    """A section label (보기, 상태, a grouped list's header): 11 px semibold, secondary."""
    widget = QLabel(text, parent)
    polish(widget, kind="section")
    return widget


def separator(vertical=False, parent=None) -> QFrame:
    """A 1 px separator line in LINE."""
    line = QFrame(parent)
    line.setObjectName("Separator")
    if vertical:
        line.setFixedWidth(1)
    else:
        line.setFixedHeight(1)
    return line


class Card(QFrame):
    """A rounded card (radius 14, CARD with a 1 px EDGE). Lay its content out in card.body.
    set_flash tints it (or one of its parts, flash_rect) behind its content: Marks."""

    def __init__(self, parent=None, margins=(18, 16, 18, 16), spacing=10):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(spacing)
        self.flashes: dict = {}

    def set_flash(self, region, color, strength: float) -> None:
        if strength <= 0:
            if self.flashes.pop(region, None) is not None:
                self.update()
            return
        if self.flashes.get(region) != (color, strength):
            self.flashes[region] = (color, strength)
            self.update()

    def flash_rect(self, region) -> tuple[QRectF, float]:
        """Where a mark goes and its radius: the whole card inside its edge."""
        return QRectF(self.rect()).adjusted(1, 1, -1, -1), 13

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.flashes:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for region, (color, strength) in self.flashes.items():
            rect, radius = self.flash_rect(region)
            if rect is not None:
                paint_flash(p, rect, radius, color, strength)
        p.end()


class Group(QFrame):
    """A Settings-style grouped list: rows on one rounded CARD, a separator between rows
    inset from the left as macOS draws it.

        group = Group()
        row = group.add_row("기본 출력", control=combo, detail="음악 앱과 브라우저의 소리")
    """

    INSET = 14

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Group")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.rows: list[QWidget] = []
        self.list = QVBoxLayout(self)
        self.list.setContentsMargins(1, 1, 1, 1)
        self.list.setSpacing(0)

    def add_row(self, title="", control=None, detail="", lead=None) -> QWidget:
        """A row: an optional leading widget (a ring, a badge), the title with an optional
        secondary line under it, and a control at the right. Returns the row widget; its
        parts are row.title, row.detail and row.control."""
        if self.rows:
            rule = QWidget()
            rule_box = QHBoxLayout(rule)
            rule_box.setContentsMargins(self.INSET, 0, 0, 0)
            rule_box.addWidget(separator())
            self.list.addWidget(rule)
        row = QWidget()
        row.setMinimumHeight(44)
        line = QHBoxLayout(row)
        line.setContentsMargins(self.INSET, 8, self.INSET, 8)
        line.setSpacing(10)
        if lead is not None:
            line.addWidget(lead, 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(2)
        row.title = QLabel(title)
        row.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        words.addWidget(row.title)
        row.detail = QLabel(detail)
        polish(row.detail, tone="quiet", kind="small")
        row.detail.setWordWrap(True)
        row.detail.setVisible(bool(detail))
        words.addWidget(row.detail)
        line.addLayout(words, 1)
        row.control = control
        if control is not None:
            line.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        self.list.addWidget(row)
        self.rows.append(row)
        return row


def _blend(a: str, b: str, amount: float) -> QColor:
    return QColor(theme.mix(a, b, min(1.0, max(0.0, amount))))


def paint_switch(painter: QPainter, track: QRectF, knob: float, enabled: bool = True) -> None:
    """A Mac switch in track (38 x 22 at 1x): the track grey off, green on, its colour
    following the knob (0 off, 1 on); a white knob with a soft shadow. One that cannot be
    pressed is dimmed into the ground and its knob is IDLE_RING, never white: kept on, its
    green sinks far enough that it never reads as a running switch beside a live one."""
    off, on = (TRACK, theme.VOICE) if enabled else (theme.mix(TRACK, theme.BG, .5),
                                                     theme.mix(theme.VOICE, theme.BG, .78))
    unit = track.height() / 22
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_blend(off, on, knob))
    painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
    x = track.left() + (11 + 16 * knob) * unit
    y = track.top() + 11 * unit
    if enabled:
        painter.setBrush(QColor(0, 0, 0, 56))
        painter.drawEllipse(QPointF(x, y + .5 * unit), 9.6 * unit, 9.6 * unit)
        painter.setBrush(QColor(theme.WHITE))
    else:
        painter.setBrush(QColor(theme.IDLE_RING))
    painter.drawEllipse(QPointF(x, y), 9.2 * unit, 9.2 * unit)
    painter.restore()


class Switch(QCheckBox):
    """A green switch that shows the model's state. With an action, a click (or Space) runs
    it and leaves the knob where it is: the next render moves it to what really happened, so
    a switch never says on for something that failed to start. Without one it toggles as a
    plain QCheckBox. label_left puts the words before the switch, as a toolbar reads."""

    SLIDE = 0.15  # seconds the knob takes to cross; the track's colour crosses with it

    def __init__(self, text="", action=None, label_left=True, parent=None):
        super().__init__(text, parent)
        self.action = action
        self.setObjectName("Switch")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        if label_left:
            self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        if action is not None:
            self.clicked.connect(lambda *_: self.action())
        # The knob's place, 0 (off, left) to 1 (on, right), and the slide under way.
        self.knob = 0.0
        self._slide = None  # (began, from, to)
        self.motion = Motion(self._step)

    def nextCheckState(self):
        if self.action is None:
            super().nextCheckState()

    def _goal(self) -> float:
        return 1.0 if self.isChecked() else 0.0

    def showEvent(self, event):
        super().showEvent(event)
        # What changed while hidden is simply there.
        self._slide = None
        self.knob = self._goal()

    def _step(self) -> None:
        if self._slide is None or not moving(self):
            self._slide = None
            self.knob = self._goal()
            self.motion.stop()
            self.update()
            return
        began, start, end = self._slide
        k = (time.monotonic() - began) / self.SLIDE
        self.knob = start + (end - start) * ease_out(k)
        if k >= 1:
            self._slide = None
            self.knob = end
            self.motion.stop()
        self.update()

    def paintEvent(self, event):
        # The stylesheet keeps the indicator's size and draws the words; the track and knob
        # are drawn here so the knob can slide (the state changes in setChecked, which may
        # run with signals blocked: the paint notices the new state and starts the slide).
        goal = self._goal()
        aim = self._slide[2] if self._slide else self.knob
        if goal != aim:
            if moving(self):
                self._slide = (time.monotonic(), self.knob, goal)
                self.motion.start()
            else:
                self.knob = goal
        super().paintEvent(event)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        track = QRectF(self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_switch(painter, track, self.knob, self.isEnabled())
        if key_focus(self):
            focus_ring(painter, track.adjusted(-3, -3, 3, 3), track.height() / 2 + 3)
        painter.end()

    def show_state(self, on: bool, enabled: bool = True, why: str | None = None) -> None:
        """Show on/off and whether it can be pressed; why: what blocks it (set_why)."""
        if self.isChecked() != on:
            self.setChecked(on)
        if self.isEnabled() != enabled:
            self.setEnabled(enabled)
        if why is not None:
            set_why(self, why)
