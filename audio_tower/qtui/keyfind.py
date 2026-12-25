"""키 찾기: the key of the accompaniment Chrome plays, heard from Chrome alone (never the mic).

The owner presses 분석 시작 and plays the MR in Chrome. A worker thread (core.keyfind.Listener)
analyses Chrome's sound until the key settled: the same notes clearly best for the last
HOLD_SECONDS of music, at least LEAST_SECONDS heard, or MOST_SECONDS at the longest (silence and
pauses do not count). The page shows Chrome's level on the 220 px ring, what it is doing now
(finding, checking that the key holds, listening on because it is not sure yet), a bar of how
far the key has settled (it falls back when the key changes), the music heard and the 12 notes
filling in. From EARLY_SECONDS on, 지금 결과 보기 stops it with the answer so far, marked by how
sure it really is. When it ends by itself a short 띠링 plays on the device the owner hears
Chrome on (never the virtual mic). The stage turns to the answer: the key as the ring's figure (E♭
where the dB reading stood, 장조 where its unit sat), and beside it a title by how sure it is
(키를 찾았습니다, or 키가 아직 애매합니다), the key with the same notes, what the answer rests on (the settling bar where it stood while listening, full
when the key held, and the music heard), how sure it is (the ring's arc, closed for a key that
held, open where it got to for 애매함; and the words), and the buttons.

녹음실's 비트 키 follows along, through the studio's own popups exactly as the owner would pick:
크로매틱 the moment listening starts (the last song's key would pull this one's notes wrong),
then the key itself once it settled. 되돌리기 puts back the key from before 분석 시작, and so
does 취소; any other stop leaves 크로매틱. A doubtful key waits for 녹음실 비트 키에 넣기, and a key
the owner picks in 녹음실 meanwhile is kept. Ctrl+F starts it and stops it on this page. Leaving
the page does not stop it: it listens on and the answer waits for the owner's return, with no
띠링 and no popup on the other page.

Layout, one centred column, every box a fixed size (Nothing Moves):

    Chrome 반주
    ┌────────────────────────────────────────────────────────────┐
    │  ( ring )     title (20 px; 키를 찾았습니다 with an answer)  │
    │  ( -18 dB )   what to do (13 px, two lines)                │
    │  ( E♭ 장조 )  ━━━━━━━━━━━━──────  12.4초 들음              │
    │                         [지금 결과 보기] [분석 시작]       │
    │  caption                                                   │
    └────────────────────────────────────────────────────────────┘
    음 분포
    ┌────────────────────────────────────────────────────────────┐
    │  ▁ ▃ ▂ █ ▁ ▅ ▁ ▆ ▃ ▁ ▄ ▂   (C C♯ D E♭ ...)                   │
    └────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from ..words import say
from ..core import keyfind
from ..ui.routing import toward
from . import theme
from .app_mixer import Elided, Tag, Text, footnote, paint_tag, section, settings_page, typeset
from .kit import (
    ATTACK,
    RELEASE,
    SETTLED,
    Announcer,
    Card,
    Marks,
    Motion,
    Ring,
    db_words,
    first_stop,
    hand_keyboard,
    moving,
    paint_ring,
    pill,
    set_on,
)
from .theme import polish

EARLY = keyfind.EARLY_SECONDS
MOST = keyfind.MOST_SECONDS
POLL_MS = 100
# Music counted in the last HEARING seconds: the page says it is hearing it, else asks for it.
HEARING = 1.0
# A ring reading this low is Chrome playing nothing (the capture's silence), not a level.
SILENT_DB = -80.0

STAGE_HEIGHT = 300
CHART_HEIGHT = 190
RING_ZONE = 252  # the ring's column: the 220 px ring and its caption
# What to do: two fixed lines, the step on the first and what follows on the second. At
# rest each body is written as those two lines, so the block reads as one composition with
# the listening page's (where the settling bar takes the room under them).
BODY_LINES = 2
BUTTON_GAP = 18  # from the words' block to the buttons under it

# Words, in the order the owner meets them.
IDLE_TITLE = "Chrome 반주의 키를 찾습니다"
# What happens once it runs: the second line wherever the first says how to start.
THEN_LINE = "키가 확실해지면 녹음실 비트 키에 넣고 띠링 소리로 알려 드립니다."
IDLE_BODY = f"분석 시작을 누른 뒤 Chrome에서 반주를 재생하세요.\n{THEN_LINE}"
WAIT_TITLE = "Chrome에서 반주를 재생하세요"
WAIT_BODY = "소리가 나는 동안만 셉니다. 멈춘 동안은 기다립니다."
# While it hears music: finding a key, checking that it holds, or not sure yet.
FIND_TITLE = "키를 찾는 중"
# The footnote under the chart already says quiet parts do not count; the body does not.
FIND_BODY = ("찾는 동안 녹음실 비트 키는 크로매틱입니다. "
             "키가 확실해지면 넣고 띠링 소리로 알려 드립니다.")
CHECK_TITLE = "키를 확인하는 중"
CHECK_BODY = "같은 키가 이어지는지 확인하고 있습니다. 막대가 다 차면 띠링 소리로 알려 드립니다."
MORE_TITLE = "아직 확실하지 않아 더 듣는 중"
MOST_WORDS = f"{MOST / 60:.0f}분" if MOST >= 60 and MOST % 60 == 0 else f"{MOST:.0f}초"
MORE_BODY = (f"확실해지면 띠링 소리로 알려 드립니다. 음악을 {MOST_WORDS} 들어도 확실하지 않으면 "
             "그때까지 들은 결과를 보여 드립니다.")
MISSING_TITLE = "Chrome을 찾을 수 없습니다"
MISSING_BODY = f"Chrome을 열고 반주를 재생한 뒤 분석 시작을 누르세요.\n{THEN_LINE}"
CLOSED_TITLE = "Chrome이 닫혔습니다"
CLOSED_BODY = "Chrome에서 반주를 재생한 뒤 분석 시작을 누르세요.\n처음부터 다시 듣습니다."
RECORDING_TITLE = "녹음 중에는 분석할 수 없습니다"
RECORDING_BODY = "녹음이 MR을 받는 동안에는 Chrome 소리를 따로 들을 수 없습니다.\n녹음을 마친 뒤 누르세요."
RECORDING_WHY = "녹음을 마치면 분석할 수 있습니다."
ENGINE_TITLE = "키 찾기를 쓸 수 없습니다"
# The title says what cannot happen (the app's own engine is missing, not Chrome); the body
# names the cause once, then the fix. The start button's tooltip stands alone, so it says both.
ENGINE_BODY = "튠 엔진을 불러오지 못했습니다.\n앱을 다시 설치하세요."
ENGINE_WHY = "튠 엔진을 불러오지 못해 키 찾기를 쓸 수 없습니다. 앱을 다시 설치하세요."
NO_NOTES = "음을 찾지 못했습니다.\n반주의 다른 부분을 재생하고 다시 누르세요."
CANCELLED = "분석을 멈췄습니다.\n다시 누르면 처음부터 듣습니다."
# 취소 with a key in 녹음실 before 분석 시작: that key is back.
CANCELLED_BACK = "분석을 멈추고 녹음실 비트 키를 되돌렸습니다.\n다시 누르면 처음부터 듣습니다."
START, CANCEL = "분석 시작", "취소"
KEY = say("Ctrl+F")  # 분석 시작 and 취소 on this page (controller.run_shortcut)
START_TIP = f"Chrome에서 들리는 반주의 키를 찾습니다 ({KEY})"
CANCEL_TIP = f"분석을 멈춥니다 ({KEY})"
NOW = "지금 결과 보기"
NOW_TIP = ("지금까지 들은 것으로 결과를 봅니다. 확인을 마치기 전이면 애매함으로 표시되고, "
           "녹음실에는 넣기를 눌러야 들어갑니다.")
NOW_WHY = f"음악을 {EARLY:.0f}초 들은 뒤 누를 수 있습니다."
APPLY_TIP = "녹음실의 비트 키와 음계를 이 키로 바꿉니다"
AGAIN, APPLY, OPEN_STUDIO = "다시 분석", "녹음실 비트 키에 넣기", "녹음실 열기"
UNDO = "되돌리기"
UNDO_TIP = "녹음실 비트 키를 바꾸기 전으로 되돌립니다"
APPLY_WHY_ENGINE = "튠 엔진을 불러오지 못해 비트 키를 바꿀 수 없습니다."
APPLY_WHY_TUNING = "녹음실이 테이크에 튠을 적용하는 중입니다. 끝나면 넣을 수 있습니다."
SURE, UNSURE = "확실함", "애매함"
# The answer's title, by how sure it is, in the listening title's slot.
DONE_SURE, DONE_UNSURE = "키를 찾았습니다", "키가 아직 애매합니다"
# With an answer the ring no longer reads Chrome's level: its caption names what it holds.
RING_SETTLED = "키가 확실해진 정도"
# 같은 음 (the relative key), in plain words, on hover.
SAME_TIP = ("{relative}는 {key}와 같은 일곱 음을 씁니다. 중심이 되는 음만 다릅니다.")
CHART_EMPTY = "분석을 시작하면 Chrome 반주에서 들리는 12음이 여기 채워집니다."
CHART_WAIT = "Chrome 반주가 들리면 12음이 여기 채워집니다."
FOOTNOTE = "Chrome 소리만 듣습니다. 마이크 소리는 쓰지 않고, 조용한 구간은 세지 않습니다."
BUSY_STATES = ("starting", "recording", "saving")  # the MR capture holds the one loopback


def seconds_text(seconds: float) -> str:
    """The music heard, in tabular figures: 12.4초 들음 under a minute, then minutes and
    seconds (2분 41초 들음), up to MOST (4분 00초 들음): the widest it says (READOUT_WIDEST)."""
    seconds = min(max(seconds, 0.0), MOST)
    if seconds < 60:
        # Cut, not rounded, so 59.97 never reads 60.0초 a moment before 1분 00초.
        return f"{math.floor(seconds * 10 + 1e-6) / 10:.1f}초 들음"
    whole = int(seconds)
    return f"{whole // 60}분 {whole % 60:02d}초 들음"


# The readout's fixed slot is as wide as the widest it can say, so nothing beside it moves.
READOUT_WIDEST = (seconds_text(59.9), seconds_text(MOST))


def confidence(result: keyfind.KeyResult):
    """(words, tag kind, the line beside it) for a result, in plain words. 확실함 only for
    a settled answer (the same notes held, keyfind.Settling). A sure answer shows no tag
    (kind None): the key in the ring and its title (DONE_SURE) already say it, a confidence names no sound
    so it takes no role hue, and a grey capsule reads as 제외 or 대기 on the other views. Only
    애매함 is a tag, in the yellow of what the owner should check."""
    if not result.settled:
        if result.sure:  # clear now, but stopped before it held long enough
            return UNSURE, "check", f"확인을 다 마치지 못했습니다. 다음 후보: {result.alternative_name}."
        return UNSURE, "check", f"다음 후보: {result.alternative_name}. 한 번 더 분석해 보세요."
    # The relative key already sits under the key as 같은 음, so the line names the next key
    # with other notes (alternative), never the relative again.
    return SURE, None, f"다음 후보 {result.alternative_name}보다 뚜렷합니다."


def done_title(result: keyfind.KeyResult) -> str:
    """The answer's title: 키를 찾았습니다 for a key that held, 키가 아직 애매합니다 (as its
    애매함 tag) for one that did not."""
    return DONE_SURE if confidence(result)[1] is None else DONE_UNSURE


# --- key names with drawn accidentals -------------------------------------------------------
# Pretendard has no ♭ or ♯; Windows would borrow them from two other fonts at two weights. The
# key names draw them as paths on the font's own cap height and stroke instead.
ACCIDENTALS = "♭♯"


def _accidental_size(font: QFont):
    metrics = QFontMetricsF(font)
    cap = metrics.capHeight()
    stroke = max(1.0, font.pixelSize() * (0.085 if font.weight() >= QFont.Weight.DemiBold else 0.07))
    return cap, stroke


def _accidental_width(char: str, font: QFont) -> float:
    cap, stroke = _accidental_size(font)
    return (0.5 * cap if char == "♭" else 0.62 * cap) + stroke + 0.16 * cap


def key_text_width(text: str, font: QFont) -> float:
    metrics = QFontMetricsF(font)
    return sum(_accidental_width(c, font) if c in ACCIDENTALS else metrics.horizontalAdvance(c)
               for c in text)


def draw_key_text(p: QPainter, rect: QRectF, text: str, font: QFont, color, align) -> None:
    """text in rect (left or centred, vertically centred), ♭ and ♯ drawn as paths."""
    metrics = QFontMetricsF(font)
    width = key_text_width(text, font)
    x = rect.left() + ((rect.width() - width) / 2 if align & Qt.AlignmentFlag.AlignHCenter else 0)
    if align & Qt.AlignmentFlag.AlignBottom:
        baseline = rect.bottom() - metrics.descent()
    else:
        baseline = rect.top() + (rect.height() + metrics.ascent() - metrics.descent()) / 2
    cap, stroke = _accidental_size(font)
    p.save()
    p.setFont(font)
    p.setPen(QColor(color))
    run = ""
    for char in text + "\0":
        if char not in ACCIDENTALS and char != "\0":
            run += char
            continue
        if run:
            p.drawText(QPointF(x, baseline), run)
            x += metrics.horizontalAdvance(run)
            run = ""
        if char == "\0":
            break
        pen = QPen(QColor(color), stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap,
                   Qt.PenJoinStyle.RoundJoin)
        left = x + 0.08 * cap + stroke / 2
        if char == "♭":
            # A stem from above the caps to the baseline, and a bowl on its lower half.
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            top = baseline - 1.22 * cap
            p.drawLine(QPointF(left, top), QPointF(left, baseline))
            bowl = QPainterPath(QPointF(left, baseline - 0.52 * cap))
            bowl.cubicTo(QPointF(left + 0.30 * cap, baseline - 0.72 * cap),
                         QPointF(left + 0.62 * cap, baseline - 0.50 * cap),
                         QPointF(left + 0.40 * cap, baseline - 0.24 * cap))
            bowl.cubicTo(QPointF(left + 0.28 * cap, baseline - 0.10 * cap),
                         QPointF(left + 0.10 * cap, baseline - 0.02 * cap),
                         QPointF(left, baseline))
            p.drawPath(bowl)
        else:
            # Two stems, two heavier bars rising to the right.
            p.setPen(pen)
            w = 0.62 * cap
            for dx, rise in ((0.18, 0.06), (0.44, 0.0)):
                stem_x = left + dx * cap
                p.drawLine(QPointF(stem_x, baseline - 1.12 * cap + rise * cap),
                           QPointF(stem_x, baseline + 0.12 * cap + rise * cap))
            bar = QPen(QColor(color), stroke * 1.45, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
            p.setPen(bar)
            for y in (0.70, 0.30):
                p.drawLine(QPointF(left - 0.02 * cap, baseline - y * cap + 0.08 * cap),
                           QPointF(left + w, baseline - y * cap - 0.08 * cap))
        x += _accidental_width(char, font)
    p.restore()


class KeyLabel(QWidget):
    """One line of a key name (E♭장조) at a fixed height, accidentals drawn."""

    def __init__(self, size, weight="semibold", color=theme.WHITE, name=""):
        super().__init__()
        self.text, self.color = "", color
        self.key_font = theme.font(size, weight)
        self.setFixedHeight(round(QFontMetricsF(self.key_font).height()) + 2)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if name:
            self.setAccessibleName(name)

    def set_text(self, text: str) -> None:
        if text != self.text:
            self.text = text
            self.setAccessibleDescription(text)
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_key_text(p, QRectF(self.rect()), self.text, self.key_font, self.color,
                      Qt.AlignmentFlag.AlignLeft)
        p.end()


class KeyRing(Ring):
    """The stage's 220 px ring. While listening it reads Chrome's level like every ring; with
    an answer the key is its figure: the tonic where the dB reading stands (44 px, ♭ and ♯
    drawn), 장조 or 단조 where its unit sits (15 px, quiet).

    With an answer the arc stops being a level and holds how settled the key is (the settling
    bar's fraction), in Chrome's blue: a key that held to the end closes the ring, one stopped
    short leaves it open where it got to, so an 애매함 answer looks unfinished before a word
    is read. The arc sweeps there in one deliberate fill (SWEEP) as the answer arrives."""

    def __init__(self):
        super().__init__(220, None, name="Chrome 레벨", label=True)
        self.text = ""
        self.settled = None  # with an answer: how settled its key is, 0 to 1
        self.sure = False

    def set_text(self, text: str) -> None:
        if text != self.text:
            self.text = text
            if not text:
                self.settled = None
                self.set_fraction(0.0 if self.db is None else self.target)
            self.setAccessibleName("찾은 키" if text else "Chrome 레벨")
            self.setAccessibleDescription(self._said())
            self.update()

    def set_answer(self, text: str, settled: float, sure: bool) -> None:
        """The key as the figure, the arc filled to settled (1.0 closes the ring); sure is
        said to a screen reader with the key (E♭장조, 확실함)."""
        settled = min(1.0, max(0.0, settled))
        self.sure = sure
        arriving = self.settled is None or not self.text
        self.set_text(text)
        self.db, self.settled = None, settled
        self.set_role("chrome")
        self.set_fraction(settled, sweep=arriving)
        self.setAccessibleDescription(self._said())

    def _said(self) -> str:
        if not self.text:
            return db_words(self.db)
        if self.settled is None:
            return self.text
        return f"{self.text}, {SURE if self.sure else UNSURE}"

    def set_db(self, db) -> None:
        if self.text:  # the answer holds the arc; a level no longer moves it
            return
        super().set_db(db)

    def paintEvent(self, event):
        if not self.text:
            super().paintEvent(event)
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_ring(p, QPointF(self.width() / 2, self.height() / 2), self.size, self.fraction,
                   self.role, self.track)
        tonic, mode = self.text[:-2], self.text[-2:]  # E♭ and 장조, as a reading and its unit
        draw_key_text(p, QRectF(self.rect()).adjusted(0, -14, 0, -14), tonic,
                      theme.font(44, "semibold"), theme.WHITE,
                      Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        p.setPen(QColor(theme.QUIET))
        p.setFont(theme.font(15, "medium"))
        p.drawText(QRectF(self.rect()).adjusted(0, 46, 0, 46), int(Qt.AlignmentFlag.AlignCenter),
                   mode)
        p.end()


class ChromeFeed:
    """Chrome's sound for 키 찾기 from the DLL's one loopback: through the Chrome share's tap
    while the share runs (it already holds the loopback), else from a process-loopback
    capture of Chrome alone. start, follow and stop run on the UI thread, read on the
    listener's; the lock keeps a switch from meeting a read."""

    def __init__(self, stereo, make_capture):
        self.stereo, self.make_capture = stereo, make_capture
        self.capture = None
        self.mode = None  # "share", "own" or None
        self.blocks: deque = deque()
        self.lock = threading.Lock()

    def start(self) -> None:
        """Raises OSError when Chrome has no window to capture."""
        with self.lock:
            if getattr(self.stereo, "active", False):
                self._tap()
            else:
                self._own()

    def _tap(self) -> None:
        self.stereo.tap = self.blocks.append
        self.mode = "share"

    def _own(self) -> None:
        capture = self.make_capture()
        capture.start()
        self.capture, self.mode = capture, "own"

    def follow(self) -> None:
        """The share stopped (모두 중지): carry on with a capture of our own. Runs after the
        share released the loopback, on the same thread, so the two never overlap."""
        if self.mode == "share" and not self.stereo.active:
            with self.lock:
                self._untap()
                self.mode = None
                self._own()

    def _untap(self) -> None:
        if getattr(self.stereo, "tap", None) == self.blocks.append:
            self.stereo.tap = None
        self.blocks.clear()

    def read(self) -> bytes:
        with self.lock:
            if self.mode == "own":
                return self.capture.read()
            if self.mode == "share":
                chunks = []
                while True:
                    try:
                        chunks.append(self.blocks.popleft())
                    except IndexError:
                        break
                return b"".join(chunks)
            return b""

    def alive(self) -> bool:
        if self.mode == "own":
            return bool(self.capture.alive())
        return self.mode == "share"

    @property
    def via_share(self) -> bool:
        return self.mode == "share"

    def stop(self) -> None:
        with self.lock:
            self._untap()
            capture, self.capture, self.mode = self.capture, None, None
        if capture is not None:
            capture.stop()


class Progress(QWidget):
    """How far the key has settled (keyfind.Progress.fraction): a thin track filling in
    Chrome's blue, falling back when the key changes. Not time: it is full when it ends."""

    HEIGHT = 20
    TRACK = 4

    def __init__(self):
        super().__init__()
        self.fraction = 0.0
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("키가 확실해진 정도")
        self.setToolTip("키가 확실해진 정도입니다. 다 차면 분석이 끝납니다.")

    def set_fraction(self, fraction: float) -> None:
        fraction = min(1.0, max(0.0, fraction))
        if abs(fraction - self.fraction) > 1e-4:
            self.fraction = fraction
            self.setAccessibleDescription(f"{round(fraction * 100)}%")
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        y = (self.height() - self.TRACK) / 2
        track = QRectF(0, y, self.width(), self.TRACK)
        radius = self.TRACK / 2
        p.setBrush(QColor(theme.TRACK))
        p.drawRoundedRect(track, radius, radius)
        if self.fraction > 0:
            p.setBrush(QColor(theme.CHROME))
            p.drawRoundedRect(QRectF(0, y, max(self.TRACK, self.width() * self.fraction), self.TRACK),
                              radius, radius)
        p.end()


class NoteBars(QWidget):
    """The 12 pitch classes heard, C to B, each bar as tall as its share of the strongest.
    Listening, every bar is Chrome's blue; with an answer the key's seven notes stay blue and
    the others turn grey (and their names quiet), the tonic's name in white semibold. Bars
    ease to new values on the shared clock (ring timings), at once without motion."""

    LABEL = 22  # the note names' row (the tonic's capsule fills it)
    TOP = 6
    GAP = 6  # between the bars and their names

    def __init__(self):
        super().__init__()
        self.values = [0.0] * 12  # drawn now, 0..1
        self.targets = [0.0] * 12
        self.scale_notes: set[int] | None = None  # the answer's notes, or None while listening
        self.tonic: int | None = None
        self.empty = True
        self.caption = CHART_EMPTY  # what an empty chart says
        self._last = 0.0
        self.motion = Motion(self._step)
        self.setAccessibleName("음 분포")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def show_chroma(self, chroma, key=None) -> None:
        top = max(chroma) if chroma else 0.0
        self.empty = top <= 0
        targets = [v / top for v in chroma] if top > 0 else [0.0] * 12
        if key is None:
            self.scale_notes, self.tonic = None, None
        else:
            tonic, minor = key
            steps = (0, 2, 3, 5, 7, 8, 10) if minor else (0, 2, 4, 5, 7, 9, 11)
            self.scale_notes, self.tonic = {(tonic + s) % 12 for s in steps}, tonic
        ranked = sorted(range(12), key=lambda i: -chroma[i]) if top > 0 else []
        self.setAccessibleDescription(", ".join(
            f"{keyfind.SHOWN[i]} {round(100 * chroma[i] / sum(chroma))}%" for i in ranked[:4])
            if ranked else self.caption)
        self.targets = targets
        if not moving(self) or top <= 0:
            # An emptied chart (a new analysis, a stop, no Chrome) clears at once: a bar
            # easing down would read as a note heard where the chart says nothing is.
            self.values = list(targets)
            self.motion.stop()
        elif not self.motion.isActive():
            self._last = time.monotonic()
            self.motion.start()
        self.update()

    def _step(self) -> None:
        if not moving(self):
            self.values = list(self.targets)
            self.motion.stop()
            self.update()
            return
        now = time.monotonic()
        dt = now - self._last
        self._last = now
        settled = True
        for i, (value, goal) in enumerate(zip(self.values, self.targets, strict=True)):
            tau = ATTACK if goal > value else RELEASE
            value = goal + (value - goal) * math.exp(-dt / tau)
            if abs(value - goal) <= SETTLED:
                value = goal
            else:
                settled = False
            self.values[i] = value
        if settled:
            self.motion.stop()
        self.update()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.values = list(self.targets)
        self.motion.stop()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        column = width / 12
        bar = min(40.0, column * 0.56)
        area = height - self.LABEL - self.TOP - self.GAP
        radius = min(6.0, bar / 2)
        track = QColor(theme.WHITE)
        track.setAlphaF(.05)
        names = theme.font(13, "medium")
        bold = theme.font(13, "semibold")
        for i in range(12):
            x = column * i + (column - bar) / 2
            if not self.empty:
                # Empty, the chart is its sentence over the note names: no tracks under it.
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(track)
                p.drawRoundedRect(QRectF(x, self.TOP, bar, area), radius, radius)
            in_key = self.scale_notes is None or i in self.scale_notes
            h = area * self.values[i]
            if h > 0.5:
                p.setBrush(QColor(theme.CHROME if in_key else theme.TRACK))
                p.drawRoundedRect(QRectF(x, self.TOP + area - h, bar, h), min(radius, h / 2),
                                  min(radius, h / 2))
            tonic = i == self.tonic
            if tonic:
                # The key's tonic: its name on a raised capsule, as a chosen segment sits.
                plate = QColor(theme.WHITE)
                plate.setAlphaF(.14)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(plate)
                pill_w = max(30.0, key_text_width(keyfind.SHOWN[i], bold) + 16)
                p.drawRoundedRect(QRectF(column * i + (column - pill_w) / 2,
                                         height - self.LABEL, pill_w, self.LABEL),
                                  self.LABEL / 2, self.LABEL / 2)
            draw_key_text(p, QRectF(column * i, height - self.LABEL, column, self.LABEL),
                          keyfind.SHOWN[i], bold if tonic else names,
                          theme.WHITE if tonic else theme.TEXT if in_key else theme.QUIET,
                          Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        if self.empty:
            p.setFont(theme.font(13))
            p.setPen(QColor(theme.QUIET))
            p.drawText(QRectF(0, self.TOP, width, area), int(Qt.AlignmentFlag.AlignCenter),
                       self.caption)
        p.end()


def _title(size, weight="semibold", tone=None) -> QLabel:
    label = QLabel("")
    typeset(label, size, weight)
    if tone:
        polish(label, tone=tone)
    return label


class KeyFinder:
    """The page. desk is the console: desk.app (the controller), desk.stereo (the Chrome
    share), desk.chrome_capture (a factory, or None without the engine), desk.chime() and
    desk.show_studio()."""

    def __init__(self, desk):
        self.desk = desk
        self.state = "idle"  # idle, listening, missing, done, applied
        self.note = ""  # why the last listening stopped, said while idle
        self.missing = (MISSING_TITLE, MISSING_BODY)
        self.result: keyfind.KeyResult | None = None
        # 녹음실's 비트 키 popups (key, scale) that 되돌리기 puts back.
        self.before: tuple[int, int] | None = None
        # The same popups as 분석 시작 found them, once it turned them to 크로매틱.
        self.studio_key: tuple[int, int] | None = None
        self.undone = ""  # said once 되돌리기 put the studio's key back
        self.listener: keyfind.Listener | None = None
        self.feed: ChromeFeed | None = None
        self.away = False  # another page is on screen: listening goes on, without the 띠링
        self.unseen = False  # an answer that came while away, until the page is shown
        self.heard_at = 0.0  # when the music heard last grew
        self.heard = 0.0
        # How far the key had settled when the answer came (its bar on the answer page).
        self.settled_at_end = 0.0
        self.progress_now = keyfind.Progress()  # the listener's, as of the last poll
        self.frame, self.scroller, column = settings_page()
        self.timer = QTimer(self.frame)  # dies with the page, never after the application
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.poll)
        self.tops: list[QWidget] = []  # the two pages' word blocks (see _stage)
        section(column, "Chrome 반주", first=True)
        column.addWidget(self._stage())
        section(column, "음 분포")
        chart = Card(margins=(24, 18, 24, 14))
        chart.setFixedHeight(CHART_HEIGHT)
        self.bars = NoteBars()
        chart.body.addWidget(self.bars)
        column.addWidget(chart)
        column.addSpacing(8)
        column.addWidget(footnote(FOOTNOTE))
        column.addStretch(1)
        # The title as it changes (Chrome에서 반주를 재생하세요, 키를 확인하는 중) and the answer
        # are read out to a screen reader once they hold; sighted, the page shows them.
        self.reader = Announcer(self.title)
        self.flash = Marks(self.frame)  # what F1's guide points at (land)
        self.update()

    def land(self, keyed=False):
        """F1's 반주 키를 모르겠어요 opened this page: the Chrome 반주 card is marked in apps
        blue (Chrome's colour), so the eye lands on 분석 시작; chosen from the keyboard, the
        button takes the keyboard."""
        self.scroller.ensureWidgetVisible(self.stage, 0, 24)
        self.flash.play({(self.stage, None): theme.CHROME})
        if keyed:
            hand_keyboard(self.start_button if self.start_button.isEnabled()
                          else first_stop(self.stage))

    # --- building --------------------------------------------------------------------------
    def _stage(self) -> QWidget:
        card = self.stage = Card(margins=(24, 24, 28, 24))
        card.setFixedHeight(STAGE_HEIGHT)
        row = QHBoxLayout()
        row.setSpacing(32)
        card.body.addLayout(row)

        zone = QWidget()
        zone.setFixedWidth(RING_ZONE)
        ring_column = QVBoxLayout(zone)
        ring_column.setContentsMargins(0, 0, 0, 0)
        ring_column.setSpacing(10)
        self.ring = KeyRing()
        ring_column.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignHCenter)
        self.caption = Elided(tone="quiet", size=13, weight="medium")
        self.caption.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.caption.setFixedHeight(QFontMetrics(self.caption.font()).lineSpacing() + 2)
        ring_column.addWidget(self.caption)
        ring_column.addStretch(1)
        row.addWidget(zone)

        self.pages = QStackedWidget()
        self.pages.setObjectName("Stage")
        self.pages.setStyleSheet("QStackedWidget#Stage { background: transparent; }")
        self.pages.addWidget(self._listen_page())
        self.pages.addWidget(self._result_page())
        # Both pages' words sit in one fixed block (the taller page's), so the buttons under
        # it share one line on both and come right after the words, not at the card's foot.
        block = max(top.sizeHint().height() for top in self.tops)
        for top in self.tops:
            top.setFixedHeight(block)
        row.addWidget(self.pages, 1)
        return card

    def _top(self, page_box: QVBoxLayout) -> QVBoxLayout:
        """A page's words: a block made as tall as the other page's (see _stage)."""
        top = QWidget()
        box = QVBoxLayout(top)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        page_box.addWidget(top)
        self.tops.append(top)
        return box

    def _listen_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 6, 0, 0)
        outer.setSpacing(0)
        box = self._top(outer)
        self.title = Elided(size=20, weight="semibold")
        self.title.setFixedHeight(QFontMetrics(self.title.font()).lineSpacing() + 4)
        box.addWidget(self.title)
        box.addSpacing(8)
        self.body = Text("", tone="quiet", size=13)
        self.body.setWordWrap(True)
        self.body.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.body.setFixedHeight(QFontMetrics(theme.font(13)).lineSpacing() * BODY_LINES + 4)
        box.addWidget(self.body)
        # The music heard sits right under what to do.
        box.addSpacing(10)
        line = QHBoxLayout()
        line.setSpacing(14)
        self.progress = Progress()
        line.addWidget(self.progress, 1)
        self.readout = QLabel(seconds_text(0))
        typeset(self.readout, 13, "semibold", tabular=True)
        metrics = QFontMetrics(self.readout.font())
        self.readout.setFixedWidth(max(metrics.horizontalAdvance(t) for t in READOUT_WIDEST) + 8)
        self.readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.readout.setAccessibleName("들은 음악")
        line.addWidget(self.readout)
        # Blank until a run starts (before the first, after one ends, with no Chrome or when
        # blocked): an empty track and 0.0초 would promise a run. The row keeps its room, so
        # nothing under it moves.
        for part in (self.progress, self.readout):
            keep = part.sizePolicy()
            keep.setRetainSizeWhenHidden(True)
            part.setSizePolicy(keep)
        box.addLayout(line)
        box.addStretch(1)
        outer.addSpacing(BUTTON_GAP)
        # The buttons sit under the words, at the right, in fixed slots shared with the result page:
        # the second slot, then the last one, where the default goes. 분석 시작 is the default
        # and turns into 취소 in its own place; 지금 결과 보기 waits beside it.
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.now_button = pill(NOW, self.show_now)
        self.now_button.setToolTip(NOW_TIP)
        self.now_button.setFixedWidth(self._slot_width())
        keep = self.now_button.sizePolicy()
        keep.setRetainSizeWhenHidden(True)  # idle, its slot keeps its room
        self.now_button.setSizePolicy(keep)
        self.now_button.hide()
        buttons.addWidget(self.now_button)
        self.start_button = pill(START, self.toggle, role="paper", on=True)
        self.start_button.setToolTip(START_TIP)
        self.start_button.setFixedWidth(self._slot_width())
        buttons.addWidget(self.start_button)
        outer.addLayout(buttons)
        outer.addStretch(1)
        return page

    def _slot_width(self) -> int:
        """One width for both button slots on both pages, from the widest words lit
        (semibold), so a swap of words or of the lit button moves nothing."""
        metrics = QFontMetrics(theme.font(13, "semibold"))
        texts = (START, CANCEL, NOW, AGAIN, APPLY, OPEN_STUDIO)
        return max(metrics.horizontalAdvance(t) for t in texts) + 32

    def _result_page(self) -> QWidget:
        # The answer itself is the ring's figure; this column sits on the listening page's
        # lines: its title (DONE_SURE or DONE_UNSURE) in the title's slot, the buttons on the
        # same line under the words.
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 6, 0, 0)
        outer.setSpacing(0)
        box = self._top(outer)
        self.done_label = Elided(size=20, weight="semibold")
        self.done_label.setFixedHeight(QFontMetrics(self.done_label.font()).lineSpacing() + 4)
        self.done_label.configure(text=DONE_SURE)
        box.addWidget(self.done_label)
        box.addSpacing(8)
        self.same_label = KeyLabel(15, "medium", theme.QUIET, name="같은 음을 쓰는 키")
        box.addWidget(self.same_label)
        # What the answer rests on, on the listening page's own line: the bar the owner
        # watched fill stays where it was (full when the key held to the end, as far as it
        # got when stopped early) with the music heard beside it, so 확실함 reads as "heard
        # enough" and 애매함 shows how short it fell.
        box.addSpacing(self.body.maximumHeight() + 10 - self.same_label.maximumHeight())
        line = QHBoxLayout()
        line.setSpacing(14)
        self.basis = Progress()
        self.basis.setAccessibleName("결과의 근거: 키가 확실해진 정도")
        line.addWidget(self.basis, 1)
        self.basis_readout = QLabel(seconds_text(0))
        typeset(self.basis_readout, 13, "semibold", tabular=True)
        polish(self.basis_readout, tone="quiet")
        self.basis_readout.setFixedWidth(self.readout.maximumWidth())
        self.basis_readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.basis_readout.setAccessibleName("결과까지 들은 음악")
        line.addWidget(self.basis_readout)
        box.addLayout(line)
        box.addSpacing(8)
        sure = QHBoxLayout()
        sure.setSpacing(10)
        # 애매함 only. A sure key shows no tag and its line starts on the column's edge, under
        # its title; the row keeps the tag's height either way, so nothing under it moves.
        self.tag = Tag()
        sure.addWidget(self.tag)
        self.sure_line = Elided(tone="quiet", size=13)
        self.sure_line.setFixedHeight(Tag.HEIGHT)
        sure.addWidget(self.sure_line, 1)
        box.addLayout(sure)
        # Said once 녹음실 took the key, just over the buttons; the line keeps its height before.
        box.addSpacing(8)
        self.applied_line = Elided(size=13, weight="medium")
        self.applied_line.setFixedHeight(QFontMetrics(self.applied_line.font()).lineSpacing() + 2)
        box.addWidget(self.applied_line)
        box.addStretch(1)
        outer.addSpacing(BUTTON_GAP)
        # The listening page's two slots, plus 되돌리기 before them once 녹음실 took the key
        # (its room is kept until then). The last slot holds the lit default: a sure key's
        # 넣기 (녹음실 열기 once in), a doubtful key's 다시 분석. So the two actions trade
        # slots by how sure the key is; the slots themselves never move or resize.
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.undo_button = pill(UNDO, self.undo)
        self.undo_button.setToolTip(UNDO_TIP)
        self.undo_button.setFixedWidth(self._slot_width())  # a slot like the two beside it
        keep = self.undo_button.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        self.undo_button.setSizePolicy(keep)
        self.undo_button.hide()
        buttons.addWidget(self.undo_button)
        self.second_button = pill(AGAIN, lambda: self._press(self.second_button))
        self.last_button = pill(APPLY, lambda: self._press(self.last_button), role="paper",
                                on=True)
        for button in (self.second_button, self.last_button):
            button.setFixedWidth(self._slot_width())
            buttons.addWidget(button)
        self.again_button, self.apply_button = self.second_button, self.last_button
        outer.addLayout(buttons)
        outer.addStretch(1)
        return page

    # --- what blocks it -------------------------------------------------------------------
    def blocked(self):
        """(title, body, why) when analysis cannot start now, else None."""
        desk, app = self.desk, self.desk.app
        if desk.chrome_capture is None:
            return ENGINE_TITLE, ENGINE_BODY, ENGINE_WHY
        if app.state in BUSY_STATES:
            return RECORDING_TITLE, RECORDING_BODY, RECORDING_WHY
        return None

    def apply_why(self) -> str:
        app = self.desk.app
        if not app.autotune_ready:
            return APPLY_WHY_ENGINE
        if app.state == "tuning":
            return APPLY_WHY_TUNING
        return ""

    # --- actions ----------------------------------------------------------------------------
    def toggle(self):
        if self.state == "listening":
            self.cancel(CANCELLED_BACK if self._put_back() else CANCELLED)
        else:
            self.start()

    def start(self):
        if self.state == "listening" or self.blocked():
            return
        self.result, self.note, self.before, self.undone = None, "", None, ""
        self.unseen, self.studio_key = False, None
        gone = getattr(getattr(self.desk.app, "view", None), "key_answer_gone", None)
        if gone is not None:
            gone()  # a key put in 녹음실 before now has no answer here to go back to
        feed = ChromeFeed(self.desk.stereo, self.desk.chrome_capture)
        try:
            feed.start()
        except OSError:
            feed.stop()
            self.state, self.missing = "missing", (MISSING_TITLE, MISSING_BODY)
            self.bars.show_chroma([0.0] * 12)
            self.update()
            return
        self.feed = feed
        self.listener = keyfind.Listener(feed.read)
        self.listener.start()
        self.state = "listening"
        self.heard, self.heard_at = 0.0, time.monotonic()
        self.progress_now = keyfind.Progress()
        self.bars.show_chroma([0.0] * 12)
        self._go_chromatic()
        self.timer.start()
        self.update()

    def _go_chromatic(self):
        """녹음실's 비트 키 to 크로매틱 while it listens, once per run. A take being tuned locks
        the popups: poll tries again until it ends."""
        view = getattr(self.desk.app, "view", None)
        if self.studio_key is not None or view is None or self.apply_why():
            return
        self.studio_key = (view.key_box.current(), view.scale_box.current())
        if self.desk.app.autotune_key is not None:
            self._pick(0, self.studio_key[1], None)

    def _still_chromatic(self) -> bool:
        """녹음실 is as _go_chromatic left it: no key picked there since."""
        return self.studio_key is not None and self.desk.app.autotune_key is None

    def _put_back(self) -> bool:
        """취소: the key 분석 시작 took out of 녹음실 goes back in; True when there was one."""
        if not self._still_chromatic() or self.studio_key[0] <= 0 or self.apply_why():
            return False
        key_index, scale_index = self.studio_key
        return self._pick(key_index, scale_index, (key_index - 1, scale_index == 0))

    def _release(self):
        self.timer.stop()
        listener, self.listener = self.listener, None
        if listener is not None:
            listener.stop()
        feed, self.feed = self.feed, None
        if feed is not None:
            feed.stop()
        return listener

    def cancel(self, note=""):
        """Stop listening (cancel, a take or the share needing the loopback)."""
        if self.state != "listening":
            return False
        self._release()
        self.state, self.note = "idle", note
        self.bars.show_chroma([0.0] * 12)
        self.update()
        return True

    def leave(self):
        """Another page is shown: listening goes on, and the answer waits here."""
        self.away = True

    def arrive(self):
        self.away = self.unseen = False

    def mark(self):
        """What the sidebar's 키 찾기 row shows while another page is on screen: ("listening",
        how far the key has settled), ("answer", 1.0) for an answer not seen yet, or
        (None, 0.0)."""
        if not self.away:
            return None, 0.0
        if self.state == "listening":
            return "listening", self.progress_now.fraction
        if self.unseen and self.state in ("done", "applied"):
            return "answer", 1.0
        return None, 0.0

    def close(self):
        self._release()

    def show_now(self):
        """지금 결과 보기: stop with the answer so far, once EARLY seconds of music were heard.
        It is marked by how sure it really is (애매함 unless it had settled)."""
        if self.state != "listening" or self.listener is None or self.heard < EARLY:
            return False
        self._finish(chime=False)
        return True

    def poll(self):
        """While listening: the level, the music heard, the notes; then the answer."""
        listener, feed = self.listener, self.feed
        if self.state != "listening" or listener is None or feed is None:
            self.timer.stop()
            return
        try:
            feed.follow()
        except OSError:
            self._lost()
            return
        if listener.error is not None or (not listener.finished and not feed.alive()):
            self._lost()
            return
        self._go_chromatic()
        seconds, _level, chroma = listener.snapshot()
        if seconds > self.heard:
            self.heard, self.heard_at = seconds, time.monotonic()
        self.progress_now = listener.progress()
        if listener.finished and not listener.running:
            self._finish()
            return
        self.bars.show_chroma(list(chroma))
        self.update()

    def _lost(self):
        self._release()
        self.state, self.missing = "missing", (CLOSED_TITLE, CLOSED_BODY)
        self.bars.show_chroma([0.0] * 12)
        self.update()

    def _finish(self, chime=True):
        """The answer: the listener ended by itself (the 띠링, only while this page is on
        screen), or 지금 결과 보기 (no chime: the owner is looking). A settled key goes into
        녹음실 at once, unless the owner picked one there meanwhile."""
        listener = self._release()
        result = listener.result() if listener is not None else None
        if result is None:
            self.state, self.note = "idle", NO_NOTES
            self.bars.show_chroma([0.0] * 12)
            self.update()
            return
        self.settled_at_end = 1.0 if result.settled else listener.progress().fraction
        self.result, self.state = result, "done"
        self.unseen = self.away
        self.bars.show_chroma(listener.chroma(), result.key)
        if not (result.settled and self._still_chromatic() and self.apply(self.studio_key)):
            self.update()
        if not chime or self.away:
            return
        try:
            self.desk.chime()
        except Exception:  # noqa: BLE001 - the chime is a courtesy; the screen has the answer
            pass

    def _press(self, button):
        """A result slot pressed: whichever action it holds now (see _show_result)."""
        if button is self.again_button:
            self.start()
        else:
            self.apply_or_open()

    def apply_or_open(self):
        if self.state == "applied":
            self.desk.show_studio()
        else:
            self.apply()

    def apply(self, before=None) -> bool:
        """Pick the key in 녹음실's 비트 키 popups and run the studio's own handler, as the
        owner's choice there would: the tuner takes it through controller.key_changed.
        before: the popups 되돌리기 puts back (as they are now when not given)."""
        if self.result is None or self.state not in ("done", "applied") or self.apply_why():
            return False
        app = self.desk.app
        view = app.view
        before = before or (view.key_box.current(), view.scale_box.current())
        tonic, minor = self.result.key
        if not self._pick(tonic + 1, 0 if minor else 1, (tonic, minor)):  # 단조, 장조
            return False
        if self.state != "applied":
            self.before = before
        self.state, self.undone = "applied", ""
        # 녹음실 says where its key came from (애매함 when it was), with the way back here.
        source = getattr(view, "set_key_source", None)
        if source is not None:
            _words, kind, line = confidence(self.result)
            source(self.result.key, kind == "check", line, self.desk.show_keyfind)
            if self.away and self.desk.on_page(view.body):
                view.arrive()  # 녹음실 is on screen already: its 비트 키 row is marked now
        self.update()
        return True

    def undo(self) -> bool:
        """Put 녹음실's 비트 키 back as it was before the key went in (before 분석 시작 when it
        went in by itself), through the same popups and handler."""
        if self.state != "applied" or self.before is None or self.apply_why():
            return False
        key_index, scale_index = self.before
        key = None if key_index <= 0 else (key_index - 1, scale_index == 0)
        if not self._pick(key_index, scale_index, key):
            return False
        self.state, self.before = "done", None
        self.undone = ("크로매틱" if key is None else keyfind.key_name(*key))
        self.update()
        return True

    def _pick(self, key_index, scale_index, key) -> bool:
        """Choose in the studio's 비트 키 popups and run its handler, as the owner would; True
        when the tuner took key; else the popups show again what it has."""
        app = self.desk.app
        view = app.view
        shown = (view.key_box.current(), view.scale_box.current())
        view.key_box.current(key_index)
        view.scale_box.current(scale_index)
        view.key_box.event_generate("<<ComboboxSelected>>")
        if app.autotune_key != key:
            view.key_box.current(shown[0])
            view.scale_box.current(shown[1])
            self.update()
            return False
        return True

    # --- drawing ------------------------------------------------------------------------------
    def update(self):
        blocked = self.blocked() if self.state != "listening" else None
        caption = CHART_WAIT if self.state == "listening" else CHART_EMPTY
        if self.bars.caption != caption:
            self.bars.caption = caption
            self.bars.update()
        result_page = self.state in ("done", "applied")
        self.pages.setCurrentIndex(1 if result_page else 0)
        if result_page:
            self._show_result()
        else:
            self._show_listen(blocked)
        self._show_ring()
        self._speak(result_page)

    def _speak(self, result_page):
        """What a screen reader hears as it changes: the listening page's title, then the
        answer (키를 찾았습니다, E♭ 장조) or what 넣기 and 되돌리기 did. Not while another
        page is on screen (as the 띠링); arriving here, the page's words are read then."""
        if self.away:
            self.reader.quiet()
            return
        if result_page:
            said = self.applied_line.full() or f"{done_title(self.result)}, {self.result.name}"
        else:
            said = self.title.full()
        self.reader.say(said)

    def _show_listen(self, blocked):
        listening = self.state == "listening"
        title_tone = ""
        progress = self.progress_now
        if listening:
            hearing = self.heard > 0 and time.monotonic() - self.heard_at < HEARING
            if not hearing:
                title, body = WAIT_TITLE, WAIT_BODY
                title_tone = "amber"  # the one instruction line on the page
            elif progress.clear:
                title, body = CHECK_TITLE, CHECK_BODY
            elif self.heard < EARLY:
                title, body = FIND_TITLE, FIND_BODY
            else:
                title, body = MORE_TITLE, MORE_BODY
        elif blocked:
            title, body, _why = blocked
        elif self.state == "missing":
            title, body = self.missing
        else:
            title, body = IDLE_TITLE, self.note or IDLE_BODY
        self.title.configure(text=title, tone=title_tone)
        self.body.configure(text=body)
        self.progress.set_fraction(progress.fraction if listening else 0.0)
        text = seconds_text(self.heard if listening else 0.0)
        if self.readout.text() != text:
            self.readout.setText(text)
        for part in (self.progress, self.readout):
            if part.isHidden() == listening:
                part.setVisible(listening)
        button = self.start_button
        if button.text() != (CANCEL if listening else START):
            button.setText(CANCEL if listening else START)
            button.setProperty("ownTip", CANCEL_TIP if listening else START_TIP)
        set_on(button, not listening, listening or blocked is None, role="paper",
               why=blocked[2] if blocked and not listening else "")
        if self.now_button.isHidden() == listening:
            self.now_button.setVisible(listening)
        if listening:
            set_on(self.now_button, False, self.heard >= EARLY,
                   why="" if self.heard >= EARLY else NOW_WHY)

    def _show_result(self):
        result = self.result
        self.done_label.configure(text=done_title(result))
        self.same_label.set_text(f"{result.relative_name}와 같은 음")
        tip = SAME_TIP.format(relative=result.relative_name, key=result.name)
        if self.same_label.toolTip() != tip:
            self.same_label.setToolTip(tip)
        self.basis.set_fraction(1.0 if result.settled else self.settled_at_end)
        text = seconds_text(result.heard)
        if self.basis_readout.text() != text:
            self.basis_readout.setText(text)
        tip = ("같은 키가 끝까지 이어져 분석을 마쳤습니다." if result.settled
               else "키가 확실해지기 전에 멈췄습니다. 막대는 그때까지 확실해진 정도입니다.")
        if self.basis.toolTip() != tip:
            self.basis.setToolTip(tip)
        words, kind, line = confidence(result)
        if kind:
            paint_tag(self.tag, kind, words, role="chrome")
        if self.tag.isHidden() == bool(kind):
            self.tag.setVisible(bool(kind))
        self.sure_line.configure(text=line)
        # A screen reader hears how sure it is even when no tag shows.
        self.sure_line.setAccessibleName(words)
        self.sure_line.setAccessibleDescription(line)
        applied = self.state == "applied"
        said = (f"녹음실 비트 키를 {result.name}로 바꿨습니다." if applied
                else f"녹음실 비트 키를 {self.undone}{toward(self.undone)} 되돌렸습니다." if self.undone
                else "")
        self.applied_line.configure(text=said)
        if self.undo_button.isHidden() == applied:
            self.undo_button.setVisible(applied)
        if applied:
            why = self.apply_why()
            set_on(self.undo_button, False, not why, why=why)
        # The lit button is the one to press, in the last slot: 넣기 for a settled key (or
        # 녹음실 열기 once in), 다시 분석 while the key is doubtful, so a doubtful key is never
        # the default.
        doubtful = not applied and not result.settled
        self.apply_button, self.again_button = (
            (self.second_button, self.last_button) if doubtful
            else (self.last_button, self.second_button))
        why = "" if applied else self.apply_why()
        button = self.apply_button
        words = OPEN_STUDIO if applied else APPLY
        if button.text() != words:
            button.setText(words)
        button.setProperty("ownTip", "녹음실로 갑니다" if applied else APPLY_TIP)
        set_on(button, not doubtful, not why, role="paper", why=why)
        blocked = self.blocked()
        if self.again_button.text() != AGAIN:
            self.again_button.setText(AGAIN)
        self.again_button.setProperty("ownTip", "")
        set_on(self.again_button, doubtful, blocked is None, role="paper",
               why=blocked[2] if blocked else "")

    def _show_ring(self):
        listening = self.state == "listening"
        if self.state in ("done", "applied"):
            # The answer: the key as the figure, the arc as settled as the key got (the bar's
            # fraction), so a sure key closes the ring and an unsure one leaves it open.
            settled = 1.0 if self.result.settled else self.settled_at_end
            self.ring.set_answer(self.result.name, settled, self.result.settled)
        else:
            self.ring.set_text("")
            level = self.listener.snapshot()[1] if listening and self.listener else None
            sounding = level is not None and level > SILENT_DB
            self.ring.set_role("chrome" if listening else None)
            self.ring.set_db(level if sounding else None)
        if listening:
            via = "Chrome 공유에서 " if self.feed is not None and self.feed.via_share else "Chrome "
            caption, tone = (via + "소리 듣는 중", "") if sounding else ("Chrome 소리 없음", "quiet")
        elif self.state == "missing":
            caption, tone = "Chrome 창 없음", "quiet"
        elif self.state in ("done", "applied"):
            caption, tone = RING_SETTLED, "quiet"  # what the ring holds now
        else:
            caption, tone = "Chrome 소리", "quiet"
        self.caption.configure(text=caption, tone=tone)
