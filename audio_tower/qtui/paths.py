"""소리 길: every sound is a card with a level ring, and the sound path is drawn as smooth
connectors between the cards, around one centre axis: where a sound starts (소리 나는 곳), what
it passes through (거치는 곳), where it is heard (들리는 곳).

    소리 나는 곳         거치는 곳              들리는 곳
    [V 내 목소리] ──── [튠] ──────────────── [M 가상 마이크] ╌╮
                          ╲                       │ 최종 듣기   ╎
    [C Chrome] ──── [앱 소리 출력] ─────────── [듣는 장치      ]  ╎
          ╎          ╱       ╲─────────────── [ 기기 1 목소리 ⏻]  ╎
    [다른 앱  ] ────╯         ╲────────────── [ 기기 2 목소리 ⏻]  ╎
     ╰╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌ 공유 꺼짐 ╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╯

Three rows in the first column (my voice, Chrome, the other apps: every source on the left),
two in the others, around the centre axis. The cards are ordered so the paths the owner runs
every day never cross: the voice row on top runs straight into the virtual mic, the apps rows
run into 앱 소리 출력 (the Windows default output) and on to the device rows of 듣는 장치, a
device list: one row per output that matters now, each with its own port, so a connector
lands on the row of the device it reaches. Chrome's share to the virtual mic, the one path
that would have to cross the others, leaves Chrome's foot, goes round the other apps' card
and under the board, and climbs into the virtual mic from below, its word on the centre axis.

scene() turns the console's readings into what the cards and connectors say, with no
geometry; Board draws it. Truth rules from the console: a connector is drawn only for a path
the system reports (or one the owner can switch on where it is drawn), every sounding output is
a lit row, and every connector that can be switched toggles its own segment.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStackedWidget,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ..core.meter_text import db_label, send_level, send_target
from ..core.routes import Output, output_lane, second_lane
from ..ui.routing import obj, subject, toward
from . import theme
from .app_mixer import Elided
from .kit import Card, Motion, Ring, ease_out, key_focus, separator
from .theme import (
    BG,
    CHROME,
    IDLE_RING,
    LINE,
    LISTEN,
    QUIET,
    RED,
    TEXT,
    TRACK,
    VIRTUAL,
    VOICE,
    WHITE,
    polish,
)

DRAW_IN = 0.36  # seconds a connector takes to draw along its curve when its path turns on
DRAW_OUT = 0.22  # seconds a stopped connector takes to drain: leaving is quicker than arriving

# The cards, by column: where a sound starts, what it passes through, where it is heard.
COLUMNS = (("voice", "chrome", "apps"), ("tune", "windows"), ("virtual", "outputs"))
COLUMN_NAMES = ("소리 나는 곳", "거치는 곳", "들리는 곳")
# A card's row on the board: three rows in the first column, the other two columns aligned to
# its first two. lane0 and lane1 have no card of their own: they are the device rows of the
# 듣는 장치 card (OutputCard), each with its own port.
ROWS = {"voice": 0, "tune": 0, "virtual": 0, "chrome": 1, "windows": 1, "outputs": 1, "apps": 2}
# The two list cards are taller than the others (their rows need the room); every height is
# fixed, whatever the state.
LIST_H = 214
HEIGHTS = {"apps": LIST_H, "outputs": LIST_H}
# Inside a list card: where its rows start under the header (the card's top margin, the
# header and the space under it), and the device rows of 듣는 장치 with the hairline between.
LIST_TOP = 1 + 14 + 26 + 8  # the card's 1 px edge, its margin, the header, the space
OUT_ROW, OUT_RULE = 52, 9
OUT_SLOTS = 2  # what scene() can draw: my voice's device and the one more output
APP_ROW, APP_SLOTS = 30, 5  # four apps, then 외 N개

# What each switchable connector joins, for its tooltip and a screen reader.
EDGE_NAMES = {
    "mic": "내 목소리 → 튠", "local": "튠 → 듣는 장치",
    "voice_target": "튠 → 기본 출력 장치", "voice_home": "튠 → 원래 출력 장치",
    "virtual": "튠 → 가상 마이크", "share": "Chrome → 가상 마이크",
    "preview": "가상 마이크 → 듣는 장치 (최종 입력 듣기)",
    "win0": "앱 소리 출력 → 듣는 장치", "win1": "앱 소리 출력 → 다른 듣는 장치",
    "apps": "다른 앱 → 앱 소리 출력",
}


@dataclass
class Segment:
    """One connector: from one card to another in its role colour, lit while it runs. key
    names what a click (or Space on it) switches; None for a path that cannot be switched."""
    src: str
    dst: str
    color: str
    on: bool
    key: str | None = None
    label: str = ""  # a small word on the connector where it helps (공유 꺼짐, 음소거)


@dataclass
class Spot:
    """What one card shows: its state in words, its ring's reading and colour."""
    key: str
    title: str
    detail: str = ""  # the card's short state, in secondary text
    on: bool = False  # in service: its ring is lit
    color: str | None = None  # the line that arrives (the ring's colour); None: grey
    db: float | None = None  # a dBFS reading for the ring and the big number
    peak: float = 0.0  # a linear meter peak, when there is no dB reading
    missing: bool = False
    device: str = ""  # the device the card stands for ("" when it is a popup's)
    listener: str = ""  # what that device is listened through: 이어폰, 스피커, ...
    note: str = ""  # one more quiet line (a booster, who listens, a send target)
    note_tone: str = ""
    live: bool = False  # the note's subject is live (apps listening to the virtual mic)
    target: str = ""  # the virtual mic's send target, in words
    bypass: bool = False


@dataclass(frozen=True)
class AppSound:
    """One app the volume engine reports, besides Chrome: its session key ("msedge"), the name
    shown (Microsoft Edge, or the session's own name until the program is known), whether it
    plays now, unmuted, and where (its Windows output)."""
    key: str
    name: str
    playing: bool
    output: str = ""
    muted: bool = False
    session: str = ""  # the engine's own name for it, kept for the tooltip


def joined(words):
    """Two or more sound names as one: 내 목소리와 앱 소리, 최종 입력과 앱 소리."""
    out = words[0]
    for word in words[1:]:
        last = out[-1]
        final = (ord(last) - 0xAC00) % 28 if "가" <= last <= "힣" else 0
        out += ("과 " if final else "와 ") + word
    return out


@dataclass
class Scene:
    segments: list = field(default_factory=list)
    spots: dict = field(default_factory=dict)
    lanes: list = field(default_factory=list)
    active: set = field(default_factory=set)
    blocked: set = field(default_factory=set)
    voice_target: str = ""
    voice_home: str = ""
    default_output: str = ""
    cable_available: bool = True


