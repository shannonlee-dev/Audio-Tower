"""The app shell: the Mac window (sidebar, unified toolbar), the 소리 길 page (the cards and
their connectors, the summary band, the Windows device list) and the other pages."""

from __future__ import annotations

import os
import queue
import threading
import time

from PySide6.QtCore import QEvent, QFileInfo, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileIconProvider,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import APP_NAME
from ..core.meter_text import db_label
from ..core.routes import (
    AUDIBLE_PEAK,
    bare_name,
    companion,
    default_monitor_target,
    device_label,
    device_title,
    is_cable,
    map_output,
    routes,
)
from ..tune.presets import PRESETS, version_label
from ..ui.dialogs import messagebox
from ..ui.routing import (
    BUSY,
    CAPTURE_UNKNOWN,
    ENGINE_DETAIL,
    NO_CABLE,
    NO_EARPHONES,
    NO_ENGINE,
    NO_MIC,
    NO_OUTPUT,
    STOP_PARTS,
    blockers,
    cable_pair,
    capture_off,
    listen_part,
    obj,
    record_part,
    record_rows,
    routing,
    send_part,
)
from . import theme
from .app_mixer import Elided, initial
from .dialogs import explain
from .kit import UNDO_MS, Appear, Combo, Switch, Watch, pill, set_why
from .paths import (
    AppsCard,
    AppSound,
    Board,
    Code,
    ColourKey,
    Mark,
    OutputCard,
    OutputRow,
    PathCard,
    Summary,
    note,
    peak_db,
)
from .shell import FOLD_BELOW, HelpButton, Sidebar, Toolbar, status_ring
from .stations import NO_DEVICES, NO_DEVICES_WHY, Stations
from .theme import (
    AMBER,
    CHROME,
    PANEL,
    TEXT,
    VIRTUAL,
    VOICE,
    polish,
)

CABLE_SITE = "https://vb-audio.com/Cable/"
# The four views: (key, sidebar and toolbar title, the method that shows it); Ctrl+1..4 in
# this order.
VIEWS = (("map", "소리 길", "show_map"), ("mixer", "앱별 믹서", "show_mixer"),
         ("video", "녹화 소리", "show_video"), ("studio", "녹음실", "show_studio"))
STOP_TEXT = "모두 중지"
STOP_TIP = f"{STOP_PARTS}를 모두 끕니다 (Ctrl+Shift+X)"
LISTEN_TEXT = "최종 입력 듣기"
# Two engines, each named by what it does wherever it is mentioned: 튠 엔진 is ta_tune.dll
# (tune, low-latency listening, the virtual mic and the Chrome share), 볼륨 엔진 is the
# VolumeBooster host (app volumes and boost). The warning line's and the cards' 튠 엔진 words
# read app.autotune_ready, the one load state the studio reads too, so the screens cannot
# disagree.
ENGINE_HINT = ("튠 엔진을 불러오지 못해 가상 마이크와 Chrome 공유를 쓸 수 없습니다. "
               "앱을 다시 설치하세요.")
ENGINE_SHARE = "튠 엔진을 불러오지 못해 공유할 수 없습니다."
ENGINE_SHORT = "튠 엔진 없음"  # a card's short state while the warning line says why
# The 볼륨 엔진 starts only with the 튠 엔진 loaded, so this is the mixer's only reason to stay shut.
MIXER_OFF = "튠 엔진을 불러오지 못해 앱별 믹서를 열 수 없습니다. 앱을 다시 설치하세요."
NO_READING = "— dB"  # a level readout with nothing measured: an empty value, not a state
# The warning line with nothing to warn about: what the page does.
GUIDE = ("마이크를 켜면 듣는 장치와 가상 마이크로 보낼 수 있습니다. "
         "연결선을 누르면 그 길이 켜지거나 꺼집니다.")
DETACHED = "선택한 출력 장치가 분리됐습니다. 듣는 장치 카드의 장치 추가에서 다른 장치를 고르세요."
ADD_DEVICE = "장치 추가…"
# The 앱 소리 출력 card's one sentence: what goes to the device its popup picks.
HUB_SENTENCE = "Chrome과 다른 앱 소리가 이 장치로 나갑니다."
SAME_AS_MIC = "마이크와 같은 장치"
# What the tuner's switch needs while it cannot be pressed.
TUNE_OFF = "마이크를 켜면 튠을 켜고 끌 수 있습니다."
# 녹화 소리's picks before that page was opened: its first choices.
RECORD_DEFAULTS = ("게임", "꺼짐")


def label(text="", kind=None, tone=None, parent=None) -> QLabel:
    widget = QLabel(text, parent)
    polish(widget, **{k: v for k, v in (("kind", kind), ("tone", tone)) if v})
    return widget


class Readout(QLabel):
    """A level reading that keeps its width: tabular figures. Without a width it is as wide
    as the widest reading it can show, so the number sits beside what it measures."""

    WIDEST = ("-00.0 dB", "측정 대기", NO_READING)

    def __init__(self, text=NO_READING, width=None):
        super().__init__(text)
        self.setFont(theme.font(13, "semibold", tabular=True))
        if width is None:
            width = max(self.fontMetrics().horizontalAdvance(t) for t in self.WIDEST) + 4
        self.setFixedWidth(width)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


def gain(value, maximum, role, name, command):
    """A card's gain slider with its percent beside it: (row widget, slider)."""
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)
    control = QSlider(Qt.Orientation.Horizontal)
    control.setRange(0, maximum)
    control.setValue(value)
    control.setMinimumWidth(80)
    control.setMaximumWidth(150)
    control.setAccessibleName(name)
    control.setToolTip(name)
    polish(control, role=role)
    percent = Readout(f"{value}%", 44)
    percent.setFont(theme.font(12, tabular=True))
    polish(percent, tone="quiet")

    def change(v):
        percent.setText(f"{v}%")
        command(int(v))

    control.valueChanged.connect(change)
    row.addWidget(control, 1)
    row.addWidget(percent)
    control.get = control.value
    control.set = control.setValue
    return holder, control


def fix(text, action) -> QWidget:
    """A card's one fixing action while its device is missing, at the reading's right."""
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.addStretch(1)
    row.addWidget(pill(text, action))
    return holder


def link(text, action, tip="") -> QWidget:
    """A small bordered push button inside a card (Volume Booster, 듣는 앱, 음량): a control
    that reads as one, never as a label."""
    button = pill(text, action)
    if tip:
        button.setToolTip(tip)
    return button


def volume_text(row) -> str:
    """A device's 음량 button: its Windows volume when known, 음소거 while muted."""
    if row is None:
        return "음량"
    if row.muted:
        return "음소거"
    return "음량" if row.percent is None else f"음량 {row.percent}%"


def volume_button(action) -> QWidget:
    """음량 for an output card: as wide as its widest reading, so the card never shifts."""
    button = link("음량 100%", action, "Windows 음량과 음소거를 바꿉니다")
    button.setMinimumWidth(button.sizeHint().width())
    button.setText("음량")
    return button


class Sheet(QDialog):
    """A small modal panel for one setting (device volume, Chrome share level)."""

    def __init__(self, parent, title, heading, note, color=TEXT):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setObjectName("Sheet")
        self.setStyleSheet(f"QDialog#Sheet {{ background: {PANEL}; }}")
        self.appear = Appear(self)  # fades in where Windows puts it
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(24, 22, 24, 20)
        self.box.setSpacing(0)
        title_label = label(heading, kind="title")
        title_label.setWordWrap(True)
        title_label.setMinimumWidth(380)
        self.box.addWidget(title_label)
        self.box.addSpacing(6)
        note_label = label(note, tone="quiet")
        note_label.setWordWrap(True)
        self.box.addWidget(note_label)
        self.box.addSpacing(18)

    def slider(self, value, role, on_change):
        row = QHBoxLayout()
        control = QSlider(Qt.Orientation.Horizontal)
        control.setRange(0, 100)
        control.setValue(int(value))
        control.setAccessibleName(self.windowTitle())
        polish(control, role=role)
        readout = Readout(f"{int(value)}%", 56)
        control.valueChanged.connect(lambda v: (readout.setText(f"{v}%"), on_change(v)))
        row.addWidget(control, 1)
        row.addSpacing(12)
        row.addWidget(readout)
        self.box.addLayout(row)
        return control

    def buttons(self, *items):
        """(text, action, primary) at the bottom right; the primary one (filled, Enter) is
        placed rightmost, as macOS orders a sheet's buttons."""
        self.box.addSpacing(20)
        row = QHBoxLayout()
        row.addStretch(1)
        ordered = sorted(items, key=lambda item: bool(item[2]))  # stable: the rest keep order
        for text, action, primary in ordered:
            button = pill(text, action, role="paper", on=primary)
            row.addWidget(button)
            if primary:
                button.setDefault(True)
        self.box.addLayout(row)

    def showEvent(self, event):
        super().showEvent(event)
        self.appear.open(None)