def scene(mic, local, voice_on, virtual, stereo_on, voice_peak, chrome_peak, cable_peak,
          cable_available, effect, input_db, virtual_db, local_peak, paths, dual=False,
          local_muted=False, cable_muted=False, peak_db=None, mic_open=False, local_db=None,
          missing_mic=False, missing_output=False, preview=False, tuned=True,
          default_output="", devices=None, partner="", local_switch=True, voice_target="",
          mirror="", switch_only=False, home="", apps=()):
    """The cards and connectors for the console's readings (see Console._render_map)."""
    s = Scene(default_output=default_output, cable_available=cable_available)
    voice_on = voice_on and not missing_mic
    mic_live = voice_on and (dual or not virtual) and not missing_output
    shared = voice_on and virtual and cable_available
    preview = preview and cable_available and bool(local)
    stereo_on = stereo_on and cable_available
    direct = paths.direct and cable_available
    sending = shared or stereo_on or direct
    playing = bool(paths.local or paths.other or direct)
    devices = devices or {}

    def device(name):
        return devices.get(name) or Output(name, name, "", default=name == default_output)

    def add(spot):
        s.spots[spot.key] = spot

    # ---- my voice: the mic, then the tuner
    opened = (voice_on or mic_open) and not missing_mic
    maximum = db_label(peak_db).removesuffix(" dBFS")
    add(Spot("voice", "내 목소리",
             f"최대 {maximum}" if opened else "분리됨" if missing_mic else "대기", opened,
             VOICE if opened else None, input_db if opened else None,
             voice_peak if opened else 0, missing_mic, mic or "입력 없음"))
    s.segments.append(Segment("voice", "tune", VOICE, voice_on, "mic",
                              "" if voice_on else "마이크 꺼짐"))
    tuning = voice_on and tuned
    add(Spot("tune", "튠", effect if voice_on and effect else "꺼짐, 원음 통과" if voice_on else "대기",
             tuning, VOICE if voice_on else None, bypass=voice_on and not tuned))

    # ---- outputs: my voice's device, then one more
    second = second_lane(local, paths.other, devices, default_output, partner)
    s.voice_target = voice_target if voice_target in devices and voice_target == default_output else ""
    if mirror in devices:
        s.voice_target = mirror
    # Switched (not mirrored) from `home` to the default output: `home` keeps the first card
    # with a dashed way back, and the branch to the default output lights, so the two devices
    # do not swap cards.
    s.voice_home = (home if home and home in devices and home != local and not mirror
                    and not preview and local and local == s.voice_target else "")
    moved = bool(s.voice_home)
    branch = bool(s.voice_target and (s.voice_target != local or moved))
    mirrored = branch and mirror == s.voice_target
    if branch:
        second = s.voice_target
    if moved:
        s.lanes = [home, local]
    else:
        s.lanes = [local, second] if second else [local] if local else []

    apps = list(apps)
    apps_playing = [a for a in apps if a.playing and not a.muted]

    def lane(name, voice):
        """A device row's state: what is heard there (내 목소리, 앱 소리, both, or the final
        listen), then how it is: 재생 중, 대기, 음소거, or 연결됨 (소리 없음) while my voice is
        connected but nothing sounds. Silence is never written as 무음 (that reads as mute)."""
        out = device(name)
        chrome = name in paths.other or (voice and paths.local)
        listening = mic_live and (voice or mirrored)
        hearing = voice and preview and not cable_muted
        state = output_lane(out, voice=listening, preview=hearing,
                            chrome=chrome, muted=voice and local_muted)
        heard = (["최종 입력"] if hearing else []) + (["내 목소리"] if listening else [])
        apps_here = chrome or any(a.output == name for a in apps_playing)
        if apps_here or (out.sounding and not (listening or hearing)):
            heard.append("앱 소리")
        what = (joined(heard) if heard else "기본 출력" if out.default
                else "내 목소리" if voice else "")
        reading = local_db if voice else None
        silent = not out.sounding and (reading is None or reading <= -100)
        status = ("음소거" if state.muted
                  else "연결됨 (소리 없음)" if (listening or hearing) and silent and not apps_here
                  else "재생 중" if state.on else "대기")
        return out, state, f"{what}, {status}" if what else status

    rows = ([(home, False), (local, True)] if moved
            else [(local, True)] + ([(second, False)] if second else []))
    drawn = [lane(name, voice) if name else None for name, voice in rows]
    through = any(d and d[1].windows and (d[1].on or d[0].name in paths.other) for d in drawn)
    hub_on = through or direct or (paths.local and playing) or bool(apps_playing)
    for index, ((_name, voice), d) in enumerate(zip(rows, drawn, strict=False)):
        key = f"lane{index}"
        if d is None:
            add(Spot(key, "출력 장치 없음", "연결 필요", missing=True))
            continue
        out, state, detail = d
        missing = voice and missing_output
        # The ring takes the colour of what arrives: my voice green, other apps blue; paper
        # when only the device's meter shows sound (an app this view does not trace).
        arriving = (LISTEN if voice and preview and not cable_muted else
                    VOICE if mic_live and (voice or mirrored) and not out.muted
                    else CHROME if state.windows else TEXT)
        reading = (local_db if voice and not (missing or local_muted or out.muted) else None)
        add(Spot(key, out.title, detail, state.on, arriving if state.on else None, reading,
                 out.level if state.on else 0, missing, out.title, out.listener))
        # Windows always sends to its default device: that connector is always drawn (dashed
        # while muted). Another device gets one only while Windows really plays there.
        if state.windows or out.default:
            s.segments.append(Segment("windows", key, CHROME, state.windows, f"win{index}",
                                      "음소거" if out.muted else ""))
    if len(rows) < 2:
        add(Spot("lane1", "", "다른 출력 장치 없음"))
    if moved:
        s.segments.append(Segment("tune", "lane0", VOICE, False, "voice_home", "되돌리기"))
    elif local and not missing_output and local_switch:
        on = mic_live and not local_muted
        label = "음소거" if mic_live and local_muted else "듣기 꺼짐" if voice_on and not on else ""
        s.segments.append(Segment("tune", "lane0", VOICE, on, "local", label))
    elif s.voice_target and s.voice_target == local:
        s.segments.append(Segment("tune", "lane0", VOICE, False, "voice_target"))
    if branch:
        audible = (mirrored or moved) and mic_live and not device(second).muted
        label = ("동시 듣기" if mirrored else "기본 출력으로 듣는 중" if moved
                 else "기본 출력으로 전환" if switch_only else "기본 출력으로 듣기")
        if (mirrored or moved) and mic_live and device(second).muted:
            label = "음소거"
        s.segments.append(Segment("tune", "lane1", VOICE, audible, "voice_target", label))

    default_title = device(default_output).title if default_output else ""
    add(Spot("windows", "앱 소리 출력",
             "기본: " + default_title if default_title else "기본 출력 없음", hub_on,
             CHROME if hub_on else None, peak=local_peak if through else 0,
             device=default_title))

    # ---- Chrome and the other apps
    chrome_on = playing or stereo_on
    s.segments.insert(0, Segment("chrome", "windows", CHROME, playing))
    where = ([local] if paths.local else []) + [n for n in paths.other]
    titles = ", ".join(device(n).title for n in where)
    add(Spot("chrome", "Chrome",
             f"{titles}에서 재생 중" if playing and titles else "재생 중" if playing
             else "공유 중, 재생 없음" if stereo_on else "재생 없음",
             chrome_on, CHROME if chrome_on else None, peak=max(chrome_peak, paths.peak),
             note=paths.booster if paths.booster and playing else ""))
    # The other apps: one card for every app the volume engine reports besides Chrome, its
    # line into the Windows default lit while any of them plays.
    add(Spot("apps", "다른 앱", f"재생 중 {len(apps_playing)}" if apps else "", bool(apps_playing),
             CHROME if apps_playing else None))
    s.segments.insert(1, Segment("apps", "windows", CHROME, bool(apps_playing), "apps"))
    if direct:
        # A Windows session routed to CABLE Input: independent of the share switch.
        s.segments.append(Segment("windows", "virtual", VIRTUAL, True, label="직접 재생"))
    s.segments.append(Segment("chrome", "virtual", VIRTUAL, stereo_on, "share",
                              "" if stereo_on else "공유 꺼짐" if cable_available and not paths.direct
                              else ""))
    s.segments.append(Segment("tune", "virtual", VIRTUAL, shared, "virtual",
                              "" if shared or not (voice_on and cable_available) else "송출 꺼짐"))

    # ---- the virtual mic and the apps that opened it
    source, _value = send_level(virtual_db, shared, stereo_on or direct)
    source = source.replace(" + ", "와 ")
    cable_on = sending and not cable_muted
    if not cable_available:
        title, detail = "VB-CABLE 없음", "설치 필요"
    elif cable_muted:
        title, detail = "가상 마이크", "음소거"
    elif not sending:
        title, detail = "가상 마이크", "송출 대기"
    else:
        title, detail = "가상 마이크", source
    names = paths.receivers
    connected = bool(names) and cable_available
    listeners = "확인 중" if names is None else "듣는 앱 없음"
    if not cable_available:
        listeners = ""
    if connected:
        first = names[0] + (f" 외 {len(names) - 1}개 앱" if len(names) > 1 else "")
        listeners = f"{first}{subject(first)} 듣는 중"
    guide, tone = send_target(virtual_db if cable_on else None)
    add(Spot("virtual", title, detail, cable_on, RED if cable_muted else VIRTUAL if cable_on else None,
             virtual_db if cable_on else None, cable_peak if cable_on else 0,
             not cable_available, note=listeners, live=connected and cable_on,
             target=guide.replace(" dBFS", " dB") if cable_available else "",
             note_tone={"ok": "voice"}.get(tone, "")))
    if preview:
        # Muted at the cable or my device: the connector stays, grey and dashed, and says why.
        muted = cable_muted or local_muted
        s.segments.append(Segment("virtual", "lane0", LISTEN, not muted, "preview",
                                  "음소거" if muted else ""))

    s.active = {key for key, spot in s.spots.items() if spot.on}
    if connected:
        s.active.add("receivers")
    if not cable_available:
        s.blocked.update(("virtual", "share", "preview"))
    if missing_mic:
        s.blocked.update(("mic", "virtual", "local", "voice_target", "voice_home"))
    return s


# --- curves --------------------------------------------------------------------------------

def partial(points, fraction):
    """The first fraction of a polyline's length."""
    lengths = [math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(points, points[1:], strict=False)]
    left = sum(lengths) * max(0.0, min(1.0, fraction))
    out = [points[0]]
    for (ax, ay), (bx, by), length in zip(points, points[1:], lengths, strict=False):
        if left >= length:
            out.append((bx, by))
            left -= length
            continue
        if length:
            t = left / length
            out.append((ax + (bx - ax) * t, ay + (by - ay) * t))
        break
    return out if len(out) > 1 else [points[0], points[0]]


def remainder(points, fraction):
    """The polyline without its first fraction of length: what is left downstream."""
    return partial(points[::-1], 1 - fraction)[::-1]


def piece(points, start, end):
    """The polyline between two fractions of its length."""
    head = partial(points, end)
    return remainder(head, start / end) if end > 0 else [points[0], points[0]]


def gaps(spans):
    """The parts of a connector (fractions of its length) that the spans leave uncoloured."""
    out, at = [], 0.0
    for a, b in sorted(spans):
        if a - at > 1e-3:
            out.append((at, a))
        at = max(at, b)
    if 1 - at > 1e-3:
        out.append((at, 1.0))
    return out


def ease(start, now, duration):
    """Progress 0..1 of a transition, decelerating (cubic ease-out)."""
    return ease_out((now - start) / duration)


@dataclass
class Transition:
    """A connector's colour moving between two states: each span (a, b) is the coloured part
    as fractions of its length, from where it was on screen to where it goes."""
    start: float
    duration: float
    spans: list

    def shown(self, now):
        k = ease(self.start, now, self.duration)
        return [(a0 + (a1 - a0) * k, b0 + (b1 - b0) * k) for (a0, b0), (a1, b1) in self.spans]

    def done(self, now):
        return now - self.start >= self.duration


def resume(now, shown):
    """Colour enters from upstream; what is still coloured stays and its front runs on."""
    shown = sorted(span for span in shown if span[1] - span[0] > 1e-4)
    ends = [a for a, _ in shown[1:]] + [1.0] if shown else []
    spans = [((0.0, 0.0), (0.0, shown[0][0] if shown else 1.0))]
    spans += [((a, b), (a, end)) for (a, b), end in zip(shown, ends, strict=True)]
    grow = max(b1 - b0 for (_, b0), (_, b1) in spans)
    return Transition(now, max(.04, DRAW_IN * grow), spans)


def drain(now, shown):
    """Every coloured piece runs out downstream from where it is."""
    shown = [span for span in shown if span[1] - span[0] > 1e-4]
    if not shown:
        return None
    longest = max(b - a for a, b in shown)
    return Transition(now, max(.04, DRAW_OUT * longest), [((a, b), (b, b)) for a, b in shown])


def direct(seg):
    """Chrome's sound sent by Windows straight into CABLE Input (no switch of ours)."""
    return seg.src == "windows" and seg.dst == "virtual"


def ident(seg):
    """What a connector is across rebuilds: its key, or its ends for one that cannot be
    switched."""
    return seg.key or (seg.src, seg.dst, seg.color)


def rounded(points, radius):
    """A polyline with its corners rounded: radius is one for every corner, or one per corner
    (so two runs side by side can turn round one centre and keep their distance). The first
    and the last piece belong to one corner each, the pieces between to two."""
    path = QPainterPath(QPointF(*points[0]))
    last = len(points) - 2
    for i in range(1, len(points) - 1):
        (ax, ay), (px, py), (bx, by) = points[i - 1], points[i], points[i + 1]
        la, lb = math.hypot(px - ax, py - ay), math.hypot(bx - px, by - py)
        if la < 1e-6 or lb < 1e-6:
            continue
        wanted = radius[i - 1] if isinstance(radius, (list, tuple)) else radius
        r = min(wanted, la if i == 1 else la / 2, lb if i == last else lb / 2)
        path.lineTo(px - (px - ax) / la * r, py - (py - ay) / la * r)
        path.quadTo(QPointF(px, py), QPointF(px + (bx - px) / lb * r, py + (by - py) / lb * r))
    path.lineTo(QPointF(*points[-1]))
    return path


def sampled(path, count=56):
    """A curve as a polyline of evenly spaced points (by length), for drawing part of it and
    finding it under the pointer: at least count pieces, none longer than about 8px."""
    count = max(count, math.ceil(path.length() / 8))
    return [(p.x(), p.y()) for p in (path.pointAtPercent(i / count) for i in range(count + 1))]


def distance(points, x, y):
    """How far a point is from a polyline."""
    best = math.inf
    for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
        dx, dy = bx - ax, by - ay
        k = ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy) if dx or dy else 0.0
        k = max(0.0, min(1.0, k))
        best = min(best, math.hypot(ax + k * dx - x, ay + k * dy - y))
    return best


def polyline(points):
    path = QPainterPath(QPointF(*points[0]))
    for x, y in points[1:]:
        path.lineTo(x, y)
    return path


def bent(points, radius):
    """A run across a gutter (out of a port, along its channel, into a port) with its two
    corners rounded: unlike rounded(), each end piece belongs to one corner only, so a short
    way out of a port still bends smoothly."""
    (x1, y1), (cx, _), (_, y2), (x2, _) = points
    r = min(radius, abs(cx - x1), abs(x2 - cx), abs(y2 - y1) / 2)
    down = 1 if y2 > y1 else -1
    path = QPainterPath(QPointF(x1, y1))
    path.lineTo(cx - r, y1)
    path.quadTo(QPointF(cx, y1), QPointF(cx, y1 + down * r))
    path.lineTo(cx, y2 - down * r)
    path.quadTo(QPointF(cx, y2), QPointF(cx + r, y2))
    path.lineTo(x2, y2)
    return path


def clip(rect, ax, ay, bx, by):
    """Whether the segment a-b touches the rectangle (Liang-Barsky)."""
    t0, t1, dx, dy = 0.0, 1.0, bx - ax, by - ay
    for p, q in ((-dx, ax - rect.left()), (dx, rect.right() - ax),
                 (-dy, ay - rect.top()), (dy, rect.bottom() - ay)):
        if p == 0:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return False
    return True


def touches(rect, points):
    """Whether a polyline runs through the rectangle."""
    for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
        if (max(ax, bx) < rect.left() or min(ax, bx) > rect.right()
                or max(ay, by) < rect.top() or min(ay, by) > rect.bottom()):
            continue
        if clip(rect, ax, ay, bx, by):
            return True
    return False


@dataclass
class Route:
    """Where a connector runs on the board."""
    path: QPainterPath
    points: list
    anchor: tuple  # where its word sits (the middle of its plate), else its middle
    room: float  # how wide its word may be
    order: tuple = (0.0, 0.0)  # where it sits in the keyboard's reading order
    plate: QRectF | None = None  # its word's pill, also a hit target for it
    text: str = ""  # its word as drawn (cut to the room)


# --- the board -----------------------------------------------------------------------------