class AppNames:
    """The programs behind the volume engine's sessions, as people know them: "msedge" is
    Microsoft Edge, with its own icon. lookup(key) (the platform's app_identity: the exe path
    and its FileDescription, or None) runs once per app on a worker thread; the cards read
    the cache. An app not found yet is asked again after RETRY seconds. With no lookup (off
    Windows) every app keeps its session name and the neutral glyph."""

    RETRY = 20.0

    def __init__(self, lookup):
        self.lookup = lookup
        self.found: dict = {}  # key -> Identity or None
        self.asked: dict = {}  # key -> when it was last asked
        self.icons: dict = {}  # exe path -> QPixmap
        self.jobs: queue.Queue = queue.Queue()
        self.worker = None

    def want(self, keys):
        if self.lookup is None:
            return
        now = time.monotonic()
        for key in keys:
            if self.found.get(key) is not None:
                continue
            if now - self.asked.get(key, -self.RETRY) < self.RETRY:
                continue
            self.asked[key] = now
            self.jobs.put(key)
        if not self.jobs.empty() and self.worker is None:
            self.worker = threading.Thread(target=self._run, name="App names", daemon=True)
            self.worker.start()

    def _run(self):
        while True:
            key = self.jobs.get()
            try:
                self.found[key] = self.lookup(key)
            except Exception:  # noqa: BLE001 - a process gone or denied: keep the session name
                self.found[key] = None

    def name(self, key, fallback):
        found = self.found.get(key)
        return (found.name if found is not None and found.name else "") or fallback

    def icon(self, key):
        """The program's own icon at 22 px (on the UI thread, once per exe), or None."""
        found = self.found.get(key)
        if found is None or not found.path:
            return None
        if found.path not in self.icons:
            icon = QFileIconProvider().icon(QFileInfo(found.path))
            pixmap = icon.pixmap(QSize(22, 22), 2.0) if not icon.isNull() else None
            self.icons[found.path] = pixmap if pixmap is not None and not pixmap.isNull() else None
        return self.icons[found.path]


class Console:
    def __init__(self, app):
        self.app = app
        self.root, self.view = app.root, app.view
        root = self.root
        self.services = app.platform.console
        self.stereo = self.services.stereo(app.audio, app.native_audio)
        self.preview = self.services.preview(app.audio)
        self.restore_dual = False
        self.endpoints = None
        self.host = self.services.audio_host() if app.native_audio else None
        self.node_devices = {}
        self.app_mixer = None
        self.video = None
        self.refresh_at = 0
        # Windows' Game Bar capture switches (sound, microphone), read with the device scan:
        # what a recording can hold at all, for 녹화 소리 and the summary band alike.
        self.capture = CAPTURE_UNKNOWN
        self.cable = None
        self.closed = False
        self.fault = ""
        self.paths = routes({}, "")
        # The device my voice left when 튠 → 기본 출력 switched it (not mirrored), and how
        # to undo that: "start" stops the mic it started, "cable" returns to the virtual mic.
        self.voice_home, self.voice_home_undo = "", ""
        self.undo, self.undo_id = None, None  # what 모두 중지 turned off, for 다시 켜기
        root.title(APP_NAME)
        icon = theme.asset("audio-tower.ico")
        if icon.exists():
            root.setWindowIcon(QIcon(str(icon)))

        studio = root.takeCentralWidget() or self.view.body
        shell = QWidget()
        shell.setObjectName("Root")
        window = QHBoxLayout(shell)
        window.setContentsMargins(0, 0, 0, 0)
        window.setSpacing(0)
        self.sidebar = Sidebar(VIEWS, self)
        window.addWidget(self.sidebar)
        main = QWidget()
        main.setObjectName("Main")
        outer = QVBoxLayout(main)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._toolbar())
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        window.addWidget(main, 1)
        Watch(shell, QEvent.Type.Resize, lambda: self._fold(shell.width() < FOLD_BELOW))
        self.home = self._map_page()
        self.stack.addWidget(self.home)
        self.stack.addWidget(studio)
        root.setCentralWidget(shell)
        self.show_map()
        self._place(1840, 940)
        root.bind("<Control-Shift-X>", lambda _: self.stop_all())
        for number, (_key, _text, action) in enumerate(VIEWS, 1):
            root.bind(f"<Control-Key-{number}>", lambda _, name=action: getattr(self, name)())
        root.on_destroy(self.close)
        self.tick_id = root.after(80, self.tick)

    # --- building ------------------------------------------------------------------------
    def _toolbar(self):
        """The unified toolbar: the view's title, then the help button (F1), final listen and
        모두 중지. The sidebar's rows are the views (Ctrl+1..4); its footer is the status."""
        self.toolbar = bar = Toolbar()
        self.tabs = self.sidebar.items
        self.map_button, self.mixer_button = self.tabs["map"], self.tabs["mixer"]
        self.video_button, self.studio_button = self.tabs["video"], self.tabs["studio"]
        # The F1 sheet, findable without knowing F1.
        self.keys_button = HelpButton(self.app.show_shortcuts, "모든 단축키 보기 (F1)")
        bar.add(self.keys_button)
        self.preview_button = Switch(LISTEN_TEXT, self.toggle_preview)
        self.preview_button.setAccessibleName(LISTEN_TEXT)
        self.preview_button.setToolTip("가상 마이크로 나가는 소리를 듣는 장치로 듣습니다")
        bar.add(self.preview_button, gap=8)
        self.stop_button = pill(STOP_TEXT, self.stop_or_undo)
        self.stop_button.setToolTip(STOP_TIP)
        # 다시 켜기 takes the same place for a while: keep the bar from shifting.
        self.stop_button.setText("다시 켜기")
        width = self.stop_button.sizeHint().width()
        self.stop_button.setText(STOP_TEXT)
        self.stop_button.setMinimumWidth(max(width, self.stop_button.sizeHint().width()) + 8)
        stop_look(self.stop_button, busy=False, undo=False)
        bar.add(self.stop_button, gap=8)
        return bar

    def _map_page(self):
        """소리 길: the warning line, the board (cards and connectors), the summary band and
        its colour key, then every Windows device. The page scrolls; nothing on it moves when
        a state changes."""
        page = QWidget()
        page.setObjectName("Page")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.viewport().setAutoFillBackground(False)
        outer.addWidget(scroll)
        self.map_scroll = scroll
        # The page's column is no wider than the board draws (Board.MAX_WIDTH): on a wide
        # window the board, its summary and the device list stay together, centred.
        holder = QWidget()
        holder.setObjectName("Page")
        scroll.setWidget(holder)
        centre = QHBoxLayout(holder)
        centre.setContentsMargins(0, 0, 0, 0)
        content = QWidget()
        content.setObjectName("Page")
        content.setMaximumWidth(Board.MAX_WIDTH + 56)
        centre.addStretch(0)  # these two share only what the capped column leaves
        centre.addWidget(content, 1)
        centre.addStretch(0)
        column = QVBoxLayout(content)
        column.setContentsMargins(28, 16, 28, 28)
        column.setSpacing(0)
        # The page's one warning line: the cause the system reports first, or what the page
        # does. Yellow (or red for an error) only when there is something to fix.
        self.explain = Elided(tone="quiet")
        self.explain.setFixedHeight(20)
        self.explain.setAccessibleName("안내")
        column.addWidget(self.explain)
        column.addSpacing(10)
        self.diagram = Board()
        self.diagram.chosen.connect(lambda _kind, key: self.toggle_edge(key))
        column.addWidget(self.diagram)
        self._cards()
        column.addSpacing(18)
        self.summary = Summary()
        self.summary.setAccessibleName("소리 요약")
        column.addWidget(self.summary)
        column.addSpacing(12)
        self.colour_key = ColourKey()
        column.addWidget(self.colour_key)
        column.addSpacing(36)
        column.addLayout(self._devices())
        column.addStretch(1)
        self._tab_order()
        return page

    def _cards(self):
        """The six cards on the board, each with the controls of its own sound (my output's card
        also carries the one more output on its bottom line)."""
        board = self.diagram

        # 내 목소리: the mic, its input level, its gain, and the mic switch.
        self.voice = Switch("", self.toggle_voice)
        self.voice.setAccessibleName("마이크")
        self.voice_code = Code("V", VOICE, name="내 목소리")
        card = self.voice_card = PathCard("내 목소리", self.voice_code, self.voice, "입력 레벨",
                                          verb="켜기")
        self.mic = Combo()
        self.mic.set_empty("마이크 없음")
        self.mic.setAccessibleName("마이크")
        self.mic.bind("<<ComboboxSelected>>", lambda _: self.select(self.mic, self.view.mic))
        card.row.addWidget(self.mic, 1)
        holder, self.mic_gain = gain(100, 200, "voice", "내 목소리 음량", self.voice_gain)
        self.voice_side = card.add_side(holder)
        self.mic_fix = card.add_side(fix("새로고침", self.rescan))
        board.put("voice", card)

        # Chrome: where it plays, the share switch, its level and the share's gain.
        self.share = Switch("", self.toggle_share)
        self.share.setAccessibleName("Chrome 공유")
        self.share.setToolTip("Chrome 소리를 가상 마이크로 보냅니다")
        self.chrome_code = Code("C", CHROME, name="Chrome")
        card = self.chrome_card = PathCard("Chrome", self.chrome_code, self.share, "Chrome 레벨",
                                            verb="공유")
        self.chrome_line = Elided(size=13)
        card.row.addWidget(self.chrome_line, 1)
        self.booster = link("", self.show_mixer, "앱별 믹서에서 조절합니다")
        self.booster.hide()
        card.row.addWidget(self.booster)
        holder, self.chrome_gain = gain(35, 100, "chrome", "Chrome 공유 음량", self.share_gain)
        card.add_side(holder)
        board.put("chrome", card)

        # 튠: its switch and preset, the level it sends on, the engine and its delay.
        self.tune = Switch("", lambda: self.toggle_edge("tune"))
        self.tune.setAccessibleName("튠")
        card = self.tune_card = PathCard("튠", Mark("tune"), self.tune, "보내는 레벨", verb="켜기")
        self.preset = Combo()
        self.preset.setAccessibleName("튠 프리셋")
        self.preset.configure(values=[version_label(v) for v in PRESETS])
        self.preset.bind("<<ComboboxSelected>>", lambda _: self.choose_preset())
        card.row.addWidget(self.preset, 1)
        self.engine_note = card.add_side(note(2))
        self.engine_note.setMinimumWidth(96)
        board.put("tune", card)

        # 앱 소리 출력 (the Windows default output): the device Chrome and the other apps play
        # to, as a popup that changes it, and one sentence. The apps themselves are sources:
        # they have their own cards on the left.
        card = self.windows_card = PathCard("앱 소리 출력", Mark("speaker"))
        self.output_titles = {}  # endpoint name -> Windows' own device name, for the popups
        self.default_output = Combo()
        self.default_output.setAccessibleName("앱 소리 출력 장치 (Windows 기본 출력)")
        self.default_output.setToolTip("게임, 브라우저, 알림 등 다른 앱의 소리가 나가는 곳 (내 목소리는 아님)")
        self.default_output.set_display(self.device_name)
        self.default_output.bind("<<ComboboxSelected>>", lambda _: self.make_default())
        card.row.addWidget(self.default_output, 1)
        card.level.hide()
        card.side.hide()
        self.hub_note = note(2, Qt.AlignmentFlag.AlignLeft)
        self.hub_note.setText(HUB_SENTENCE)
        card.body.insertSpacing(3, 10)
        card.body.insertWidget(4, self.hub_note)
        board.put("windows", card)

        # 다른 앱: every app the volume engine reports besides Chrome, with its own icon and
        # name (looked up once per app, off the UI thread).
        self.apps_card = AppsCard()
        services = getattr(self, "services", None)
        self.app_names = AppNames(getattr(services, "app_identity", None))
        board.put("apps", self.apps_card)

        # 듣는 장치: a device list. One row per output that matters now, each with its ring,
        # its name, what is heard there, its 음량 and a 목소리 switch (my voice on that
        # device: the first row's is the monitor, the second's the 기본 출력/동시 듣기
        # branch); then 장치 추가…, which picks my voice's device.
        self.local = Switch("", lambda: self.toggle_edge(self.lane_key(0)))
        self.local.setAccessibleName("내 목소리 듣기")
        self.output_volume = volume_button(lambda: self.lane_dialog(0))
        self.output_fix = fix("새로고침", self.rescan)
        self.branch = Switch("", lambda: self.toggle_edge(self.lane_key(1)))
        self.branch.setAccessibleName("기본 출력으로 듣기")
        self.second_volume = volume_button(lambda: self.lane_dialog(1))
        rows = (OutputRow(self.local, self.output_volume, self.output_fix),
                OutputRow(self.branch, self.second_volume))
        self.output = Combo()
        self.output.face = ADD_DEVICE
        self.output.set_empty(ADD_DEVICE)
        self.output.set_display(self.device_name)
        self.output.setAccessibleName("장치 추가: 내 목소리를 들을 장치 고르기")
        self.output.setToolTip("고른 장치에서 내 목소리를 듣습니다")
        # The popup's text field leaves 10 px at the left and 28 at the chevron.
        width = self.output.fontMetrics().horizontalAdvance(ADD_DEVICE) + 80
        self.output.setFixedWidth(width)
        self.output.bind("<<ComboboxSelected>>", lambda _: self.app.choose_local(self.output.get()))
        card = self.output_card = OutputCard(rows, self.output)
        board.put("outputs", card)

        # 가상 마이크: VB-CABLE, who listens, the level sent and its target.
        self.virtual = Switch("", lambda: self.toggle_edge("virtual"))
        self.virtual.setAccessibleName("가상 마이크로 보내기")
        self.virtual_code = Code("M", VIRTUAL, name="가상 마이크")
        card = self.virtual_card = PathCard("가상 마이크", self.virtual_code, self.virtual,
                                             "가상 마이크 레벨", verb="보내기")
        self.listeners = Elided(size=13)
        card.row.addWidget(self.listeners, 1)
        self.listeners_button = link("듣는 앱", self.show_receivers, "CABLE Output 입력을 연 앱")
        card.row.addWidget(self.listeners_button)
        self.target_note = card.add_side(note(2))
        self.target_note.setMinimumWidth(96)
        self.cable_help = card.add_side(fix("VB-CABLE 설치 안내", self.cable_guide))
        board.put("virtual", card)

    def _devices(self):
        """Windows 장치: every Windows input and output, its level, volume and mute."""
        box = QVBoxLayout()
        box.setSpacing(0)
        heading = QHBoxLayout()
        heading.setSpacing(8)
        heading.addWidget(label("Windows 장치", kind="title"))
        heading.addStretch(1)
        self.refresh = pill("새로고침", self.rescan)
        self.refresh.setToolTip("장치 목록을 다시 읽습니다 (F5)")
        keep = self.refresh.sizePolicy()
        keep.setRetainSizeWhenHidden(True)  # while a card offers it, nothing moves
        self.refresh.setSizePolicy(keep)
        heading.addWidget(self.refresh)
        self.sound_settings = pill("Windows 소리 설정 열기", self.settings)
        heading.addWidget(self.sound_settings)
        box.addLayout(heading)
        box.addSpacing(10)
        # Shown only while Windows lists no device: one quiet line (the warning line over the
        # cards is the yellow instruction); why and the fallback are its tooltip.
        self.devices_note = label(NO_DEVICES, tone="quiet", kind="small")
        self.devices_note.setToolTip(NO_DEVICES_WHY)
        self.devices_note.setAccessibleDescription(NO_DEVICES_WHY)
        self.devices_note.setWordWrap(True)
        self.devices_note.hide()
        box.addWidget(self.devices_note)
        self.stations = Stations(self.device_dialog)
        self.stations.setAccessibleName("Windows 장치 목록")
        box.addWidget(self.stations)
        box.addSpacing(8)
        # Said only while there are devices to press.
        self.device_hint = label("장치를 누르면 Windows 음량과 음소거를 바꿉니다.", tone="quiet", kind="small")
        box.addWidget(self.device_hint)
        return box

    def _tab_order(self):
        """Tab reads the cards as the eye does: each column top to bottom, left to right,
        each card's controls in order; then the connectors (arrow keys walk them), then the
        Windows device list."""
        order = [self.voice, self.mic, self.mic_gain, self.share, self.booster, self.chrome_gain,
                 self.tune, self.preset, self.default_output, self.virtual,
                 self.listeners_button, self.cable_help.findChild(QWidget), self.local,
                 self.output_volume, self.output_fix.findChild(QWidget),
                 self.branch, self.second_volume, self.output, self.diagram, self.refresh,
                 self.sound_settings, self.stations]
        for first, second in zip(order, order[1:], strict=False):
            QWidget.setTabOrder(first, second)

    def device_name(self, name):
        """An output as the popups and rows name it: the device first (device_label)."""
        titles = getattr(self, "output_titles", {})
        return device_label(name, titles.get(bare_name(name), ""))

    def lane_key(self, index):
        """The connector from the tuner to an output card: what its switch switches."""
        lane = f"lane{index}"
        seg = next((s for s in self.diagram.segments if s.src == "tune" and s.dst == lane), None)
        return seg.key if seg else ("local" if index == 0 else "voice_target")

    def _place(self, width, height):
        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen else None
        if area is not None:
            width, height = min(width, area.width() - 16), min(height, area.height() - 16)
        self.root.resize(width, height)
        self.root.setMinimumSize(min(width, 1280), min(height, 760))
        if area is not None:
            self.root.move(area.x() + (area.width() - width) // 2,
                           area.y() + (area.height() - height) // 2)

    # --- pages ---------------------------------------------------------------------------
    def _fold(self, compact):
        """A narrow window folds the sidebar to its glyphs; the status joins the toolbar."""
        self.sidebar.set_compact(compact)
        if self.toolbar.status.isHidden() == compact:
            self.toolbar.status.setVisible(compact)

    def _tab(self, key):
        for name, item in self.tabs.items():
            item.set_on(name == key)
        self.toolbar.set_title(next(text for name, text, _ in VIEWS if name == key))

    def on_page(self, widget):
        return widget is not None and self.stack.currentWidget() is widget

    def show_video(self):
        self.hide_mixer()
        if not self.video:
            from .gamebar import GameBar
            self.video = GameBar(self)
            self.stack.addWidget(self.video.frame)
        # Before the page shows: its first layout then measures the real reading.
        self.capture = tuple(self.services.saved_settings())
        self.video.show_saved(*self.capture)
        self.stack.setCurrentWidget(self.video.frame)
        self._tab("video")
        self.video.update()
        self.refresh_at = 0

    def show_mixer(self):
        if not self.host:
            self.app.show_warning("앱별 믹서", MIXER_OFF, ENGINE_DETAIL)
            return
        if not self.app_mixer:
            from .app_mixer import AppMixer
            self.app_mixer = AppMixer(self.root, self.host)
            self.stack.addWidget(self.app_mixer.frame)
        self.host.mixer = True
        self.host.controls.configure(self.host.controls.sink)
        self.stack.setCurrentWidget(self.app_mixer.frame)
        self.app_mixer.update()
        self._tab("mixer")

    def hide_mixer(self):
        if self.host:
            self.host.mixer = False

    def show_map(self):
        self.hide_mixer()
        if self.host:
            # The 다른 앱 card lists the apps the volume engine reports: it lists every app's
            # session only on request (as for 앱별 믹서), at its idle pace while silent.
            self.host.mixer = True
        self.stack.setCurrentWidget(self.home)
        self._tab("map")
        self.render()

    def show_studio(self):
        self.stop_preview()
        self.hide_mixer()
        self.stack.setCurrentWidget(self.view.body)
        self._tab("studio")

    @staticmethod
    def select(src, target):
        if src.current() >= 0 and str(target["state"]) == "readonly":
            target.current(src.current())
            target.event_generate("<<ComboboxSelected>>")

    def rescan(self):
        self.refresh_at = 0
        self.app.refresh_devices()

    # --- the cards' own actions ----------------------------------------------------------------
    def show_receivers(self):
        """The apps that opened CABLE Output, the virtual mic's recording side."""
        names = self.paths.receivers
        text = "조회할 수 없습니다." if names is None else (
            "\n".join(names) or "감지된 앱이 없습니다.")
        messagebox.showinfo("CABLE Output 입력을 연 앱",
                            text + "\n\n입력을 열어 둔 상태입니다. 실제 녹화나 상대방 수신 여부는 해당 앱에서 확인하세요.",
                            parent=self.root)

    def lane_dialog(self, index):
        """The volume and mute of the device an output card stands for."""
        lanes = self.diagram.lanes
        name = lanes[index] if index < len(lanes) else ""
        rows = self.endpoints.items.values() if self.endpoints else ()
        device = next((d for d in rows if not d.capture and d.name == name), None)
        if device is None:
            self.app.show_warning("장치 확인", "연결된 장치를 찾을 수 없습니다.")
            return None
        return self.device_dialog(device)

    def choose_preset(self):
        """The tuner's popup: with the mic on, my voice goes through the chosen preset (the
        tuner turns on with it); with the mic off, the next 마이크 켜기 starts with it."""
        app = self.app
        index = self.preset.current()
        versions = list(PRESETS)
        if not 0 <= index < len(versions) or app.state != "idle":
            return
        version = versions[index]
        if app.monitor_on:
            if not (app.autotune_on and app.autotune_version == version):
                app.toggle_listen(version)
        else:
            app.autotune_version = version
            app.update_buttons()
        self.render()

    def toggle_edge(self, key):
        """A click on a connector (or Space on it, or its card's switch) switches that path:
        an off path turns on, a running one turns off."""
        app = self.app
        if key == "apps":
            # The other apps' line cannot be switched from here: each app's own sound is in
            # 앱별 믹서, which the click opens.
            self.show_mixer()
            return
        if key.startswith("win"):
            self.route_windows(int(key[3:]))
        elif key == "mic":
            self.toggle_voice()
        elif key == "tune":
            if app.monitor_on:  # the mic stays on either way
                app.toggle_listen(app.autotune_version)
        elif key == "voice_target":
            self.toggle_default_monitor()
        elif key == "voice_home":
            self.return_home()
        elif key in ("local", "virtual"):
            cable = key == "virtual"
            index = self.view.cable_index if cable else self.view.local_index
            if not cable and app.monitor_on and app.mirror_output:
                # Stop only the first line and keep the second one playing.
                target = default_monitor_target(app.mirror_output, app.outputs)
                if target:
                    app.choose_local(target)
            elif app.monitor_on:
                app.toggle_destination(cable)
            elif app.state == "idle" and index is not None:
                # Mic off: start it towards this side only.
                self.view.monitor_output.current(index)
                app.dual = False
                self.toggle_voice()
        elif key == "share":
            self.toggle_share()
        elif key == "preview":
            self.toggle_preview()
        self.render()

    def toggle_default_monitor(self):
        app = self.app
        if app.state != "idle":
            return
        if self.diagram.voice_home:  # the lit line of a switch: undo it
            self.return_home()
            return
        name = self.diagram.voice_target
        if name and name == app.mirror_output:
            app.restart_monitor()
            return
        rows = self.endpoints.items.values() if self.endpoints else ()
        target = default_monitor_target(name, app.outputs)
        if not target or not any(not row.capture and row.default and row.name == name for row in rows):
            return
        if self.preview.active:
            self.stop_preview(restore=False)
        # A switch moves my voice off lane 0's device: remember it so the map keeps it in
        # place and draws the way back.
        home = self.diagram.lanes[0] if self.diagram.lanes else ""
        if not app.monitor_on:
            self.voice_home, self.voice_home_undo = home, "start"
            app.choose_local(target)
            self.view.monitor_output.current(self.view.local_index)
            app.dual = False
            self.toggle_voice()
        elif app.is_cable(self.view.monitor_output.get()):
            self.voice_home, self.voice_home_undo = home, "cable"
            app.choose_local(target)
            app.toggle_destination(False)
        elif app.dual or self.stereo.active or app.monitor.native is None:
            # The second native output is reserved for the virtual microphone.
            self.voice_home, self.voice_home_undo = home, ""
            app.choose_local(target)
        else:
            index = next(i for i, label in app.outputs if label == target)
            app.restart_monitor(mirror=index)

    def return_home(self):
        """Undo 튠 → 기본 출력's switch: my voice goes back to the device it left."""
        app, home, undo = self.app, self.voice_home, self.voice_home_undo
        self.voice_home, self.voice_home_undo = "", ""
        if app.state != "idle" or not home:
            return
        label = next((label for _, label in app.outputs
                      if label.removesuffix(" (마이크와 같은 장치)").removesuffix(" (기본)") == home), None)
        if undo == "start" and app.monitor_on:
            self.toggle_voice()
        if label:
            app.choose_local(label)
        if undo == "cable" and app.monitor_on and app.dual:
            app.toggle_destination(False)  # both outputs -> the virtual mic alone, as before

    def route_windows(self, index):
        """Windows -> a device: other apps' sound goes there by making it the Windows default.
        Windows always sends to one default device, so the lit segment cannot be switched off."""
        lanes = self.diagram.lanes
        name = lanes[index] if index < len(lanes) else ""
        rows = self.endpoints.items.values() if self.endpoints else ()
        row = next((d for d in rows if not d.capture and d.name == name), None)
        if row is None:
            self.app.show_warning("장치 확인", "연결된 장치를 찾을 수 없습니다.")
        elif row.muted:
            self.set_mute(row, False)
        elif not row.default:
            try:
                self.services.set_default(row.key)
            except OSError as exc:
                text, detail = explain(exc, "장치 연결을 확인하고 다시 시도하세요.")
                messagebox.showerror("기본 출력 변경 실패", text, parent=self.root, detail=detail)
            self.refresh_at = 0  # re-read the roles now
        else:
            self.app.show_warning(
                "Windows 출력은 끌 수 없습니다",
                "아무 장치에도 소리를 보내지 않는 설정은 Windows에서 지원하지 않습니다.\n"
                f"{device_title(row)}을(를) 기본 출력으로 유지합니다. 다른 장치의 선을 누르면 그쪽으로 옮깁니다.")

    def set_mute(self, row, muted):
        try:
            row.apply(row.percent if row.percent is not None else 100, muted)
        except OSError as exc:
            self.app.show_warning("음소거를 바꿀 수 없습니다", *explain(exc, "장치 연결을 확인하고 다시 시도하세요."))

    def default_choices(self, rows):
        # CABLE Input would send every app into the virtual mic: never offered.
        return [d for d in rows if not d.capture and not is_cable(d.name)]

    def update_default(self, rows):
        choices = self.default_choices(rows)
        self.output_titles.update({d.name: device_title(d) for d in choices})
        names = [d.name for d in choices]
        if list(self.default_output["values"]) != names:
            self.default_output.configure(values=names)
        current = next((d.name for d in choices if d.default), "")
        if self.default_output.get() != current:
            self.default_output.set(current)
        self.default_output.configure(state="readonly" if names else "disabled")
        # No list at all is not "no device": the note under Windows 장치 says the list could
        # not be read; the popup has nothing to pick from.
        self.default_output.set_empty("출력 장치 없음" if rows else "목록을 읽지 못함")

    def make_default(self):
        rows = list(self.endpoints.items.values()) if self.endpoints else []
        row = next((d for d in self.default_choices(rows) if d.name == self.default_output.get()), None)
        if row is None or row.default:
            return
        try:
            self.services.set_default(row.key)
        except OSError as exc:
            text, detail = explain(exc, "장치 연결을 확인하고 다시 시도하세요.")
            messagebox.showerror("기본 출력 변경 실패", text, parent=self.root, detail=detail)
        self.refresh_at = 0  # re-read the roles now; the mic and its engine stay as they are

    # --- dialogs ---------------------------------------------------------------------------
    def device_dialog(self, row):
        if self.host:
            state = self.host.state
            if (state.get("Sink") or {}).get("Name") == row.name and any(
                    a["IsBoosting"] for a in state.get("Apps") or []):
                self.app.show_warning("증폭에 사용 중", "앱별 믹서에서 증폭을 끈 뒤 변경하세요.")
                return
        if row.percent is None:
            self.app.show_warning("장치 음량", "이 장치는 Windows 소리 설정에서 확인하세요.")
            return
        sheet = Sheet(self.root, "Windows 장치 음량", row.name,
                      "바로 적용되며 이 장치를 쓰는 다른 앱에도 적용됩니다.", AMBER)
        original = row.percent, row.muted
        state = {"volume": row.percent, "muted": row.muted, "closed": False}

        def apply(*_):
            # Live while dragging or ticking; a failure (device gone) closes the dialog.
            if state["closed"]:
                return
            try:
                row.apply(state["volume"], state["muted"])
            except OSError as exc:
                state["closed"] = True
                text, detail = explain(exc, "장치 연결을 확인하고 다시 시도하세요.")
                messagebox.showerror("장치 변경 실패", text, parent=sheet, detail=detail)
                sheet.reject()

        def volume(v):
            state["volume"] = v
            apply()

        def mute(on):
            state["muted"] = bool(on)
            apply()

        def cancel():
            state["closed"] = True
            try:
                row.apply(*original)
            except OSError:
                pass
            sheet.reject()

        sheet.volume = sheet.slider(row.percent, "paper", volume)
        sheet.box.addSpacing(12)
        sheet.mute = QCheckBox("음소거")
        sheet.mute.setChecked(row.muted)
        sheet.mute.toggled.connect(mute)
        sheet.box.addWidget(sheet.mute)
        sheet.cancel = cancel
        sheet.buttons(("취소", cancel, False), ("닫기", sheet.accept, True))
        sheet.rejected.connect(lambda: None if state["closed"] else cancel())
        sheet.open() if os.environ.get("QT_QPA_PLATFORM") == "offscreen" else sheet.exec()
        return sheet

    def cable_guide(self):
        """Where a missing virtual mic comes from: VB-CABLE, installed outside the app."""
        sheet = Sheet(self.root, "VB-CABLE 설치 안내", "가상 마이크에는 VB-CABLE이 필요합니다",
                      "VB-Audio 사이트에서 설치한 뒤 Windows를 다시 시작하고 앱을 다시 여세요.\n"
                      "이미 설치했다면 Windows 소리 설정에서 CABLE Input과 CABLE Output이 켜져 있는지 "
                      "확인하세요.", VIRTUAL)

        def site():
            sheet.accept()
            QDesktopServices.openUrl(QUrl(CABLE_SITE))

        def sound():
            sheet.accept()
            self.settings()

        sheet.buttons(("닫기", sheet.reject, False), ("Windows 소리 설정", sound, False),
                      ("VB-CABLE 사이트 열기", site, True))
        sheet.open() if os.environ.get("QT_QPA_PLATFORM") == "offscreen" else sheet.exec()
        return sheet

    def settings(self):
        try:
            self.services.open_settings("sound")
        except OSError as exc:
            self.app.show_warning("Windows 소리 설정", *explain(exc, "Windows 설정 → 시스템 → 소리를 직접 여세요."))

    # --- services ----------------------------------------------------------------------------
    def voice_gain(self, value):
        self.view.monitor_volume.set(value)
        self.app.set_monitor_volume(value)

    def share_gain(self, value):
        self.stereo.gain = value / 100

    def toggle_preview(self):
        if self.preview.active:
            self.stop_preview()
            return
        if self.app.state != "idle" or "local" not in self.node_devices:
            return
        target = self.node_devices["local"].name
        self.restore_dual = self.app.monitor_on and self.app.dual
        try:
            if self.restore_dual:
                self.app.toggle_destination(False)
                if self.app.dual or not self.app.monitor_on:
                    self.restore_dual = False
                    return
            self.preview.start(target)
        except Exception as exc:
            self.stop_preview()
            self.app.show_warning("최종 입력을 들을 수 없습니다",
                                  *explain(exc, "가상 마이크와 출력 장치 연결을 확인하세요."))

    def stop_preview(self, restore=True):
        self.preview.stop()
        previous, self.restore_dual = self.restore_dual, False
        if (restore and previous and self.app.monitor_on and self.app.state == "idle"
                and self.app.is_cable(self.view.monitor_output.get())):
            self.app.both_outputs()

    def stop_voice(self):
        if self.app.monitor_on:
            self.app.toggle_monitor()
            self.app.reset_tune()
            self.app.update_buttons()

    def toggle_voice(self):
        if self.app.monitor_on:
            self.stop_voice()
        else:
            self.app.toggle_listen(self.app.autotune_version)

    def stop_or_undo(self):
        if self.undo:
            self.restart_all()
        else:
            self.stop_all()

    def stop_all(self):
        app = self.app
        voice = bool(app.monitor_on)
        names = [name for _, name in app.outputs] if voice else []
        mirror = default_monitor_target(app.mirror_output, app.outputs) if voice and app.mirror_output else ""
        was = {"voice": voice, "dual": bool(app.dual), "output": self.view.monitor_output.get(),
               "tuned": bool(app.autotune_on), "version": app.autotune_version,
               "mirror": mirror if mirror in names else "", "share": bool(self.stereo.active),
               "preview": bool(self.preview.active), "restore_dual": bool(self.restore_dual)}
        self.stop_preview(restore=False)
        self.stereo.stop()
        self.stop_voice()
        app.update_buttons()
        app.stop_playback()
        if was["voice"] or was["share"] or was["preview"]:
            self.offer_undo(was)

    def offer_undo(self, was):
        """For a while after 모두 중지, the same button turns back on what it stopped."""
        self.undo = was
        if self.undo_id is not None:
            self.root.after_cancel(self.undo_id)
        self.undo_id = self.root.after(UNDO_MS, self.clear_undo)
        self.stop_button.setText("다시 켜기")
        self.stop_button.setToolTip("방금 끈 송출과 듣기를 다시 켭니다")
        stop_look(self.stop_button, busy=False, undo=True)

    def clear_undo(self):
        if self.undo_id is not None:
            self.root.after_cancel(self.undo_id)
        self.undo, self.undo_id = None, None
        self.stop_button.setText(STOP_TEXT)
        self.stop_button.setToolTip(STOP_TIP)
        stop_look(self.stop_button, busy=False, undo=False)

    def restart_all(self):
        """다시 켜기: the mic to the same places with the same tune, then the share and final
        listen, each only if it can start now."""
        was, app, v = self.undo, self.app, self.view
        self.clear_undo()
        if not was or app.state != "idle":
            return
        if was["voice"] and not app.monitor_on:
            names = [name for _, name in app.outputs]
            if was["output"] in names:
                v.monitor_output.current(names.index(was["output"]))
            app.dual = was["dual"] and v.local_index is not None and v.cable_index is not None
            if was["tuned"]:
                app.toggle_listen(was["version"])
            else:
                app.toggle_monitor()
            if was["mirror"] and app.monitor_on:
                index = next((i for i, name in app.outputs if name == was["mirror"]), None)
                if index is not None:
                    app.restart_monitor(mirror=index)
            app.update_buttons()
        if was["share"] and not self.stereo.active:
            self.toggle_share()
        if was["preview"] and not self.preview.active:
            self.render()  # the map finds my device again before final listen starts
            self.toggle_preview()
            if self.preview.active:
                self.restore_dual = was["restore_dual"]
        self.render()

    def toggle_share(self):
        if self.stereo.active:
            self.stereo.stop()
        elif self.app.state == "idle" and self.cable is not None and self.app.native_audio:
            try:
                self.stereo.start(self.cable)
                if self.app.mirror_output:
                    self.app.restart_monitor()
            except Exception as exc:
                text, detail = explain(exc, "Chrome 창과 가상 마이크 연결을 확인하고 다시 켜세요.")
                messagebox.showerror("Chrome 공유를 시작하지 못했습니다", text, parent=self.root, detail=detail)
        self.app.update_buttons()

    def scan(self):
        if not self.app.native_audio:
            return
        try:
            self.cable = self.services.cable_output(self.app.audio)
        except (KeyError, IndexError, self.app.audio.PortAudioError):
            self.cable = None
        if self.endpoints is None:
            self.endpoints = self.services.endpoints()
        self.endpoints.refresh()

    def tick(self):
        if self.closed:
            return
        try:
            if time.monotonic() >= self.refresh_at:
                self.refresh_at = time.monotonic() + 3
                self.capture = tuple(self.services.saved_settings())
                if self.video and self.on_page(self.video.frame):
                    self.video.show_saved(*self.capture)
                self.scan()
            if self.endpoints:
                self.endpoints.sample()
            devices = self.endpoints.items.values() if self.endpoints else ()
            if self.app.state == "idle" and self.app.mirror_output:
                connected = {d.name for d in devices if not d.capture}
                if not connected.issuperset(self.app.monitor.open_outputs):
                    self.stop_voice()
                    self.app.show_warning("동시 듣기 중지", "출력 장치 연결을 확인하세요.")
            source, sink = cable_pair(devices)
            disconnected = self.cable is None or source is None or sink is None
            if self.preview.active:
                if (disconnected or not self.preview.stream.active
                        or not any(not d.capture and d.name == self.preview.target for d in devices)):
                    self.stop_preview(restore=False)
                    self.app.show_warning("최종 입력 듣기 중지", "가상 마이크와 출력 장치 연결을 확인하세요.")
                elif self.app.monitor_on and any(
                        not is_cable(n) and n != self.preview.target
                        for n in self.app.monitor.open_outputs):
                    self.stop_preview(restore=False)
                elif self.app.dual and self.app.monitor_on:
                    self.stop_preview(restore=False)
            if self.stereo.active and (disconnected or not self.stereo.healthy()):
                self.stereo.stop()
                self.app.update_buttons()
                self.app.show_warning("공유 중단", "Chrome 창과 가상 마이크 연결을 확인하세요.")
            self.render()
        except OSError as exc:
            self.stop_preview(restore=False)
            self.stereo.stop()
            self.cable = None
            if self.endpoints:
                self.endpoints.close()
                self.endpoints = None
            self.app.update_buttons()
            self.render()
            # The raw reason goes to the log once per new reason, not into the top bar.
            if str(exc) != self.fault:
                self.fault = str(exc)
                explain(exc, "")
            self._status("Windows 장치를 읽지 못했습니다. 연결을 확인하세요", "red")
        finally:
            if not self.closed:
                self.tick_id = self.root.after(120, self.tick)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.root.after_cancel(self.tick_id)
        self.stop_preview(restore=False)
        self.stereo.stop()
        if self.host:
            self.host.close()
        if self.endpoints:
            self.endpoints.close()

    # --- every tick ----------------------------------------------------------------------------
    def render(self):
        app, v = self.app, self.view
        snapshot = routing(self)
        opened = snapshot.live
        live, sharing = bool(opened.local or opened.voice), opened.chrome
        enabled = app.state == "idle"
        music = snapshot.music
        sent = []
        if snapshot.voice:
            sent.append("목소리")
        if music:
            sent.append("Chrome")
        # The status: one whole sentence (what is heard and sent), then a quieter second line
        # with what runs beside it (recording, final listen, a muted cable, a boost).
        status = status_sentence(sent, snapshot.local, live or sharing)
        if not sent and (live or sharing):
            if not snapshot.local:
                status = "음소거 또는 음량 0%라 들리지 않음"
            elif opened.mirror and snapshot.audible and not any(
                    snapshot.devices[n].muted for n in (opened.local, opened.mirror)):
                status = "두 장치에서 동시에 듣는 중"
        elif not sent and (app.monitor_on or self.stereo.active):
            status = "출력 경로 확인 필요"
        more = []
        if app.state == "recording":
            more.append("녹음 중 " + v.timer.get())
        if sent and snapshot.cable_muted:
            more.append("가상 마이크 음소거")
        if opened.preview:
            muted = snapshot.cable_muted or snapshot.devices[opened.preview].muted
            more.append("최종 듣기 음소거" if muted else "최종 입력 듣는 중")
        if app.state != "recording" and sharing and self.on_page(v.body):
            more.append("녹음하려면 공유 끄기")
        if self.host and any(a["IsBoosting"] for a in self.host.state.get("Apps") or []):
            more.append("앱 증폭 중")
        status = "\n".join([status, ", ".join(more)] if more else [status])
        tone = "virtual" if sent else "quiet"
        peak = (v.level if live else 0) or (self.stereo.peak if sharing else 0)
        self._status(status, tone, *status_ring(app.state == "recording", bool(sent), live,
                                                bool(opened.preview), peak),
                     more_tone="red" if app.state == "recording" else "")
        busy = app.monitor_on or self.stereo.active or self.preview.active
        if busy and self.undo:
            self.clear_undo()  # something is on again: 다시 켜기 would no longer mean "as before"
        stop_look(self.stop_button, busy=busy, undo=bool(self.undo))
        if self.video and self.on_page(self.video.frame):
            self.video.update(snapshot)
        if self.host:
            audible = any(d.sounding for d in snapshot.devices.values())
            cable_audio = snapshot.sink is not None and snapshot.sink.level > AUDIBLE_PEAK
            mixing = bool(self.app_mixer) and self.on_page(self.app_mixer.frame)
            self.host.set_active(busy or mixing or audible or cable_audio
                                 or bool(self.host.controls.apps))
        if self.host and self.app_mixer and self.on_page(self.app_mixer.frame):
            self.app_mixer.update()
        if not self.on_page(self.home):
            return
        causes = map_causes(self, snapshot, sent)
        self._render_controls(snapshot, enabled, causes, lead_cause(app, causes))
        self._render_map(snapshot, sent, causes)

    def _status(self, text, tone, role=None, fraction=0.0, more_tone=""):
        """The sidebar's 상태: the sentence, its second line after a line break, and the ring
        before it (shell.status_ring)."""
        if tone == "red" and role is None:
            role = "record"  # a fault: the ring turns red with nothing measured
        self.sidebar.show_status(text, tone, role, fraction, more_tone)
        self.toolbar.show_status(text, tone, role, fraction)

    def _render_controls(self, snapshot, enabled, causes=(), lead=None):
        """The cards' controls: the popups mirror the controller's pickers; a switch shows
        what really runs and, while it cannot be pressed, what keeps it off (its tooltip and
        description; the warning line says the lead cause once, in words)."""
        app, v = self.app, self.view
        opened = snapshot.live
        live, sharing = bool(opened.local or opened.voice), opened.chrome
        virtual = app.dual or app.is_cable(v.monitor_output.get())
        dest, source = self.mic, v.mic
        if tuple(dest["values"]) != tuple(source["values"]):
            dest.configure(values=source["values"])
        if dest.get() != source.get():
            dest.set(source.get())
        dest.configure(state=source["state"])
        # 장치 추가…: every other device my voice could be heard on (the one it is on now is
        # the first row already); the values stay Windows' raw names.
        earphones = [name for _, name in app.outputs if not app.is_cable(name)]
        others = [name for name in earphones if name != app.local_output]
        if list(self.output["values"]) != others:
            self.output.configure(values=others)
        self.output.configure(state=v.monitor_output["state"] if others else "disabled")
        set_why(self.output, "" if others else "고를 수 있는 다른 출력 장치가 없습니다.")
        if self.mic_gain.get() != v.monitor_volume.get():
            self.mic_gain.blockSignals(True)
            self.mic_gain.set(v.monitor_volume.get())
            self.mic_gain.blockSignals(False)
        rows = list(self.endpoints.items.values()) if self.endpoints else []
        self.update_default(rows)
        available = snapshot.available
        why = blockers(self, snapshot)
        own_tip(self.voice, "마이크를 끕니다" if app.monitor_on else
                "마이크를 켜고 " + ("듣는 장치와 가상 마이크" if app.dual else
                                  "가상 마이크" if virtual else "듣는 장치") + "로 보냅니다")
        self.voice.show_state(live, app.monitor_on or (enabled and bool(app.outputs)), why=why["voice"])
        self.share.show_state(sharing, self.stereo.active or (enabled and available), why=why["share"])
        self.virtual.show_state(opened.voice, enabled and available and v.cable_index is not None,
                                why=why["virtual"])
        ready = bool(app.autotune_ready)
        tune_why = (NO_ENGINE if not ready else BUSY.get(app.state, "")
                    or ("" if app.monitor_on else TUNE_OFF))
        self.tune.show_state(bool(app.autotune_on and app.monitor_on),
                             enabled and bool(app.monitor_on) and ready, why=tune_why)
        versions = list(PRESETS)
        if app.autotune_version in versions and self.preset.current() != versions.index(app.autotune_version):
            self.preset.current(versions.index(app.autotune_version))
        self.preset.configure(state="readonly" if enabled and ready else "disabled")
        set_why(self.preset, NO_ENGINE if not ready else BUSY.get(app.state, ""))
        self.refresh.setEnabled(enabled)

    def _render_map(self, snapshot, sent, causes=None):
        app, v = self.app, self.view
        opened = snapshot.live
        live = bool(opened.local or opened.voice)
        cable, available = snapshot.cable, snapshot.available
        rows = list(self.endpoints.items.values()) if self.endpoints else []
        if causes is None:
            causes = map_causes(self, snapshot, sent)
        hint_tone = "quiet"
        if app.clip_until > time.monotonic():
            hint = "마이크 입력이 너무 큽니다. 마이크 또는 오디오 인터페이스의 음량을 낮추세요."
        elif app.state == "recording":
            hint = "녹음 중입니다. 녹음실에서 저장하거나 Ctrl+S를 누르세요."
        elif causes:
            _cause, hint, hint_tone = causes[0]
        elif sent or app.dual or app.is_cable(v.monitor_output.get()):
            hint = "받는 앱의 입력을 CABLE Output으로 고르세요." + (
                " 지금 기본 통신 마이크입니다." if cable and cable.comms else "")
        else:
            hint = GUIDE
        explain = hint
        effect = version_label(app.autotune_version) if app.autotune_on else ""
        local = (app.outputs[v.local_index][1] if v.local_index is not None else "")
        selected = local.split(" (마이크와 같은 장치)")[0].removesuffix(" (기본)")
        mic = v.mic.get().removesuffix(" (기본)")
        items = self.endpoints.items if self.endpoints else {}
        devices = snapshot.devices
        default = next((d.name for d in devices.values() if d.default), "")
        state = self.host.state if self.host else {}
        # 듣는 장치's first row is the device my voice is heard on (장치 추가 picks it); only when
        # that one is not connected does the card fall back to where Chrome plays, then the
        # Windows default.
        local_name = opened.preview or map_output(
            state, opened.local or selected, devices, default, True)
        missing_output = bool(self.endpoints and selected and selected not in devices)
        if local_name != default or not opened.local:
            # My voice left the default output (or stopped) another way: nothing to undo.
            self.voice_home, self.voice_home_undo = "", ""
        self.node_devices.clear()
        cable_target = snapshot.sink.key if snapshot.sink else None
        for d in items.values():
            if d.capture:
                if mic and d.name.startswith(mic):
                    self.node_devices["mic"] = d
                if d is cable:
                    self.node_devices["virtual"] = d
            elif d.name == local_name:
                self.node_devices["local"] = d
        levels = {}
        if self.host:
            local_row = self.node_devices.get("local")
            self.host.targets = local_row.key if local_row else None, cable_target
            if state.get("targets") == self.host.targets:
                levels = state
        # Off, the switch says why (its tooltip and accessible description); the warning line
        # says the same cause on this page, so the toolbar adds no line of its own.
        listen_why = ("" if self.preview.active else
                      NO_CABLE if self.endpoints is not None and not available else
                      BUSY["loading"] if self.endpoints is None else
                      NO_EARPHONES if "local" not in self.node_devices else
                      BUSY.get(app.state, ""))
        self.preview_button.show_state(
            bool(opened.preview),
            self.preview.active or (app.state == "idle" and available and "local" in self.node_devices),
            why=listen_why)
        destinations = set(devices)
        if available:
            destinations.add(snapshot.sink.name)
        self.paths = routes(state, local_name, available=destinations)
        if missing_output:
            explain = DETACHED
        if self.paths.direct:
            explain = "Chrome이 가상 마이크로 직접 재생 중입니다. 공유를 꺼도 소리가 들어갈 수 있습니다."
        elif self.paths.other and not self.paths.local and explain in (GUIDE, hint) and not causes:
            explain = "Chrome 재생 장치: " + ", ".join(self.paths.other)
        if opened.preview:
            explain = "CABLE Output을 그대로 듣는 중입니다. Chrome 원래 소리도 함께 들릴 수 있습니다."
        self.explain.configure(text=explain, tip=ENGINE_DETAIL if explain == ENGINE_HINT else "")
        # The page's one warning line, the only warning-coloured words on it: yellow for
        # clipping, an error or a device to check or connect; secondary for guidance. The
        # cards say only their short state.
        warning = (app.clip_until > time.monotonic() or missing_output
                   or (explain == hint and hint_tone in ("red", "amber")))
        polish_tone(self.explain, "amber" if warning else "quiet")
        # The app's mic labels are shortened ("USB 마이크"), so a mic that never matched an
        # endpoint proves nothing: only one seen in Windows and then gone counts as unplugged.
        if "mic" in self.node_devices:
            self.mic_seen = mic
        missing_mic = bool(self.endpoints and mic and mic == getattr(self, "mic_seen", None)
                           and "mic" not in self.node_devices)
        mic_row = self.node_devices.get("mic")
        local_device = devices.get(local_name)
        self.partner = companion(mic_row, devices)
        self.output_titles.update({name: out.title for name, out in devices.items()})
        others = self._other_apps(state)
        self.diagram.draw(
            mic=device_title(mic_row) if mic_row else mic, local=local_name,
            voice_on=snapshot.audible, virtual=opened.voice, stereo_on=snapshot.music,
            voice_peak=v.level if live else 0, chrome_peak=self.stereo.peak,
            cable_peak=cable.level if cable else 0, cable_available=available, effect=effect,
            input_db=app.monitor.input_db() if live else None, virtual_db=levels.get("Cable"),
            local_peak=local_device.level if local_device else 0, paths=self.paths, local_db=levels.get("Local"),
            dual=bool(opened.local and opened.voice),
            local_muted=bool(local_device and local_device.muted), cable_muted=snapshot.cable_muted,
            peak_db=app.monitor.peak_db() if live else None, mic_open=live,
            missing_mic=missing_mic, missing_output=missing_output and not local_name,
            preview=bool(opened.preview), tuned=bool(app.autotune_on and PRESETS[app.autotune_version].strength), default_output=default,
            devices=devices, partner=self.partner, apps=others,
            mirror=opened.mirror, switch_only=bool(opened.voice or opened.chrome or app.monitor.native is None),
            voice_target=default if default_monitor_target(default, app.outputs) else "",
            local_switch=local_name == (opened.local or selected), home=self.voice_home)
        apps = self._apps(state)
        self._render_cards(snapshot, apps, missing_output, live)
        self._render_apps(others)
        self._render_summary(snapshot, apps)
        self.stations.set_rows(rows)
        if self.device_hint.isHidden() == bool(rows):
            self.device_hint.setVisible(bool(rows))
        if self.devices_note.isHidden() == (not rows):
            self.devices_note.setVisible(not rows)

    def _apps(self, state):
        """The apps playing through Windows now: (code, name, where it plays, Chrome?), Chrome
        first. Chrome comes from its own sessions; the others from the volume engine's session
        list, while it reports one."""
        playing = {}
        where = ([self.diagram.lanes[0]] if self.paths.local and self.diagram.lanes else []) + list(self.paths.other)
        if where:
            playing["chrome"] = ("C", "Chrome", where, True)
        for session in state.get("Sessions") or []:
            output = session.get("Output") or ""
            key = session.get("Key") or session.get("Name")
            if (not session.get("Playing") or session.get("Muted") or is_cable(output)
                    or key == "chrome" or not session.get("Name")):
                continue
            names = getattr(self, "app_names", None)
            name = names.name(key, session["Name"]) if names else session["Name"]
            playing[key] = (initial(name), name, [output], False)
        return list(playing.values())

    def _other_apps(self, state):
        """Every app the volume engine reports besides Chrome (its own card) and Audio Tower,
        and not playing into CABLE Input (a direct send, drawn as its own line): the program's
        own name once it is known, playing ones first."""
        found = {}
        for session in state.get("Sessions") or []:
            output = session.get("Output") or ""
            key = session.get("Key") or session.get("Name")
            name = session.get("Name") or ""
            if (not key or not name or is_cable(output)
                    or key.casefold() in ("chrome", "audiotower", "audio_tower")):
                continue
            found[key] = (key, name, bool(session.get("Playing")), output,
                          bool(session.get("Muted")))
        names = getattr(self, "app_names", None)
        if names is not None:
            names.want(found)
        apps = [AppSound(key, names.name(key, name) if names else name, playing, output, muted, name)
                for key, name, playing, output, muted in found.values()]
        return tuple(sorted(apps, key=lambda a: (not (a.playing and not a.muted), a.name.casefold())))

    def _render_apps(self, apps):
        """The 다른 앱 card: one row per app, its own icon when the program is known."""
        names = self.app_names
        self.apps_card.set_apps(apps, {a.key: names.icon(a.key) for a in apps})

    def _render_cards(self, snapshot, apps, missing_output, live):
        """Each card from the scene the board just drew: its words, its ring, its switch."""
        app, board = self.app, self.diagram
        spots = board.spots
        enabled = app.state == "idle"

        spot = spots["voice"]
        self.voice_code.paint(spot.on)
        no_mic = not app.devices
        caption = ("마이크 없음" if no_mic else "분리됨" if spot.missing
                   else "입력 레벨" if spot.on else "마이크 꺼짐")
        self.voice_card.level.set_reading(spot.db, caption, VOICE, spot.on)
        self.voice_card.level.ring.setToolTip(spot.detail)
        self.voice_card.show_side(self.mic_fix if no_mic or spot.missing else self.voice_side)

        spot = spots["tune"]
        self.tune_card.level.set_reading(app.monitor.output_db() if live else None, spot.detail,
                                         VOICE, live)
        monitor = app.monitor
        if not app.autotune_ready:
            words = ENGINE_SHORT
        elif live and monitor is not None:
            path = "저지연 엔진" if monitor.using_native else f"{monitor.rate:,} Hz"
            delay = monitor.latency_ms
            words = path + (f"\n지연 {'최소' if monitor.latency_is_minimum else '약'} {delay} ms"
                            if delay else "")
        else:
            words = ""
        if self.engine_note.text() != words:
            self.engine_note.setText(words)

        spot = spots["chrome"]
        self.chrome_code.paint(spot.on)
        self.chrome_line.configure(text=spot.detail)
        polish_tone(self.chrome_line, "" if spot.on else "quiet")
        if self.booster.text() != spot.note:
            self.booster.setText(spot.note)
        if self.booster.isHidden() == bool(spot.note):
            self.booster.setVisible(bool(spot.note))
        sharing = snapshot.live.chrome
        playing = bool(self.paths.local or self.paths.other or self.paths.direct)
        db = self.stereo.level.db if sharing else peak_db(spot.peak) if playing else None
        self.chrome_card.level.set_reading(db, "공유 레벨" if sharing else "재생 레벨", CHROME, spot.on)

        self._render_outputs(snapshot, missing_output, enabled)

        spot = spots["virtual"]
        self.virtual_code.paint(spot.on)
        self.virtual_card.set_title(spot.title)
        self.listeners.configure(text=spot.note if not spot.missing else NO_CABLE.split(". ")[0] + ".")
        polish_tone(self.listeners, "" if spot.live else "quiet")
        known = self.paths.receivers is not None and not spot.missing
        if self.listeners_button.isHidden() == known:
            self.listeners_button.setVisible(known)
        self.virtual_card.level.set_reading(spot.db, spot.detail, spot.color or VIRTUAL, spot.on)
        target = spot.target.replace("최종 입력 ", "").replace(", ", "\n")
        if self.target_note.text() != target:
            self.target_note.setText(target)
        self.virtual_card.show_side(self.cable_help if spot.missing else self.target_note)

    def _render_outputs(self, snapshot, missing_output, enabled):
        """듣는 장치: each device row from its scene spot (its name device first, what is heard
        there, its ring), its 음량 button and its 목소리 switch; 외 N개 for more devices
        sounding than the rows show."""
        app, board = self.app, self.diagram
        lanes = board.lanes
        card = self.output_card
        partner = getattr(self, "partner", "")
        for index, row in enumerate(card.rows):
            spot = board.spots.get(f"lane{index}")
            name = lanes[index] if index < len(lanes) else ""
            if spot is None or not spot.title:
                row.show_device(spot.detail if spot else "", "", empty=True)
                continue
            label = self.device_name(name) if name else spot.title
            caption = spot.detail + (f", {SAME_AS_MIC}" if name and name == partner else "")
            db = spot.db if spot.db is not None else peak_db(spot.peak) if spot.on else None
            row.show_device(label, caption, spot.color, db, spot.on, tip=name)
            self._volume(row.volume, index)
        # One 새로고침 on the page: in the card whose device is missing (내 목소리's first),
        # else over Windows 장치. F5 does the same everywhere.
        mic_fix = self.voice_card.side.currentWidget() is self.mic_fix
        gone = board.spots["lane0"].missing and not lanes and not mic_fix
        card.rows[0].show_side(self.output_fix if gone else self.output_volume)
        if self.refresh.isHidden() != (mic_fix or gone):
            self.refresh.setVisible(not (mic_fix or gone))

        # The first row's switch: my voice on that device (the monitor, or the way back).
        first = card.rows[0].name.full()
        key = self.lane_key(0)
        seg = board.segment(key) if board.between("tune", "lane0") else None
        on = bool(snapshot.live.local) if key == "local" else bool(seg and seg.on)
        usable = (seg is not None and key not in board.model.blocked and enabled
                  and (key != "local" or self.view.local_index is not None))
        why = blockers(self, snapshot)["local"]
        if missing_output:
            why = DETACHED
        elif seg is None and not why:
            why = NO_EARPHONES
        self.local.show_state(on, usable, why=why)
        voice_name = f"{first}에서 내 목소리 듣기" if lanes else "내 목소리 듣기"
        if self.local.accessibleName() != voice_name:
            self.local.setAccessibleName(voice_name)

        # The second row's: my voice there too (기본 출력으로 듣기, 동시 듣기), where it can.
        seg = next(iter(board.between("tune", "lane1")), None)
        card.rows[1].show_switch(seg is not None)
        if seg is not None:
            own_tip(self.branch, seg.label or "기본 출력으로 듣기")
            self.branch.show_state(seg.on, enabled and seg.key not in board.model.blocked,
                                   why=BUSY.get(app.state, ""))
            voice_name = f"{card.rows[1].name.full()}에서 내 목소리 듣기"
            if self.branch.accessibleName() != voice_name:
                self.branch.setAccessibleName(voice_name)
        more = [self.device_name(n) for n, d in snapshot.devices.items()
                if d.sounding and n not in lanes and not is_cable(n)]
        card.show_more(more)

    def _volume(self, button, index):
        """An output's 음량 button says the device's Windows volume (or 음소거)."""
        lanes = self.diagram.lanes
        name = lanes[index] if index < len(lanes) else ""
        rows = self.endpoints.items.values() if self.endpoints else ()
        row = next((d for d in rows if not d.capture and d.name == name), None) if name else None
        text = volume_text(row)
        if button.text() != text:
            button.setText(text)

    def _render_summary(self, snapshot, apps):
        """The band under the cards: what the virtual mic's listeners, my output device and a
        Game Bar recording each get, from the readings the cards show."""
        app, board = self.app, self.diagram
        muted = snapshot.cable_muted
        preset = PRESETS.get(app.autotune_version)
        tune = (version_label(app.autotune_version)
                if app.autotune_on and preset and preset.strength and snapshot.voice else "")
        part = send_part(self.paths.receivers, snapshot.available, muted, snapshot.voice,
                         snapshot.music, self.paths.direct, tune)
        self.summary.show_part(0, part.title, part.main, part.detail, part.voice, part.chrome)

        spot = board.spots["lane0"]
        lane = board.lanes[0] if board.lanes else ""
        here = [name for _, name, where, _ in apps if lane and lane in where]
        windows = next((s for s in board.segments if s.key == "win0"), None)
        if windows is not None and windows.on and not here:
            here = ["다른 앱 소리"]
        voice = any(s.on and s.src == "tune" and s.dst == "lane0" for s in board.segments)
        listen = board.segment("preview")
        device = snapshot.devices.get(lane)
        part = listen_part(spot.title if lane else "", voice, here, bool(listen and listen.on),
                           bool(device and device.muted), self.paths.receivers)
        self.summary.show_part(1, part.title, part.main, part.detail, part.voice, part.chrome)

        if self.video:
            mode, mic, chat = self.video.mode.current(), self.video.mic.current(), self.video.chat.current()
        else:
            mode, mic, chat = 0, 0, 0
        voice = snapshot.voice and not muted
        chrome = snapshot.music and not muted
        pick = ("off", "cable", "raw")[max(0, mic)]
        rows = record_rows(mode == 1, pick, voice, chrome,
                           ("unknown", "same", "separate", "browser")[max(0, chat)],
                           snapshot.local, mode == 2, self.capture)
        audio = ("게임", "모두", "없음")[max(0, mode)]
        source = ("꺼짐", "가상 마이크", "실제 마이크")[max(0, mic)]
        part = record_part(rows, audio, source, "" if mode == 2 else capture_off(self.capture, pick))
        self.summary.show_part(2, part.title, part.main, part.detail, part.voice, part.chrome,
                               part.tone)


def status_sentence(sent, heard, live):
    """The status as one whole sentence: what my output device plays of my voice (heard) and
    what goes to the virtual mic (sent: 목소리, Chrome), with 을/를 by the last word."""
    if sent:
        what = "와 ".join(sent)  # 목소리와 Chrome
        if heard and sent == ["목소리"]:
            return "목소리를 듣고 가상 마이크로 보내는 중"
        if heard and "목소리" in sent:
            return "목소리를 듣고 Chrome과 함께 보내는 중"
        if heard:
            return f"목소리를 듣고 {what}{obj(what)} 보내는 중"
        return f"{what}{obj(what)} 가상 마이크로 보내는 중"
    if live:
        return "목소리를 듣는 장치로 듣는 중"
    return "마이크와 공유 꺼짐"


def map_causes(desk, snapshot, sent):
    """What keeps the paths from running, the most basic first: (cause, message, tone). The
    warning line over the cards says the first, once; the cards show only their short state
    and their switches keep each reason as a tooltip. The engine comes first: without it the
    virtual mic and the Chrome share cannot run at all.

    One scale: red for an error (an engine or host that failed, a muted virtual mic), yellow
    for a device to check or connect."""
    app, host = desk.app, desk.host
    causes = []
    if not app.autotune_ready:
        causes.append(("engine", ENGINE_HINT, "red"))
    if not app.devices:
        causes.append(("mic", NO_MIC, "amber"))
    if snapshot.cable_muted and sent:
        causes.append(("cable_muted", "Windows에서 CABLE Output의 음소거와 입력 음량을 확인하세요.", "red"))
    if host and host.state.get("Error") and not host.worker.is_alive():
        causes.append(("host", host.state["Error"], "red"))
    if not sent and not any(not app.is_cable(name) for _, name in app.outputs):
        # No output at all reads as the studio says it; only CABLE Input (a virtual mic's
        # input, never a place to listen) leaves no earphones or speakers.
        causes.append(("output", NO_EARPHONES if app.outputs else NO_OUTPUT, "amber"))
    if app.native_audio and desk.endpoints is not None and not snapshot.available:
        causes.append(("cable", NO_CABLE, "amber"))
    return causes


def lead_cause(app, causes):
    """The cause the warning line shows now (None while a clip or a take speaks first)."""
    if app.clip_until > time.monotonic() or app.state == "recording" or not causes:
        return None
    return causes[0][0]


def meter_text(db):
    return db_label(db).replace(" dBFS", " dB")


def own_tip(widget, text):
    """A control's own tooltip, shown while nothing blocks it (set_why keeps it aside)."""
    if widget.property("ownTip") != text:
        widget.setProperty("ownTip", text)
        if widget.isEnabled() or widget.toolTip() == "":
            widget.setToolTip(text)


def polish_tone(widget, tone):
    if widget.property("tone") != tone:
        polish(widget, tone=tone)


def stop_look(button, busy, undo):
    """모두 중지 weighs what it would stop: a quiet bordered button with nothing live, tinted
    red while something runs, a plain bordered button while 다시 켜기 is on offer."""
    want = {"danger": busy, "on": busy, "quiet": not busy and not undo}
    if any((button.property(k) in (True, "true")) != v for k, v in want.items()):
        polish(button, **want)