class Board(QWidget):
    """The cards on their three columns, with the connectors painted behind them.

    put(key, card) hands the board a card to place; draw(...) takes the console's readings
    (scene() above). The board's own height is fixed: a state change never moves or resizes
    a card. From the keyboard, Tab reaches the board after the cards; the arrow keys walk its
    switchable connectors in reading order, and Space or Enter switches the one chosen, as a
    click on it does."""

    chosen = Signal(str, str)  # ("edge", key): a click or Space on a connector

    CARD_H = 188
    GAP = 48  # between two rows: room for the final listen's line and the share's way round
    TOP = 30  # the column names over the top row
    LOOP = 38  # under the other apps' card: the share's way round
    # The share (and a direct send) climb right of the last column; the same each side.
    LEFT = RIGHT = 38
    GUTTER = 76  # the least room between two columns, where the connectors bend
    MAX_GUTTER = 120  # the most: wider, the three columns stop reading as one drawing
    MAX_CARD = 440
    PORT = 24  # between two connectors arriving at one side of a card or one device row
    # Between two connectors leaving one side of a card for other rows: room for a word
    # between them (18px plate, 9px clear of each line, so no word covers another's band).
    SPREAD = 36
    CHANNEL = 22  # between two connectors running along one gutter
    BEND = 16  # a connector's corners
    WAY = 18  # between the share and a direct send where they run side by side
    HIT = 8  # a connector takes a click this far either side of its line
    CLEAR = HIT + 1  # a word's plate keeps off every other line's hit band
    # The widest the board draws: past it the columns stay together, centred.
    MAX_WIDTH = LEFT + RIGHT + 3 * MAX_CARD + 2 * MAX_GUTTER

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("소리 길 연결")
        self.cards: dict[str, QWidget] = {}
        self.boxes: dict[str, QRectF] = {}
        self._placed = None  # the width the cards were placed for
        self.routes: dict[int, Route] = {}
        self._kept: dict = {}  # routes by what they were drawn for (see _route)
        self.cursor = None  # the keyboard's connector key
        self.hover = None
        self.args = None
        self.model = Scene()
        self.segments: list[Segment] = []
        self.spots: dict[str, Spot] = {}
        self.lanes: list[str] = []
        self.voice_target = self.voice_home = self.default_output = ""
        self.cable_available = True
        self.active: set[str] = set()
        self.lit: dict = {}
        self.started: dict = {}
        self.stopped: dict = {}
        # Connectors drawing in and draining, on the shared frame clock (kit.Motion).
        self.animator = Motion(self._animate)
        height = self.TOP + 2 * (self.CARD_H + self.GAP) + LIST_H + self.LOOP
        self.setFixedHeight(height)
        self.setMinimumWidth(self.LEFT + self.RIGHT + 3 * 300 + 2 * self.GUTTER)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(1200, self.height())

    # --- cards ----------------------------------------------------------------------------
    def put(self, key, card):
        card.setParent(self)
        self.cards[key] = card
        self._place()

    def _place(self):
        w = self._placed = self.width()
        room = w - self.LEFT - self.RIGHT
        # The cards take the room first, up to MAX_CARD; then the gaps, up to MAX_GUTTER;
        # what is left stays outside, the drawing centred in it.
        card = min(self.MAX_CARD, (room - 2 * self.GUTTER) / 3)
        gutter = min(self.MAX_GUTTER, (room - 3 * card) / 2)
        left = self.LEFT + (room - 3 * card - 2 * gutter) / 2
        self.boxes = {}
        for column, keys in enumerate(COLUMNS):
            x = left + column * (card + gutter)
            for key in keys:
                y = self.TOP + ROWS[key] * (self.CARD_H + self.GAP)
                self.boxes[key] = QRectF(x, y, card, HEIGHTS.get(key, self.CARD_H))
        # The device rows of 듣는 장치: where their connectors land.
        out = self.boxes["outputs"]
        for index in range(OUT_SLOTS):
            top = out.top() + LIST_TOP + index * (OUT_ROW + OUT_RULE)
            self.boxes[f"lane{index}"] = QRectF(out.x(), top, out.width(), OUT_ROW)
        for key, widget in self.cards.items():
            box = self.boxes[key].toRect()
            if widget.geometry() != box:
                widget.setGeometry(box)
        self._route()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

    # --- scene ----------------------------------------------------------------------------
    def draw(self, *args, **kwargs):
        if kwargs.get("devices") is not None:
            kwargs["devices"] = kwargs["devices"].copy()
        if self.args == (args, kwargs):
            return
        self.args = (args, kwargs)
        self._build(scene(*args, **kwargs))

    def _build(self, model):
        self.model = model
        self.segments, self.spots, self.lanes = model.segments, model.spots, model.lanes
        self.voice_target, self.voice_home = model.voice_target, model.voice_home
        self.default_output, self.cable_available = model.default_output, model.cable_available
        self.active = model.active
        now = time.monotonic()
        present = {ident(seg) for seg in self.segments}
        self.lit = {k: v for k, v in self.lit.items() if k in present}
        self.started = {k: v for k, v in self.started.items() if k in present}
        self.stopped = {k: v for k, v in self.stopped.items() if k in present}
        moving = theme.motion()
        for seg in self.segments:
            name = ident(seg)
            was = self.lit.get(name)
            # A reversal starts from the colour on screen, so nothing jumps.
            if seg.on and was is False:
                draining = self.stopped.pop(name, None)
                if moving:
                    self.started[name] = resume(now, draining.shown(now) if draining else [])
            elif not seg.on and was:
                drawing = self.started.pop(name, None)
                if moving:
                    going = drain(now, drawing.shown(now) if drawing else [(0.0, 1.0)])
                    if going:
                        self.stopped[name] = going
            self.lit[name] = seg.on
        keys = self.keys()
        if self.hover not in keys:
            self.hover = None
        if self.cursor not in keys:
            self.cursor = None
        if (self.started or self.stopped) and not self.animator.isActive():
            self.animator.start()
        self._route()

    def _animate(self):
        now = time.monotonic()
        if not self.isVisible():
            # Off screen nothing is watched: every connector is simply in its state.
            self.started, self.stopped = {}, {}
        self.started = {k: t for k, t in self.started.items() if not t.done(now)}
        self.stopped = {k: t for k, t in self.stopped.items() if not t.done(now)}
        if not self.started and not self.stopped:
            self.animator.stop()
        self.update()

    def hideEvent(self, event):
        super().hideEvent(event)
        if self.started or self.stopped:
            self.started, self.stopped = {}, {}
            self.animator.stop()

    def segment(self, key):
        return next((seg for seg in self.segments if seg.key == key), None)

    def between(self, src, dst):
        return [seg for seg in self.segments if seg.src == src and seg.dst == dst]

    def running(self, color):
        return [seg for seg in self.segments if seg.on and seg.color == color]

    def spot(self, key):
        return self.spots.get(key)

    def texts(self):
        """Every word the cards and connectors say (for tests and accessibility)."""
        out = []
        for spot in self.spots.values():
            out += [w for w in (spot.title, spot.detail, spot.note, spot.target) if w]
        out += [seg.label for seg in self.segments if seg.label]
        return out

    def keys(self):
        """The connectors a click or Space can switch."""
        return [seg.key for seg in self.segments if seg.key and seg.key not in self.model.blocked]

    # --- geometry -------------------------------------------------------------------------
    def _route(self):
        """Where every connector runs: out of the right side of its source card into the
        left side of its destination. Arrivals on one side spread PORT apart in the order of
        the cards they come from; a connector whose arrival is level with its source runs
        straight across, and the others leave SPREAD apart and run down (or up) the gutter,
        each in its own channel CHANNEL apart, nested so two never cross and parallel lines
        keep their distance all along. Then every word finds its place (_words)."""
        if self._placed != self.width():
            self._place()  # resized while hidden: no resize event yet
            return
        # The levels change every tick, the drawing only when a connector or its word comes or
        # goes (or the width changes): routes once worked out are kept for the next time.
        shape = (self.width(), tuple((seg.key, seg.src, seg.dst, seg.label) for seg in self.segments))
        kept = self._kept.get(shape)
        if kept is not None:
            self.routes = {id(seg): route for seg, route in zip(self.segments, kept, strict=True)}
            self.update()
            return
        self.routes = {}
        sides: dict = {}
        for seg in self.segments:
            if seg.key in ("share", "preview") or direct(seg):
                continue
            sides.setdefault((seg.src, "right"), []).append((seg, seg.dst))
            sides.setdefault((seg.dst, "left"), []).append((seg, seg.src))
        ports = {}
        # Arrivals: around the card's (or the device row's) middle, the one from a card level
        # with it in the middle.
        for (card, side), items in sides.items():
            if side != "left":
                continue
            box = self.boxes[card]
            items.sort(key=lambda item: (self.boxes[item[1]].center().y(), self.boxes[item[1]].x()))
            level = [i for i, (_, other) in enumerate(items)
                     if abs(self.boxes[other].center().y() - box.center().y()) < 1]
            middle = level[0] if level else (len(items) - 1) / 2
            for i, (seg, _) in enumerate(items):
                ports[(id(seg), "left")] = (box.left(), box.center().y() + (i - middle) * self.PORT)
        # Departures: straight across to an arrival within the card's height; the others
        # spread SPREAD apart, above or below the straight ones (or around the middle).
        for (card, side), items in sides.items():
            if side != "right":
                continue
            box = self.boxes[card]
            inside = (box.top() + self.BEND, box.bottom() - self.BEND)
            straight, bending = [], []
            for seg, _ in items:
                y = ports[(id(seg), "left")][1]
                (straight if inside[0] <= y <= inside[1] else bending).append((y, seg))
            for y, seg in straight:
                ports[(id(seg), "right")] = (box.right(), y)
            bending.sort(key=lambda item: item[0])
            if straight:
                top = min(y for y, _ in straight)
                bottom = max(y for y, _ in straight)
                above = [seg for y, seg in bending if y < top]
                below = [seg for y, seg in bending if y >= top]
                for i, seg in enumerate(reversed(above)):
                    ports[(id(seg), "right")] = (box.right(), top - (i + 1) * self.SPREAD)
                for i, seg in enumerate(below):
                    ports[(id(seg), "right")] = (box.right(), bottom + (i + 1) * self.SPREAD)
            else:
                for i, (_, seg) in enumerate(bending):
                    y = box.center().y() + (i - (len(bending) - 1) / 2) * self.SPREAD
                    ports[(id(seg), "right")] = (box.right(), y)
        # Channels: the connectors that bend share their gutter, CHANNEL apart around its
        # middle. Going down, the one landing lowest turns first (leftmost); going up, the one
        # landing highest: so their corners nest and nothing crosses.
        gutters: dict = {}
        for seg in self.segments:
            if (id(seg), "right") not in ports:
                continue
            (x1, y1), (x2, y2) = ports[(id(seg), "right")], ports[(id(seg), "left")]
            if abs(y2 - y1) >= .5:
                gutters.setdefault((round(x1), round(x2)), []).append(seg)
        channels = {}
        for (x1, x2), segs in gutters.items():
            def rank(seg):
                (_, y1), (_, y2) = ports[(id(seg), "right")], ports[(id(seg), "left")]
                return (0, -y2) if y2 > y1 else (1, y2)
            segs.sort(key=rank)
            for i, seg in enumerate(segs):
                channels[id(seg)] = (x1 + x2) / 2 + (i - (len(segs) - 1) / 2) * self.CHANNEL
        way = self.WAY
        for seg in self.segments:
            src, dst = self.boxes[seg.src], self.boxes[seg.dst]
            if seg.key == "share":
                # The long way round, where nothing else runs. Chrome and the other apps both
                # reach 앱 소리 출력, and the voice bends from the tuner down to my devices, so
                # inside the board the virtual mic is walled off from Chrome. The share leaves
                # Chrome's foot (the mirror of its port on the virtual mic), goes left round the
                # other apps' card and under it, climbs past their line into the row gap under
                # 앱 소리 출력, runs under 듣는 장치, up its right side, hugging it, into the gap
                # over it, and up into the virtual mic. Its word sits on the centre axis.
                apps, hub, out = self.boxes["apps"], self.boxes["windows"], self.boxes["outputs"]
                start, end = src.left() + 44, dst.right() - 44
                between = (src.bottom() + apps.top()) / 2
                outside = apps.left() - 14
                below = apps.bottom() + self.LOOP / 2
                climb = hub.left() + 44
                # A direct send runs inside this way round, WAY apart from it.
                under = max(hub.bottom(), out.bottom()) + 16 + way
                right = out.right() + 12 + way
                gap = (dst.bottom() + out.top()) / 2 - way / 2
                path = rounded([(start, src.bottom()), (start, between), (outside, between),
                                (outside, below), (climb, below), (climb, under), (right, under),
                                (right, gap), (end, gap), (end, dst.bottom())],
                               [14, 14, 14, 14, 14, 12 + way, 12 + way, 6])
                anchor, room = (hub.center().x(), under), hub.width() - 100
            elif direct(seg):
                # Chrome playing straight into CABLE Input, through Windows: it cannot cross
                # the voice's bend to my devices, so it runs inside the share's way round,
                # under 듣는 장치 and up its right side into the virtual mic from below.
                out = self.boxes["outputs"]
                start, end = src.right() - 44, dst.right() - 44 - way
                under = max(src.bottom(), out.bottom()) + 16  # its word clears the card
                right = out.right() + 12
                gap = (dst.bottom() + out.top()) / 2 + way / 2
                # Its corners turn round the same centres as the share's beside it.
                path = rounded([(start, src.bottom()), (start, under), (right, under),
                                (right, gap), (end, gap), (end, dst.bottom())],
                               [12, 12, 12, 6 + way])
                anchor, room = (out.center().x(), under), out.width() - 100
            elif seg.key == "preview":
                out = self.boxes["outputs"]
                x = out.left() + 44
                path = QPainterPath(QPointF(x, src.bottom()))
                path.lineTo(x, out.top())
                anchor, room = (x, (src.bottom() + out.top()) / 2), 0
            else:
                (x1, y1), (x2, y2) = ports[(id(seg), "right")], ports[(id(seg), "left")]
                if id(seg) in channels:
                    path = bent([(x1, y1), (channels[id(seg)], y1), (channels[id(seg)], y2),
                                 (x2, y2)], self.BEND)
                else:
                    path = QPainterPath(QPointF(x1, y1))
                    path.lineTo(x2, y2)
                mid = path.pointAtPercent(.5)
                anchor, room = (mid.x(), mid.y()), x2 - x1 - 8
            self.routes[id(seg)] = Route(path, sampled(path), anchor, room, anchor)
        self._words()
        if len(self._kept) >= 64:
            self._kept.clear()
        self._kept[shape] = [self.routes[id(seg)] for seg in self.segments]
        self.update()

    def _words(self):
        """Where each connector's word sits: on its own line (or just beside it), as near the
        line's middle as it can, in clear space: its plate covers no card, no other word, and
        keeps CLEAR off every other line, so it never sits on a line another click needs.
        Where the middle is taken (two lines down one gutter), the plate moves along its
        line, or beside it."""
        font = theme.font(11, "medium")
        fm = QFontMetricsF(font)
        cards = [self.boxes[key].adjusted(-3, -3, 3, 3)
                 for column in COLUMNS for key in column if key in self.boxes]
        bounds = QRectF(self.rect()).adjusted(2, 16, -2, -2)
        placed = []
        drawn = [(seg, self.routes[id(seg)]) for seg in self.segments if id(seg) in self.routes]
        for seg, route in drawn:
            if not seg.label:
                continue
            others = [r.points for s, r in drawn if s is not seg]

            def clear(rect, others=others):
                if not bounds.contains(rect):
                    return False
                if any(rect.intersects(card) for card in cards):
                    return False
                if any(rect.intersects(other.adjusted(-4, -4, 4, 4)) for other in placed):
                    return False
                wide = rect.adjusted(-self.CLEAR, -self.CLEAR, self.CLEAR, self.CLEAR)
                return not any(touches(wide, points) for points in others)

            short = seg.label
            if route.room:
                short = fm.elidedText(short, Qt.TextElideMode.ElideRight, max(0.0, route.room - 12))
            fixed = seg.key in ("share", "preview") or direct(seg)
            # A word between two cards may run past the gutter into the gap between two rows,
            # whole; cut to the gutter's width only where it finds no room whole.
            texts = [short] if fixed else list(dict.fromkeys((seg.label, short)))
            ax, ay = route.anchor
            best = text = None
            for text in (t for t in texts if t):
                width = fm.horizontalAdvance(text) + 10
                best = self._spot(route, width, clear, fixed)
                if best is not None:
                    break
            if not text:
                continue
            if best is None:
                width = fm.horizontalAdvance(text) + 10
                best = QRectF(ax - width / 2, ay - 9, width, 18)
            placed.append(best)
            route.plate, route.text = best, text
            route.anchor = (best.center().x(), best.center().y())

    @staticmethod
    def _spot(route, width, clear, fixed):
        """A clear place for a word's plate on (or beside) its line, or None. At the line's
        middle first; then along the line, nearest its middle, at each point centred on the
        line, then just beside it (the line running past its edge), then slid sideways."""
        def plate(x, y):
            return QRectF(x - width / 2, y - 9, width, 18)
        ax, ay = route.anchor
        if clear(plate(ax, ay)):
            return plate(ax, ay)
        if fixed:
            return None
        count = len(route.points) - 1
        slide, beside = max(0.0, width / 2 - 8), width / 2 + 5
        for i in sorted(range(count + 1), key=lambda i: abs(i - count / 2)):
            x, y = route.points[i]
            for dx in (0.0, -beside, beside, -slide / 2, slide / 2, -slide, slide):
                rect = plate(x + dx, y)
                if clear(rect):
                    return rect
        return None

    def route(self, key):
        seg = self.segment(key)
        return self.routes.get(id(seg)) if seg else None

    def edge_at(self, x, y):
        """The switchable connector a click at (x, y) reaches: its word's plate, or the line
        nearest the point within HIT of it. Over a card, none (its own controls take it)."""
        point = QPointF(x, y)
        for card in self.cards.values():
            if card.isVisible() and card.geometry().contains(point.toPoint()):
                return None  # the card is on top: its own controls take the click
        switchable = [(seg, route) for seg in self.segments
                      if seg.key and seg.key not in self.model.blocked
                      and (route := self.routes.get(id(seg)))]
        for seg, route in switchable:
            if route.plate is not None and route.plate.adjusted(-2, -2, 2, 2).contains(point):
                return seg.key  # its word is a target for it too
        # Where two hit bands meet, the nearer line.
        found = [(d, seg.key) for seg, route in switchable
                 if (d := distance(route.points, x, y)) <= self.HIT]
        return min(found, key=lambda item: item[0])[1] if found else None

    # --- keyboard and mouse -----------------------------------------------------------------
    def targets(self):
        """The switchable connectors in reading order (top to bottom, then left to right)."""
        found = []
        for key in self.keys():
            route = self.route(key)
            if route:
                x, y = route.order
                found.append(((round(y / 40), x), key))
        return [key for _, key in sorted(found)]

    def edge_action(self, key):
        """What a click on a connector (or Space on it) does, in words: the first line of its
        tooltip (JBL Tour Pro 3에서 내 목소리 듣기 끄기)."""
        seg = self.segment(key)
        if seg is None:
            return ""
        spot = self.spots.get(seg.dst)
        device = spot.title if seg.dst.startswith("lane") and spot is not None else ""
        stop = seg.on or seg.label == "음소거"  # a muted path is running: a click stops it
        if key == "mic":
            return "마이크 끄기" if seg.on else "마이크 켜기"
        if key == "local":
            return f"{device}에서 내 목소리 듣기 끄기" if stop else f"{device}에서 내 목소리 듣기"
        if key == "voice_target":
            home = self.spots.get("lane0")
            if seg.on and self.voice_home and home is not None:
                return f"내 목소리를 {home.title}{toward(home.title)} 되돌리기"
            if stop:
                return f"{device}에서 내 목소리 듣기 끄기"
            if seg.label == "기본 출력으로 전환":
                return f"내 목소리를 {device}{toward(device)} 옮기기"
            return f"{device}에서도 내 목소리 듣기"
        if key == "voice_home":
            return f"내 목소리를 {device}{toward(device)} 되돌리기"
        if key == "virtual":
            return "가상 마이크로 내 목소리 보내기 끄기" if seg.on else "가상 마이크로 내 목소리 보내기"
        if key == "share":
            return "Chrome 소리 공유 끄기" if seg.on else "Chrome 소리를 가상 마이크로 공유하기"
        if key == "preview":
            return "최종 입력 듣기 끄기" if stop else "최종 입력 듣기 켜기"
        if key == "apps":
            return "앱별 믹서 열기"
        if key.startswith("win"):
            index = int(key[3:])
            lane = self.lanes[index] if index < len(self.lanes) else ""
            if seg.label == "음소거":
                return f"{device} 음소거 풀기"
            if lane == self.default_output:
                return "Windows 기본 출력이라 끌 수 없음"
            return f"{device}{obj(device)} Windows 기본 출력으로 바꾸기"
        return "누르면 켭니다" if not seg.on else "누르면 끕니다"

    def edge_tip(self, key):
        """A connector's tooltip (and, on the keyboard, its accessible description): what a
        click does, then what it joins and how it is now."""
        seg = self.segment(key)
        if seg is None:
            return ""
        state = "켜짐" if seg.on else "꺼짐"
        if seg.label == "음소거":
            state = "음소거"
        name = EDGE_NAMES.get(key, key)
        spot = self.spots.get(seg.dst)
        if seg.dst.startswith("lane") and spot is not None and spot.title:
            # The row it lands on, by the device's name.
            name = f"{name.split(' → ')[0]} → {spot.title}"
        if key.startswith("win"):
            index = int(key[3:])
            lane = self.lanes[index] if index < len(self.lanes) else ""
            if lane == self.default_output and seg.label != "음소거":
                state = "Windows 기본 출력: 앱 소리가 여기로 갑니다"
        elif key == "apps":
            state = self.spots["apps"].detail if seg.on else "재생 중인 앱 없음"
        return f"{self.edge_action(key)}\n{name}, {state}"

    def _show_cursor(self):
        if not self.cursor:
            return
        tip = self.edge_tip(self.cursor)
        self.setAccessibleDescription(tip.replace("\n", ", "))
        route = self.route(self.cursor)
        if route is not None and self.isVisible():
            x, y = route.anchor
            QToolTip.showText(self.mapToGlobal(QPointF(x, y + 10).toPoint()), tip, self)

    def _step(self, step):
        targets = self.targets()
        if not targets:
            return
        if self.cursor in targets:
            index = targets.index(self.cursor) + step
        else:
            index = 0 if step > 0 else len(targets) - 1
        self.cursor = targets[index % len(targets)]
        self._show_cursor()
        self.update()

    def keyPressEvent(self, event):
        key = event.key()
        if event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            super().keyPressEvent(event)
            return
        if key in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            self._step(1)
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self._step(-1)
        elif key in (Qt.Key.Key_Home, Qt.Key.Key_End):
            self.cursor = None
            self._step(1 if key == Qt.Key.Key_Home else -1)
        elif key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.cursor in self.targets():
                self.chosen.emit("edge", self.cursor)
                self._show_cursor()
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if self.cursor not in self.targets():
            self.cursor = None
            self._step(1)
        elif key_focus(self):
            self._show_cursor()
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        QToolTip.hideText()
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            p = event.position()
            key = self.edge_at(p.x(), p.y())
            if key:
                self.cursor = key
                self.chosen.emit("edge", key)

    def mouseDoubleClickEvent(self, event):
        """A double click is one click: its second press must not switch the path back."""
        event.accept()

    def mouseMoveEvent(self, event):
        p = event.position()
        edge = self.edge_at(p.x(), p.y())
        self.setCursor(Qt.CursorShape.PointingHandCursor if edge else Qt.CursorShape.ArrowCursor)
        if edge != self.hover:
            self.hover = edge
            self.update()
            if edge:
                QToolTip.showText(event.globalPosition().toPoint(), self.edge_tip(edge), self)
            else:
                QToolTip.hideText()

    def leaveEvent(self, _event):
        self.unsetCursor()
        if self.hover:
            self.hover = None
            QToolTip.hideText()
            self.update()

    # --- painting -------------------------------------------------------------------------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.boxes:
            p.end()
            return
        # The centre axis: a hairline down the middle column, the composition's spine.
        centre = self.boxes["tune"].center().x()
        p.setPen(QPen(QColor(LINE), 1))
        p.drawLine(QPointF(centre, 20), QPointF(centre, self.boxes["windows"].bottom()))
        p.setFont(theme.font(11, "semibold"))
        p.setPen(QColor(QUIET))
        for keys, name in zip(COLUMNS, COLUMN_NAMES, strict=True):
            box = self.boxes[keys[0]]
            label = QRectF(box.left(), 0, box.width(), 14)
            fm = QFontMetricsF(p.font())
            plate = fm.horizontalAdvance(name) + 16
            p.fillRect(QRectF(box.center().x() - plate / 2, 0, plate, 15), QColor(BG))
            p.drawText(label, int(Qt.AlignmentFlag.AlignCenter), name)
        now = time.monotonic()
        focus = self.cursor if key_focus(self) else None
        # Off connectors first, under the lit ones.
        for seg in sorted(self.segments, key=lambda s: s.on):
            route = self.routes.get(id(seg))
            if route is None:
                continue
            name = ident(seg)
            hovered = seg.key is not None and seg.key in (self.hover, focus)
            if seg.key is not None and seg.key == focus:
                ring = QColor(theme.FOCUS)
                ring.setAlphaF(.45)
                p.setPen(QPen(ring, 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(route.path)
            drawing, draining = self.started.get(name), self.stopped.get(name)
            if seg.on and drawing is None and draining is None:
                self._lit(p, route.path, seg.color, hovered)
                self._ends(p, route, seg, [(0.0, 1.0)])
                continue
            if drawing is None and draining is None:
                self._off(p, route.path, hovered)
                self._ends(p, route, seg, [])
                continue
            # Moving: the colour on screen, and the grey dashes only where there is no
            # colour (on the same polyline, so no dash shows beside the colour). The dashes
            # fade out as a path draws in and back in as it drains.
            spans = []
            for transition in (drawing, draining):
                if transition is None:
                    continue
                spans += [(a, b) for a, b in transition.shown(now) if b - a > 1e-3]
            transition = drawing or draining
            k = ease(transition.start, now, transition.duration)
            fade = 1 - k if drawing is not None else k
            if fade > .02:
                p.setOpacity(fade)
                for a, b in gaps(spans):
                    self._off(p, polyline(piece(route.points, a, b)), hovered)
                p.setOpacity(1.0)
            for a, b in spans:
                self._lit(p, polyline(piece(route.points, a, b)), seg.color, hovered)
            self._ends(p, route, seg, spans)
        for seg in self.segments:
            route = self.routes.get(id(seg))
            if route is not None and route.plate is not None:
                hovered = seg.key is not None and seg.key in (self.hover, focus)
                self._label(p, route, seg, hovered)
        p.end()

    @staticmethod
    def _lit(p, path, color, hovered):
        p.setPen(QPen(QColor(color), 4.0 if hovered else 2.5, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    @staticmethod
    def _off(p, path, hovered):
        pen = QPen(QColor(IDLE_RING if hovered else TRACK), 2.0 if hovered else 1.5,
                   Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.FlatCap)
        pen.setDashPattern([3, 3])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    @staticmethod
    def _ends(p, route, seg, spans):
        """A small dot where a connector leaves and where it arrives, at the card's edge, in
        the connector's colour while the colour on screen touches that end (spans: the
        coloured parts, as fractions of its length): a connector drawing in lights its far
        dot as it arrives; a draining one greys its near dot first."""
        p.setPen(Qt.PenStyle.NoPen)
        lit = (any(a <= 1e-3 for a, _ in spans), any(b >= 1 - 1e-3 for _, b in spans))
        for (x, y), on in zip((route.points[0], route.points[-1]), lit, strict=True):
            p.setBrush(QColor(seg.color if on else TRACK))
            p.drawEllipse(QPointF(x, y), 3.5, 3.5)

    @staticmethod
    def _label(p, route, seg, hovered=False):
        """A connector's word on its plate (placed by _words), in its colour while it runs;
        brighter while the pointer (or the keyboard) is on its line."""
        plate = route.plate
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(BG))
        p.drawRoundedRect(plate, 9, 9)
        p.setFont(theme.font(11, "medium"))
        p.setPen(QColor(seg.color if seg.on else TEXT if hovered else QUIET))
        p.drawText(plate, int(Qt.AlignmentFlag.AlignCenter), route.text)


# --- the cards' parts ----------------------------------------------------------------------

class Code(QLabel):
    """A sound's code: a rounded square with its letter (V, C, M), tinted with its role while
    it runs, grey while it waits. The same code names the sound on every view."""

    def __init__(self, letter, color, size=20, name=""):
        super().__init__(letter)
        self.color, self.on = color, None
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAccessibleName(name or letter)
        self.paint(False)

    def paint(self, on):
        if on == self.on:
            return
        self.on = on
        size = self.height()  # a two-letter code (MR) is wider, never taller
        # The letter never drops below the 11 px Section step (an 18 px badge would give 10).
        back = theme.rgba(self.color, .2) if on else theme.rgba(WHITE, .08)
        ink = self.color if on else QUIET
        self.setStyleSheet(f"background: {back}; color: {ink}; border-radius: {round(size * .3)}px;"
                           f" font-size: {max(11, round(size * .55))}px; font-weight: 700;")


class Mark(QWidget):
    """A card's line glyph where it has no code: 튠 (a wave), a speaker, headphones, the other
    apps (four tiles: a neutral mark, never a letter that could read as V, C or M)."""

    def __init__(self, key, parent=None):
        super().__init__(parent)
        self.key = key
        self.setFixedSize(20, 20)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.rgba(WHITE, .08)))
        p.drawRoundedRect(QRectF(0, 0, 20, 20), 6, 6)
        p.translate(2, 2)
        pen = QPen(QColor(TEXT), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                   Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.key == "tune":
            path = QPainterPath(QPointF(3, 8))
            path.cubicTo(QPointF(5, 2.5), QPointF(6.5, 2.5), QPointF(8, 8))
            path.cubicTo(QPointF(9.5, 13.5), QPointF(11, 13.5), QPointF(13, 8))
            p.drawPath(path)
        elif self.key == "speaker":
            body = QPainterPath(QPointF(3, 6.5))
            for x, y in ((5.5, 6.5), (8.5, 3.5), (8.5, 12.5), (5.5, 9.5), (3, 9.5)):
                body.lineTo(x, y)
            body.closeSubpath()
            p.drawPath(body)
            p.drawArc(QRectF(7.5, 5, 5, 6), -60 * 16, 120 * 16)
        elif self.key == "apps":  # four app tiles
            for x, y in ((2.5, 2.5), (9, 2.5), (2.5, 9), (9, 9)):
                p.drawRoundedRect(QRectF(x, y, 4.5, 4.5), 1.2, 1.2)
        else:  # headphones
            p.drawArc(QRectF(3, 3, 10, 10), 0, 180 * 16)
            p.drawRoundedRect(QRectF(2.6, 8, 2.6, 4.4), 1, 1)
            p.drawRoundedRect(QRectF(10.8, 8, 2.6, 4.4), 1, 1)
        p.end()


def number_text(db) -> str:
    if db is None:
        return "—"
    return "무음" if db <= -100 else f"{db:.0f}"


def peak_db(peak):
    """A linear meter peak as dBFS (None for nothing measured)."""
    return None if not peak or peak <= 0 else 20 * math.log10(min(1.0, float(peak)))


class Level(QWidget):
    """A card's reading: the 44 px ring, a caption above the big tabular number, its unit."""

    def __init__(self, name):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.ring = Ring(44, None, name=name)
        row.addWidget(self.ring)
        words = QVBoxLayout()
        words.setContentsMargins(0, 0, 0, 0)
        words.setSpacing(0)
        self.caption = Elided(tone="quiet", size=11)
        self.caption.setMinimumWidth(56)
        words.addWidget(self.caption)
        line = QHBoxLayout()
        line.setSpacing(3)
        self.number = QLabel("—")
        self.number.setFont(theme.font(22, "semibold", tabular=True))
        self.number.setAccessibleName(name)
        line.addWidget(self.number, 0, Qt.AlignmentFlag.AlignBaseline)
        self.unit = QLabel("dB")
        polish(self.unit, tone="quiet", kind="small")
        line.addWidget(self.unit, 0, Qt.AlignmentFlag.AlignBaseline)
        line.addStretch(1)
        words.addLayout(line)
        row.addLayout(words, 1)

    def set_reading(self, db, caption, color, lit):
        """db: the reading (None: nothing measured); color: the ring's line colour; lit: the
        sound is in service. A reading that is not in service (a device my voice will use,
        measured while it waits) keeps its number, quiet, on a grey ring."""
        self.ring.set_role(color if lit else theme.IDLE_RING if db is not None else None)
        self.ring.set_db(db)
        text = number_text(db)
        if self.number.text() != text:
            self.number.setText(text)
        tone = "" if lit else "quiet"
        if self.number.property("tone") != tone:
            polish(self.number, tone=tone)
        unit = text not in ("—", "무음")
        if self.unit.isHidden() == unit:
            self.unit.setVisible(unit)
        self.caption.configure(text=caption)


class PathCard(Card):
    """A card on the board: a header (code or glyph, title, switch), one row under it (a
    popup or a line of state), and its reading (Level) with a control at its right. The
    fixed parts keep their places whatever the state: only words and colours change."""

    def __init__(self, title, mark, switch=None, name="", verb=""):
        super().__init__(margins=(18, 14, 18, 14), spacing=0)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        self.mark = mark
        head.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
        self.title = Elided(size=15, weight="semibold", mode=Qt.TextElideMode.ElideMiddle)
        self.title.configure(text=title)
        head.addWidget(self.title, 1)
        self.switch = switch
        self.verb = None
        if switch is not None:
            if verb:
                self.verb = verb_label(verb)
                head.addWidget(self.verb, 0, Qt.AlignmentFlag.AlignVCenter)
            head.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        holder = QWidget()
        holder.setFixedHeight(26)
        holder.setLayout(head)
        self.body.addWidget(holder)
        self.body.addSpacing(10)
        self.row = QHBoxLayout()
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(8)
        line = QWidget()
        line.setFixedHeight(28)
        line.setLayout(self.row)
        self.body.addWidget(line)
        # The reading sits at the card's foot: the room the card has over its parts opens
        # between the popup and the reading.
        self.body.addStretch(1)
        self.reading = QHBoxLayout()
        self.reading.setContentsMargins(0, 0, 0, 0)
        self.reading.setSpacing(10)
        self.level = Level(name or f"{title} 레벨")
        self.reading.addWidget(self.level, 1)
        # The control at the reading's right: a slider, a note, or the one fixing action
        # while the card's device is missing (a stack, so swapping them moves nothing).
        self.side = QStackedWidget()
        self.side.setObjectName("Side")
        self.side.setStyleSheet("QStackedWidget#Side { background: transparent; }")
        self.side.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.reading.addWidget(self.side, 0, Qt.AlignmentFlag.AlignVCenter)
        bottom = QWidget()
        bottom.setFixedHeight(46)
        bottom.setLayout(self.reading)
        self.body.addWidget(bottom)

    def set_title(self, text):
        self.title.configure(text=text)

    def add_side(self, widget):
        self.side.addWidget(widget)
        return widget

    def show_side(self, widget):
        if self.side.currentWidget() is not widget:
            self.side.setCurrentWidget(widget)


def verb_label(text) -> QLabel:
    """What a card's switch does, in 11px secondary before it (공유, 듣기, 켜기, 보내기). The
    words never change with the switch's state, and the label keeps its width."""
    label = QLabel(text)
    label.setFont(theme.font(11, "medium"))
    polish(label, tone="quiet")
    label.setFixedWidth(math.ceil(QFontMetricsF(label.font()).horizontalAdvance(text)) + 2)
    label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return label


def note(lines=1, align=Qt.AlignmentFlag.AlignRight) -> QLabel:
    """A quiet note beside a reading (the tuner's engine and delay, the send target)."""
    label = QLabel("")
    polish(label, tone="quiet", kind="small")
    label.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
    label.setWordWrap(lines > 1)
    return label


def list_head(mark, title, right=None) -> tuple[QWidget, QLabel]:
    """A list card's header: its glyph, its title, and a quiet word or control at the right."""
    holder = QWidget()
    holder.setFixedHeight(26)
    head = QHBoxLayout(holder)
    head.setContentsMargins(0, 0, 0, 0)
    head.setSpacing(8)
    head.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
    label = Elided(size=15, weight="semibold")
    label.configure(text=title)
    head.addWidget(label, 1)
    if right is not None:
        head.addWidget(right, 0, Qt.AlignmentFlag.AlignVCenter)
    return holder, label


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
    p.setBrush(QColor(theme.rgba(WHITE, .08)))
    p.drawRoundedRect(QRectF(0, 0, size, size), 6, 6)
    p.setPen(QPen(QColor(QUIET), 1.3))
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


class AppRow(QWidget):
    """One app in the 다른 앱 card: its own icon (22 px), its name, a 14 px ring and its state
    in tabular figures. The engine reports no level per app, so the ring says only whether it
    plays (blue) or waits (grey), and the words say 재생 중 or 대기, never a made-up dB."""

    def __init__(self, first=False):
        super().__init__()
        self.first = first
        self.setFixedHeight(APP_ROW)
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        self.icon = QLabel()
        self.icon.setFixedSize(22, 22)
        line.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.name = Elided(size=13)
        line.addWidget(self.name, 1)
        self.ring = Ring(14, None)
        line.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignVCenter)
        self.state = QLabel("")
        self.state.setFont(theme.font(12, tabular=True))
        self.state.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.state.setFixedWidth(math.ceil(QFontMetricsF(self.state.font()).horizontalAdvance("재생 중")) + 4)
        line.addWidget(self.state)
        self.icon_key = None

    def _parts(self, icon, ring):
        for widget, shown in ((self.icon, icon), (self.ring, ring), (self.state, ring)):
            if widget.isHidden() == shown:
                widget.setVisible(shown)

    def show_app(self, app, icon):
        """app: an AppSound; icon: its program's icon (a QPixmap), or None for the glyph."""
        live = app.playing and not app.muted
        key = (id(icon), live)
        if key != self.icon_key:
            self.icon_key = key
            pixmap = icon if icon is not None else app_glyph()
            self.icon.setPixmap(pixmap if live else faded(pixmap))
        self._parts(True, True)
        state = "음소거" if app.muted else "재생 중" if app.playing else "대기"
        self.name.configure(text=app.name, tone="" if live else "quiet")
        # 재생 중 in the 앱별 믹서 tag's words: apps blue lifted toward white (4.5:1 or more).
        ink = theme.mix(CHROME, theme.WHITE, .35) if live else theme.QUIET
        if self.state.styleSheet() != f"color: {ink};":
            self.state.setStyleSheet(f"color: {ink};")
        if self.state.text() != state:
            self.state.setText(state)
        self.ring.set_role(CHROME if live else None)
        self.ring.set_db(None)
        where = f"{app.output}에서 " if app.output else ""
        tip = app.name + (f" ({app.session})" if app.session and app.session != app.name else "")
        tip += f"\n{where}{state}" if app.playing or app.muted else f"\n{state}"
        self.setToolTip(tip)
        self.setAccessibleName(f"{app.name}, {state}")
        self.setAccessibleDescription(tip.replace("\n", ", "))

    def show_words(self, text, tip=""):
        """A row of words only: 외 N개 (with the rest as its tooltip), or the empty card."""
        self._parts(False, False)
        self.name.configure(text=text, tone="quiet")
        self.setToolTip(tip)
        self.setAccessibleName(text)
        self.setAccessibleDescription(tip)

    def paintEvent(self, _event):
        if self.first:
            return
        p = QPainter(self)
        p.setPen(QPen(QColor(LINE), 1))
        x = self.name.x() if self.icon.isVisible() else 0
        p.drawLine(QPointF(x, .5), QPointF(self.width(), .5))
        p.end()


class AppsCard(Card):
    """다른 앱: every app the volume engine reports besides Chrome (which has its own card), as
    rows: playing first, then the idle ones greyed. The card's height is fixed: four rows,
    then one row 외 N개 with the rest in its tooltip."""

    SHOWN = APP_SLOTS - 1

    def __init__(self):
        super().__init__(margins=(18, 14, 18, 14), spacing=0)
        self.setAccessibleName("다른 앱")
        self.count = QLabel("")
        self.count.setFont(theme.font(11, "medium", tabular=True))
        polish(self.count, tone="quiet")
        self.count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.mark = Mark("apps")
        head, self.title = list_head(self.mark, "다른 앱", self.count)
        self.body.addWidget(head)
        self.body.addSpacing(8)
        self.rows = [AppRow(first=i == 0) for i in range(APP_SLOTS)]
        for row in self.rows:
            self.body.addWidget(row)
            row.hide()
        self.body.addStretch(1)
        self.shown_apps = ()

    def set_apps(self, apps, icons=None):
        """apps: AppSound, in the order to show (playing first); icons: key -> QPixmap."""
        icons = icons or {}
        apps = list(apps)
        playing = [a for a in apps if a.playing and not a.muted]
        count = f"재생 중 {len(playing)}" if apps else ""
        if self.count.text() != count:
            self.count.setText(count)
        if not apps:
            used = 1
            self.rows[0].show_words("재생 중인 앱 없음")
        elif len(apps) <= self.SHOWN:
            used = len(apps)
            for row, app in zip(self.rows, apps, strict=False):
                row.show_app(app, icons.get(app.key))
        else:
            used = APP_SLOTS
            for row, app in zip(self.rows, apps[:self.SHOWN], strict=False):
                row.show_app(app, icons.get(app.key))
            rest = apps[self.SHOWN:]
            self.rows[-1].show_words(f"외 {len(rest)}개", "\n".join(
                f"{a.name}, {'재생 중' if a.playing and not a.muted else '음소거' if a.muted else '대기'}"
                for a in rest))
        for index, row in enumerate(self.rows):
            if row.isHidden() == (index < used):
                row.setVisible(index < used)
        self.shown_apps = tuple(apps)
        names = ", ".join(a.name for a in playing)
        idle = ", ".join(a.name for a in apps if a not in playing)
        self.setAccessibleDescription(", ".join(w for w in (
            f"재생 중: {names}" if names else "재생 중인 앱 없음", f"대기: {idle}" if idle else "") if w))

    def words(self):
        return [row.name.full() for row in self.rows if not row.isHidden()]


class OutputRow(QWidget):
    """One device in 듣는 장치: a 14 px ring, the device's name, a switch for my voice on it
    (목소리), and under them what is heard there with its 음량 button. Every device row is
    this same row, so neither output reads as the lesser one."""

    def __init__(self, switch, volume, fix=None):
        super().__init__()
        self.setFixedHeight(OUT_ROW)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        self.ring = Ring(14, None)
        keep = self.ring.sizePolicy()
        keep.setRetainSizeWhenHidden(True)  # an empty slot's words line up with the names
        self.ring.setSizePolicy(keep)
        top.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignVCenter)
        self.name = Elided(size=13, weight="medium", mode=Qt.TextElideMode.ElideMiddle)
        top.addWidget(self.name, 1)
        self.verb = verb_label("목소리")
        top.addWidget(self.verb, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addSpacing(-4)
        self.switch = switch
        top.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        upper = QWidget()
        upper.setFixedHeight(24)
        upper.setLayout(top)
        box.addWidget(upper)
        under = QHBoxLayout()
        under.setContentsMargins(24, 0, 0, 0)
        under.setSpacing(8)
        self.caption = Elided(tone="quiet", size=12)
        under.addWidget(self.caption, 1)
        self.side = QStackedWidget()
        self.side.setObjectName("Side")
        self.side.setStyleSheet("QStackedWidget#Side { background: transparent; }")
        self.side.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.volume = volume
        self.side.addWidget(volume)
        self.fix = fix
        if fix is not None:
            self.side.addWidget(fix)
        under.addWidget(self.side, 0, Qt.AlignmentFlag.AlignVCenter)
        lower = QWidget()
        lower.setFixedHeight(28)
        lower.setLayout(under)
        box.addWidget(lower)

    def show_device(self, name, caption, color=None, db=None, on=False, empty=False, tip=""):
        """name: the device as people name it; caption: what is heard there and how; color:
        the ring's colour while lit; db: its reading on the shared scale (silence draws
        nothing); empty: a slot with no device (its words only)."""
        self.name.configure(text=name, tone="quiet" if empty else "", tip=tip)
        self.caption.configure(text=caption, tip=tip)
        self.ring.set_role(color if on and not empty else None)
        self.ring.set_db(db if on and db is not None and db > -100 else None)
        self.ring.setVisible(not empty)
        if self.side.isHidden() != empty:
            self.side.setVisible(not empty)
        self.setAccessibleName(name)
        self.setAccessibleDescription(", ".join(w for w in (caption, tip) if w))

    def show_side(self, widget):
        if self.side.currentWidget() is not widget:
            self.side.setCurrentWidget(widget)

    def show_switch(self, shown):
        for widget in (self.verb, self.switch):
            if widget.isHidden() == shown:
                widget.setVisible(shown)


class OutputCard(Card):
    """듣는 장치, a device list: one row per output that matters now (the device my voice is
    heard on, and the one more that plays: the Windows default, Chrome's device, a mirror),
    each the same OutputRow with a hairline between, then 장치 추가… (a popup of the other
    devices: the one picked becomes my voice's device) and 외 N개 for more devices sounding.
    The rows are fixed slots: the card never grows or shifts."""

    def __init__(self, rows, picker):
        super().__init__(margins=(18, 14, 18, 14), spacing=0)
        self.setAccessibleName("듣는 장치")
        self.mark = Mark("headphones")
        head, self.title = list_head(self.mark, "듣는 장치")
        self.body.addWidget(head)
        self.body.addSpacing(8)
        self.rows = list(rows)
        for index, row in enumerate(self.rows):
            if index:
                rule = QWidget()
                rule.setFixedHeight(OUT_RULE)
                line = QVBoxLayout(rule)
                line.setContentsMargins(24, 4, 0, 4)
                line.addWidget(separator())
                self.body.addWidget(rule)
            self.body.addWidget(row)
        self.body.addSpacing(8)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(8)
        self.picker = picker
        bottom.addWidget(picker, 0, Qt.AlignmentFlag.AlignVCenter)
        bottom.addStretch(1)
        self.more = QLabel("")
        polish(self.more, tone="quiet", kind="small")
        bottom.addWidget(self.more, 0, Qt.AlignmentFlag.AlignVCenter)
        holder = QWidget()
        holder.setFixedHeight(28)
        holder.setLayout(bottom)
        self.body.addWidget(holder)
        self.body.addStretch(1)

    def show_more(self, names):
        """More devices sounding than the rows show: 외 N개, the rest in the tooltip."""
        text = f"외 {len(names)}개" if names else ""
        if self.more.text() != text:
            self.more.setText(text)
            tip = "\n".join(names) + "\n에서도 소리가 납니다" if names else ""
            self.more.setToolTip(tip)
            self.more.setAccessibleName(text)
            self.more.setAccessibleDescription(tip.replace("\n", ", "))


class Summary(QFrame):
    """The band under the board: three parts, each what one listener gets. Its height is
    fixed; long words are cut, with the whole sentence as the tooltip."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Group")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(112)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.parts = []
        for index in range(3):
            if index:
                rule = QWidget()
                rule.setFixedWidth(1)
                rule.setStyleSheet(f"background: {LINE};")
                row.addWidget(rule)
            part = QWidget()
            box = QVBoxLayout(part)
            box.setContentsMargins(20, 14, 20, 12)
            box.setSpacing(6)
            head = Elided(tone="quiet", size=11, weight="semibold")
            box.addWidget(head)
            line = QHBoxLayout()
            line.setSpacing(6)
            codes = {letter: Code(letter, color, 18, name)
                     for letter, color, name in (("V", VOICE, "내 목소리"), ("C", CHROME, "Chrome"))}
            for code in codes.values():
                code.paint(True)
                line.addWidget(code)
            main = Elided(size=13, weight="medium")
            line.addWidget(main, 1)
            box.addLayout(line)
            detail = QLabel("")
            polish(detail, tone="quiet", kind="small")
            detail.setWordWrap(True)
            detail.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            box.addWidget(detail, 1)
            row.addWidget(part, 1)
            self.parts.append((head, codes, main, detail))

    def show_part(self, index, title, main, detail, voice=False, chrome=False, tone="quiet"):
        head, codes, text, words = self.parts[index]
        head.configure(text=title)
        codes["V"].setVisible(voice)
        codes["C"].setVisible(chrome)
        text.configure(text=main)
        if words.text() != detail:
            words.setText(detail)
        # Quiet, or yellow when the detail names a setting to check (needs-attention).
        if words.property("tone") != tone:
            polish(words, tone=tone, kind="small")

    def words(self):
        return [w for head, _, main, detail in self.parts
                for w in (head.full(), main.full(), detail.text())]


class ColourKey(QWidget):
    """What the connectors' colours mean, as small samples of the connectors themselves."""

    KEYS = ((VOICE, "내 목소리"), (CHROME, "앱 소리"), (VIRTUAL, "가상 마이크로 가는 소리"),
            (LISTEN, "최종 입력 듣기"), (None, "꺼진 길"))

    def __init__(self):
        super().__init__()
        self.setFixedHeight(16)
        self.setAccessibleName("색 안내: " + ", ".join(words for _, words in self.KEYS))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = theme.font(11)
        fm = QFontMetricsF(font)
        p.setFont(font)
        x, y = 0.0, self.height() / 2
        for color, words in self.KEYS:
            line = QPainterPath(QPointF(x, y))
            line.lineTo(x + 20, y)
            if color is None:
                pen = QPen(QColor(IDLE_RING), 1.5, Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.FlatCap)
                pen.setDashPattern([3, 3])
            else:
                pen = QPen(QColor(color), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawPath(line)
            p.setPen(QColor(QUIET))
            p.drawText(QRectF(x + 28, 0, fm.horizontalAdvance(words) + 4, self.height()),
                       int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), words)
            x += 28 + fm.horizontalAdvance(words) + 26
        p.end()


