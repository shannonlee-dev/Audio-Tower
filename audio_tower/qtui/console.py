"""The app shell: the Mac window (sidebar, unified toolbar), the 소리 길 page (the cards and
their connectors, the summary band, the Windows device list) and the other pages."""

from __future__ import annotations

from ..words import say
import os
import queue
import threading
import time

from PySide6.QtCore import QEvent, QFileInfo, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QImage
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileIconProvider,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpacerItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from ..config import APP_NAME
from ..core.app_mics import BROWSERS, DEFAULT_MIC, NOT_APPS, mic_rows
from ..core.meter_text import db_label
from ..core.routes import (
    AUDIBLE_PEAK,
    LISTENERS,
    SPEAKERS,
    bare_name,
    companion,
    default_monitor_target,
    device_label,
    device_title,
    is_cable,
    is_cable_source,
    map_output,
    routes,
)
from ..core.scenes import (
    MAX_NAME,
    RECORD_AUDIO,
    RECORD_CHAT,
    RECORD_DEFAULT,
    RECORD_MIC,
    SHORTCUTS,
    name_problem,
    shortcut,
)
from ..tune.presets import PRESETS, version_label
from ..ui.dialogs import messagebox
from ..ui.routing import (
    BUSY,
    CAPTURE_UNKNOWN,
    ENGINE_DETAIL,
    FEEDBACK,
    FEEDBACK_WHY,
    NO_CABLE,
    NO_EARPHONES,
    NO_ENGINE,
    NO_MIC,
    NO_OUTPUT,
    STOP_PARTS,
    Heard,
    blockers,
    cable_pair,
    capture_off,
    listen_part,
    listeners_name,
    obj,
    record_part,
    record_rows,
    routing,
    send_part,
    subject,
    toward,
)
from ..ui.scenes import (
    KEYFIND_STOPPED,
    REFUSED,
    WAIT,
    Notice,
    SceneBook,
    capture,
    describe,
    would_change,
)
from . import dialogs, theme
from .app_mixer import Elided, initial
from .dialogs import explain
from .kit import (
    UNDO_MS,
    Combo,
    Hush,
    Marks,
    Switch,
    Watch,
    first_stop,
    hand_keyboard,
    key_focus,
    pill,
    press_on_enter,
    separator,
    set_why,
)
from .paths import (
    NO_CABLE_STATE,
    AppsCard,
    AppSound,
    Board,
    Code,
    ColourKey,
    Mark,
    MicRowView,
    MicsCard,
    OutputCard,
    OutputRow,
    PathCard,
    Summary,
    note,
    peak_db,
)
from .shell import (
    FOLD_BELOW,
    HelpButton,
    SceneButton,
    SceneRow,
    SceneSlots,
    Sidebar,
    Toolbar,
    status_ring,
)
from .stations import NO_DEVICES, NO_DEVICES_WHY, Stations
from .taskbar import TaskbarStatus
from .theme import (
    CHROME,
    VIRTUAL,
    VOICE,
    polish,
)

CABLE_SITE = say("https://vb-audio.com/Cable/")
# VB-CABLE installed while the app runs (Console.find_cable).
CABLE_FOUND = say("VB-CABLE을 찾았습니다. 바로 쓸 수 있습니다.")
CABLE_RESTART = say("Windows를 다시 시작하면 쓸 수 있습니다.")
# The 가상 마이크 card's status line without VB-CABLE: the state, then the way out (NO_CABLE's,
# short enough for the card's one line; the whole sentence is its tooltip).
CABLE_MISSING = say(f"{NO_CABLE_STATE}. 설치하면 앱이 알아서 찾습니다.")
RECORD_KEYS = (RECORD_AUDIO, RECORD_MIC, RECORD_CHAT)  # 녹화 소리's popups, in order
# The five views: (key, sidebar and toolbar title, the method that shows it); Ctrl+1..5 in
# this order.
VIEWS = (("map", "소리 길", "show_map"), ("mixer", "앱별 믹서", "show_mixer"),
         ("video", "녹화 소리", "show_video"), ("studio", "녹음실", "show_studio"),
         ("keyfind", "키 찾기", "show_keyfind"))
STOP_TEXT = "모두 중지"
STOP_TIP = say(f"{STOP_PARTS}를 모두 끕니다 (Ctrl+Shift+X)")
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
UNREAD = "레벨 읽을 수 없음"  # sending, but neither the host nor Windows reads CABLE Input
# The 볼륨 엔진 starts only with the 튠 엔진 loaded, so this is the mixer's only reason to stay shut.
MIXER_OFF = "튠 엔진을 불러오지 못해 앱별 믹서를 열 수 없습니다. 앱을 다시 설치하세요."
NO_READING = "— dB"  # a level readout with nothing measured: an empty value, not a state
# The warning line with nothing to warn about: what the page does.
GUIDE = ("마이크를 켜면 듣는 장치와 가상 마이크로 보낼 수 있습니다. "
         "연결선을 누르면 그 길이 켜지거나 꺼집니다.")
DETACHED = "선택한 출력 장치가 분리됐습니다. 듣는 장치 카드의 장치 추가에서 다른 장치를 고르세요."
ADD_DEVICE = "장치 추가…"
# The 앱 소리 출력 card's one sentence: what goes to the device its popup picks. With no
# device to name the popup alone says 출력 장치 없음 and the sentence stays empty: the warning
# line above the board already says what to connect, so the card does not say it again.
HUB_SENTENCE = "Chrome과 다른 앱 소리가 이 장치로 나갑니다."
# With no list the popup already says 목록을 읽지 못함: the sentence says only what that
# leaves the card unable to show.
HUB_NO_LIST = "앱 소리가 어느 장치로 나가는지 알 수 없습니다."
SAME_AS_MIC = "마이크와 같은 장치"
# 앱 마이크 with no row, and the note over its whole list.
NO_MIC_APPS = "앱이 소리를 쓰면 여기에 나타납니다."
MICS_OFF = say("이 Windows에서는 앱마다 마이크를 고를 수 없습니다.")
MICS_NOTE = say("앱이 마이크를 다음에 열 때부터 적용되고, Windows가 기억합니다. 앱이나 사이트의 "
                "마이크 설정은 기본값으로 두세요.")
# What the tuner's switch needs while it cannot be pressed.
TUNE_OFF = "마이크를 켜면 튠을 켜고 끌 수 있습니다."
# 녹화 소리's picks before that page was opened: its first choices.
RECORD_DEFAULTS = ("선택한 앱만", "꺼짐")
# How long a scene's notice stays beside the toolbar's controls.
NOTE_MS = 8000
SCENE_SAVE = "현재 상태를 장면으로 저장…"
SCENE_ORDER = "단축키 바꾸기…"
# Two whole lines: the list itself shows each scene on its number.
SCENE_ORDER_NOTE = ("장면을 다른 자리로 끌거나, 고른 뒤 Alt+↑↓로 옮기세요.\n"
                    "4번 아래로 옮기면 단축키가 없어집니다.")
# How long a scene loaded off 소리 길 waits to mark what it changed there: as long as its
# notice would stay. Later, the board shows the setup without marks.
MARKS_WAIT_S = 8.0
SCENE_NOTE = "마이크, 듣는 장치, 가상 마이크로 보내기, Chrome 공유, 녹화 소리 설정과 앱 소리 출력을 저장합니다. 튠은 저장하지 않으며, 장면을 불러와도 바뀌지 않습니다."


def label(text="", kind=None, tone=None, parent=None) -> QLabel:
    widget = QLabel(text, parent)
    polish(widget, **{k: v for k, v in (("kind", kind), ("tone", tone)) if v})
    return widget


class Sized(QWidget):
    """A page that hands its height to its owner whenever the window resizes it."""

    def __init__(self, sized):
        super().__init__()
        self._sized = sized

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sized(event.size().height())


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
    button = link("음량 100%", action, say("Windows 음량과 음소거를 바꿉니다"))
    button.setMinimumWidth(button.sizeHint().width())
    button.setText("음량")
    return button


class Sheet(dialogs.Sheet):
    """A setting's sheet (device volume, VB-CABLE, a scene's name and slots): the app's one
    sheet (dialogs.Sheet) with no symbol, dropped under the toolbar. Its heading and note,
    then what the caller lays out in box, then buttons() at the bottom right."""

    def __init__(self, parent, title, heading, note):
        super().__init__(parent, heading, note, None)
        self.setWindowTitle(title)
        self.setAccessibleName(title)
        # One reading width for every setting's sheet (the alert's widest message column),
        # so a list or a value grid has room and its lines break where they should.
        self.panel.setMinimumWidth(dialogs.TEXT_WIDTH[1] + 40)
        self.box = self.words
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
        placed rightmost, as macOS orders a sheet's buttons. Returns them in the given order."""
        made = {text: self.add(text, None, primary=primary, action=action)
                for text, action, primary in items}
        return [made[text] for text, _action, _primary in items]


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
        self.stand_ins = None  # the icon provider's generic icons, as _look renders them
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
        """The program's own icon at 22 px (on the UI thread, once per exe), or None. The icon
        provider's stand-ins (the blank page, the default program icon) are not the program's
        own: those give None too, so the row shows app_glyph's neutral tile, never a mix."""
        found = self.found.get(key)
        if found is None or not found.path:
            return None
        if found.path not in self.icons:
            provider = QFileIconProvider()
            icon = provider.icon(QFileInfo(found.path))
            pixmap = None
            if not self._generic(provider, icon):
                pixmap = icon.pixmap(QSize(22, 22), 2.0)
            self.icons[found.path] = pixmap if pixmap is not None and not pixmap.isNull() else None
        return self.icons[found.path]

    def _generic(self, provider, icon):
        """True when icon is null or one of the provider's stand-ins, compared as a 16 px
        rendering (the stand-ins are read once: the blank file and an exe that has no icon)."""
        look = self._look(icon)
        if look is None:
            return True
        if self.stand_ins is None:
            blank = provider.icon(QFileIconProvider.IconType.File)
            no_icon = provider.icon(QFileInfo("audio-tower-no-such-program.exe"))
            self.stand_ins = [x for x in (self._look(blank), self._look(no_icon)) if x is not None]
        return any(look == other for other in self.stand_ins)

    @staticmethod
    def _look(icon):
        if icon.isNull():
            return None
        image = icon.pixmap(QSize(16, 16), 1.0).toImage()
        return None if image.isNull() else image.convertToFormat(QImage.Format.Format_ARGB32)


class Console:
    def __init__(self, app):
        self.app = app
        self.root, self.view = app.root, app.view
        root = self.root
        self.services = app.platform.console
        make_taskbar = getattr(self.services, "taskbar", None)
        self.badge = TaskbarStatus(app.root, make_taskbar() if make_taskbar else None)
        self.stereo = self.services.stereo(app.audio, app.native_audio)
        self.preview = self.services.preview(app.audio)
        self.restore_dual = False
        self.endpoints = None
        self.host = self.services.audio_host() if app.native_audio else None
        # 앱 마이크: the platform's per-app microphones, or None where there are none.
        make_mics = getattr(self.services, "app_mics", None)
        self.mics = make_mics() if make_mics and app.native_audio else None
        self.mic_sheet = []  # the open list's rows (show_app_mics)
        self.node_devices = {}
        self.app_mixer = None
        self.video = None
        self.keyfind = None
        # 키 찾기 hears Chrome alone through the DLL's process loopback (the engine's).
        self.chrome_capture = (getattr(self.services, "chrome_capture", None)
                               if app.native_audio else None)
        self.refresh_at = 0
        # Windows' capture switches (sound, microphone), read with the device scan:
        # what a recording can hold at all, for 녹화 소리 and the summary band alike.
        self.capture = CAPTURE_UNKNOWN
        self.cable = None
        # VB-CABLE installed while the app runs (find_cable): the cable Windows lists that the
        # sound card list was last read again for, what that waits for now (WAIT's words, ""
        # for nothing), and whether its notice is still to come once the list is read.
        self.cable_tried = None
        self.cable_wait = ""
        self.cable_back = False
        self.closed = False
        self.fault = ""
        self.paths = routes({}, "")
        # The device my voice left when 튠 → 기본 출력 switched it (not mirrored), and how
        # to undo that: "start" stops the mic it started, "cable" returns to the virtual mic.
        self.voice_home, self.voice_home_undo = "", ""
        self.undo, self.undo_id = None, None  # what 모두 중지 turned off, for 다시 켜기
        # 녹화 소리's picks until its page is built (then its popups hold them).
        self.record = RECORD_DEFAULT
        # 장면: the saved setups, kept beside the studio's settings.
        self.scenes = SceneBook(app.config)
        self.note_id = None  # the timer that clears the toolbar's notice
        self.scene_undo_id = None  # the timer that ends 되돌리기 beside the notice
        # What that 되돌리기 takes back: "removed" (a 삭제 or 덮어쓰기) or "recall" (a scene
        # recalled from the keyboard); where the keyboard was before a keyboard recall.
        self.scene_undo_kind, self.scene_undo_from = "", None
        # What the last load changed, for 소리 길's marks when it was loaded on another page.
        self.pending_marks = None
        self.finishing = False  # finish_scene runs (it renders; render must not start it again)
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
        self.marks = Marks(self.home)  # what a scene's load changed, marked on 소리 길
        self.stack.addWidget(self.home)
        self.stack.addWidget(studio)
        root.setCentralWidget(shell)
        self.show_map()
        self._place(1840, 940)
        root.bind("<Control-Shift-X>", lambda _: self.stop_all())
        for number, (_key, _text, action) in enumerate(VIEWS, 1):
            root.bind(f"<Control-Key-{number}>", lambda _, name=action: getattr(self, name)())
        for number in range(1, SHORTCUTS + 1):
            root.bind(f"<Control-Shift-Key-{number}>", lambda _, n=number: self.scene_key(n))
        root.on_destroy(self.close)
        self.tick_id = root.after(80, self.tick)

    # --- building ------------------------------------------------------------------------
    def _toolbar(self):
        """The unified toolbar: the view's title, then 장면 (its menu), the help button (F1),
        final listen and 모두 중지. The sidebar's rows are the views (Ctrl+1..5); its footer
        is the status."""
        self.toolbar = bar = Toolbar()
        self.tabs = self.sidebar.items
        self.map_button, self.mixer_button = self.tabs["map"], self.tabs["mixer"]
        self.video_button, self.studio_button = self.tabs["video"], self.tabs["studio"]
        self.scene_button = SceneButton(self.open_scene_menu)
        self.scene_menu = QMenu(self.root)
        self.scene_menu.setObjectName("SceneMenu")
        # The menu's rounded card, with nothing square behind its corners.
        self.scene_menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.scene_menu.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.scene_menu.setToolTipsVisible(True)
        # 되돌리기 after a 삭제 or 덮어쓰기, or after a scene recalled from the keyboard,
        # beside its notice for UNDO_MS, as 모두 중지 offers 다시 켜기: a bordered push
        # button, in Tab order, Space or Enter to press.
        self.scene_undo = pill("되돌리기", self.undo_scene)
        press_on_enter(self.scene_undo)
        self.scene_undo.hide()
        bar.add(self.scene_undo)
        bar.add(self.scene_button)
        # The F1 sheet, findable without knowing F1.
        self.keys_button = HelpButton(self.app.show_shortcuts, "도움말과 단축키 (F1)")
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
        """소리 길: the warning line, the board (cards and connectors) and its colour key, then
        every Windows device, scrolling over the summary band, which is docked at the page's
        foot so the glance read (Teams, my device, a recording) is always in view. Nothing
        on the page moves when a state changes."""
        page = Sized(self._fit_map)
        page.setObjectName("Page")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.viewport().setAutoFillBackground(False)
        outer.addWidget(scroll, 1)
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
        column = self.map_column = QVBoxLayout(content)
        column.setContentsMargins(28, self.MAP_TOP, 28, 28)
        column.setSpacing(0)
        # The page's one warning line: the cause the system reports first, or what the page
        # does. Yellow (or red for an error) only when there is something to fix.
        self.explain = Elided(tone="quiet")
        self.explain.setFixedHeight(20)
        self.explain.setAccessibleName("안내")
        # It starts and ends where the cards do (the board keeps Board.LEFT and RIGHT for the
        # connectors that climb past its outer columns), so it reads as the board's caption.
        line = QHBoxLayout()
        line.setContentsMargins(Board.LEFT, 0, Board.RIGHT, 0)
        line.addWidget(self.explain)
        column.addLayout(line)
        self.explain_gap = QSpacerItem(0, self.EXPLAIN_GAP, QSizePolicy.Policy.Minimum,
                                       QSizePolicy.Policy.Fixed)
        column.addItem(self.explain_gap)
        self.diagram = Board()
        self.diagram.chosen.connect(lambda _kind, key: self.toggle_edge(key))
        column.addWidget(self.diagram)
        self._cards()
        column.addSpacing(18)
        self.colour_key = ColourKey()
        self.key_hush = Hush(self.colour_key)  # with the board, while nothing can be heard
        column.addWidget(self.colour_key)
        column.addSpacing(36)
        column.addLayout(self._devices())
        column.addStretch(1)
        # The summary band, docked under the scrolling page behind a hairline (as the
        # toolbar's), in the same capped column as the board.
        outer.addWidget(separator())
        dock = QHBoxLayout()
        dock.setContentsMargins(0, 0, 0, 0)
        dock.setSpacing(0)
        foot = QWidget()
        foot.setObjectName("Page")
        foot.setMaximumWidth(Board.MAX_WIDTH + 56)
        foot.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        band = self.band = QVBoxLayout(foot)
        band.setContentsMargins(28, 8, 28, 10)
        self.summary = Summary()
        self.summary.setAccessibleName("소리 요약")
        band.addWidget(self.summary)
        dock.addStretch(0)
        dock.addWidget(foot, 1)
        dock.addStretch(0)
        outer.addLayout(dock, 0)
        # The page's scroll bar takes width from the column over the band: give the band the
        # same, so the two line up.
        bar = scroll.verticalScrollBar()

        def line_up(*_):
            dock.setContentsMargins(0, 0, bar.sizeHint().width() if bar.maximum() > 0 else 0, 0)

        bar.rangeChanged.connect(line_up)
        self._tab_order()
        return page

    # Over the warning line, under the toolbar's hairline (the line's own room adds 4 px of
    # air over its words), and under it, over the column names: the line is the board's
    # caption, not one of its labels. A short window closes it up with the board
    # (SHORT_EXPLAIN_GAP).
    MAP_TOP = 5
    EXPLAIN_GAP, SHORT_EXPLAIN_GAP = 3, 1
    # At the scroll's top the board's lowest card keeps this much clear of the band's
    # hairline, tall or short, so its foot never reads as cut by the band.
    BOARD_CLEAR = 12
    # The 소리 길 page's height at which the board and the whole band are in view together:
    # the warning line, the board and its clear room, the hairline and the band with its
    # margins (887: a window about 940 px tall).
    MAP_TALL = (MAP_TOP + 20 + EXPLAIN_GAP + Board.full_height() + BOARD_CLEAR
                + 1 + 8 + Summary.HEIGHT + 10)

    def _fit_map(self, height):
        """A window too short for the board over the full band (a page under MAP_TALL, a
        window under about 940 px) closes up the board and compacts its list cards, and sets
        the band in one line per part, so the whole board shows over the band with
        BOARD_CLEAR to spare down to a 708 px page (a 760 px window). Only the window's height
        decides: a state change moves nothing."""
        short = height < self.MAP_TALL
        if not hasattr(self, "band") or self.summary.is_short == short:
            return
        self.diagram.short(short)
        self.summary.short(short)
        self.explain_gap.changeSize(0, self.SHORT_EXPLAIN_GAP if short else self.EXPLAIN_GAP,
                                    QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.map_column.invalidate()
        self.band.setContentsMargins(28, 6 if short else 8, 28, 6 if short else 10)
        self._tab_order()  # 장치 추가… moved between 듣는 장치's header and its foot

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
        board.put("chrome", card, (self.chrome_line,))

        # 튠: its switch and preset, the level it sends on, the engine and its delay.
        self.tune = Switch("", lambda: self.toggle_edge("tune"))
        self.tune.setAccessibleName("튠")
        card = self.tune_card = PathCard("튠", Mark("tune"), self.tune, "보내는 레벨", verb="켜기")
        self.preset = Combo()
        self.preset.setAccessibleName("튠 프리셋")
        self.preset.configure(values=[version_label(v) for v in PRESETS])
        # The preset's own name leads; what it sounds like follows quietly (빠르게 딱), as on
        # 녹음실's buttons. The whole value (스냅 VER1) is each row's tooltip.
        names = {version_label(v): (PRESETS[v].name, PRESETS[v].sound) for v in PRESETS}
        self.preset.set_aside(lambda value: names.get(value, (value, "")))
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
        self.default_output.setAccessibleName(say("앱 소리 출력 장치 (Windows 기본 출력)"))
        self.default_output.setToolTip("음악, 브라우저, 알림 등 다른 앱의 소리가 나가는 곳 (내 목소리는 아님)")
        self.default_output.set_display(self.device_name)
        self.default_output.bind("<<ComboboxSelected>>", lambda _: self.make_default())
        card.row.addWidget(self.default_output, 1)
        card.level.hide()
        card.side.hide()
        self.hub_note = note(2, Qt.AlignmentFlag.AlignLeft)
        self.hub_note.setText(HUB_SENTENCE)
        card.body.insertSpacing(3, 10)
        card.body.insertWidget(4, self.hub_note)
        board.put("windows", card, (self.hub_note,))

        # 다른 앱: every app the volume engine reports besides Chrome, with its own icon and
        # name (looked up once per app, off the UI thread).
        self.apps_card = AppsCard()
        services = getattr(self, "services", None)
        self.app_names = AppNames(getattr(services, "app_identity", None))
        board.put("apps", self.apps_card, [row.name for row in self.apps_card.rows])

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
        self.listeners_button = link("듣는 앱", self.show_receivers, say("CABLE Output 입력을 연 앱"))
        card.row.addWidget(self.listeners_button)
        self.target_note = card.add_side(note(2))
        self.target_note.setMinimumWidth(96)
        self.cable_help = card.add_side(fix(say("VB-CABLE 설치 안내"), self.cable_guide))
        board.put("virtual", card, (self.listeners,))

        # 앱 마이크: the microphone each app gets, where the system can pick one per app.
        self.mics_card = MicsCard(self.assign_mic, self.mic_name, self.show_app_mics)
        board.put("mics", self.mics_card)
        self.mics_card.setVisible(getattr(self, "mics", None) is not None)

    def _devices(self):
        """Windows 장치: every Windows input and output, its level, volume and mute."""
        box = QVBoxLayout()
        box.setSpacing(0)
        heading = QHBoxLayout()
        heading.setSpacing(8)
        heading.addWidget(label(say("Windows 장치"), kind="title"))
        heading.addStretch(1)
        self.refresh = pill("새로고침", self.rescan)
        self.refresh.setToolTip("장치 목록을 다시 읽습니다 (F5)")
        keep = self.refresh.sizePolicy()
        keep.setRetainSizeWhenHidden(True)  # while a card offers it, nothing moves
        self.refresh.setSizePolicy(keep)
        heading.addWidget(self.refresh)
        self.sound_settings = pill(say("Windows 소리 설정 열기"), self.settings)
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
        self.stations.setAccessibleName(say("Windows 장치 목록"))
        box.addWidget(self.stations)
        box.addSpacing(8)
        # Said only while there are devices to press.
        self.device_hint = label(say("장치를 누르면 Windows 음량과 음소거를 바꿉니다."), tone="quiet", kind="small")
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
                 self.branch, self.second_volume, self.output, self.mics_card.more,
                 *(row.pick for row in self.mics_card.rows), self.diagram, self.refresh,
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
        if key != "keyfind" and self.keyfind is not None:
            self.keyfind.leave()  # it listens on; the answer waits for the page
        if key != "map" and hasattr(self, "marks"):
            self.marks.clear()  # a mark is for the glance at 소리 길, not for a page behind
        for name, item in self.tabs.items():
            item.set_on(name == key)
        self.toolbar.set_title(next(text for name, text, _ in VIEWS if name == key))
        self._show_finding()

    def _show_finding(self):
        """키 찾기 at work while another page is on screen: its sidebar row's ring."""
        self.sidebar.set_finding(*(self.keyfind.mark() if self.keyfind is not None
                                   else (None, 0.0)))

    def on_page(self, widget):
        return widget is not None and self.stack.currentWidget() is widget

    def _video(self):
        """녹화 소리's page, built once; it takes the picks kept until then."""
        if not self.video:
            from .screen_capture import ScreenCapture
            self.video = ScreenCapture(self)
            for box, keys, key in zip(self._record_boxes(), RECORD_KEYS, self.record, strict=True):
                box.current(keys.index(key))
            self.stack.addWidget(self.video.frame)
        return self.video

    def _record_boxes(self):
        return self.video.mode, self.video.mic, self.video.chat

    def record_picks(self):
        """녹화 소리's three picks as keys (core.scenes.RECORD_*), read where they are kept."""
        if not self.video:
            return self.record
        return tuple(keys[max(0, box.current())]
                     for box, keys in zip(self._record_boxes(), RECORD_KEYS, strict=True))

    def set_record(self, picks):
        """Pick 녹화 소리's popups as the owner would (the page's prediction follows)."""
        self.record = tuple(picks)
        if not self.video:
            return
        for box, keys, key in zip(self._record_boxes(), RECORD_KEYS, picks, strict=True):
            if box.current() != keys.index(key):
                box.current(keys.index(key))
                box.event_generate("<<ComboboxSelected>>")

    def show_video(self):
        self.hide_mixer()
        self._video()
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
            self.app_mixer = AppMixer(self.root, self.host, self.app_names)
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
        self._play_pending_marks()  # a scene loaded on another page a moment ago

    def show_studio(self):
        self.stop_preview()
        self.hide_mixer()
        self.stack.setCurrentWidget(self.view.body)
        self._tab("studio")
        arrive = getattr(self.view, "arrive", None)
        if arrive is not None:
            arrive()  # a key 키 찾기 just put in 비트 키 is marked there

    def show_keyfind(self):
        self.hide_mixer()
        if not self.keyfind:
            from .keyfind import KeyFinder
            self.keyfind = KeyFinder(self)
            self.stack.addWidget(self.keyfind.frame)
        self.stack.setCurrentWidget(self.keyfind.frame)
        self._tab("keyfind")
        self.keyfind.arrive()
        self.keyfind.update()
        self._show_finding()  # seen: its row's ring goes

    def land(self, view, spot, keyed=False):
        """An F1 guide row chosen (이럴 때): its view opens with what the row's words name
        marked for a moment, as a scene's load marks 소리 길 (kit.Marks: a tint in that
        sound's colour, held, then faded), so the eye lands on the card instead of looking
        for it. spot: virtual (the 가상 마이크 card and the summary's first part), outputs
        (the 듣는 장치 card), team (녹화 소리's 상대방 목소리 rows) or start (키 찾기's Chrome
        반주 card). Chosen from the keyboard, the keyboard goes to what the row says to press
        (보내기, the first device row, the popup, 분석 시작)."""
        getattr(self, f"show_{view}")()
        if spot == "team":
            self.video.land(keyed)
            return
        if spot == "start":
            self.keyfind.land(keyed)
            return
        card, marks = {
            "virtual": (self.virtual_card, {(self.virtual_card, None): VIRTUAL,
                                            (self.summary, 0): VIRTUAL}),
            "outputs": (self.output_card, {(self.output_card, None): VOICE}),
        }[spot]
        self.pending_marks = None  # a scene's marks would cover the one asked for
        self.marks.play(marks)
        if keyed:
            hand_keyboard(first_stop(card))

    def release_loopback(self):
        """A take or the Chrome share is about to start the DLL's one loopback: 키 찾기 stops
        listening first (its capture would be cut, or would cut theirs). True when it was
        listening."""
        if self.keyfind is not None:
            return self.keyfind.cancel("녹음이나 Chrome 공유가 시작돼 분석을 멈췄습니다.\n끝난 뒤 다시 누르세요.")
        return False

    def chime_device(self):
        """Where the 띠링 plays: the device the owner hears Chrome on, the Windows default
        output; when that is the virtual cable, the device my voice is heard on. Never a
        virtual cable (it would reach voice chat), and None when no such device is known."""
        rows = self.endpoints.items.values() if self.endpoints else ()
        names = [d.name for d in rows if not d.capture and d.default]
        local = self.app.local_output
        index = next((i for i, name in self.app.outputs if name == local), None)
        for name in names:
            if not is_cable(name):
                found = self.services.output_device(self.app.audio, name)
                if found is not None:
                    return found
        if index is not None and local and not is_cable(local):
            return index
        return None

    def chime(self):
        """The 띠링 when 키 찾기 has its answer, on chime_device(); nothing without one."""
        device = self.chime_device()
        if device is None:
            return False
        from ..core import chime
        try:
            hostapi = self.app.audio.query_devices(device)["hostapi"]
            settings = self.app.device_policy.stream_settings(self.app.audio, hostapi)
        except Exception:  # noqa: BLE001 - a device list that changed: play without settings
            settings = None
        chime.play(self.app.audio, device, settings[1] if settings else None)
        return True

    @staticmethod
    def select(src, target):
        if src.current() >= 0 and str(target["state"]) == "readonly":
            target.current(src.current())
            target.event_generate("<<ComboboxSelected>>")

    def rescan(self):
        """F5 or 새로고침: the devices read again; a VB-CABLE Windows lists that the app does
        not have yet is looked for again too (find_cable)."""
        self.refresh_at = 0
        if self.find_cable(again=True):
            return  # it reads the devices itself
        self.app.refresh_devices()

    def audio_wait(self) -> str:
        """What keeps the sound card list from being read again now, as the words before
        "VB-CABLE을 불러옵니다" (녹음이 끝나면, 마이크를 끄면), "" when nothing does: reading it
        again closes every stream the app has open on it."""
        app = self.app
        if app.state != "idle":
            return WAIT.get(app.state, "장치 목록을 다 읽으면")
        if app.monitor_on:
            return "마이크를 끄면"
        if self.preview.active:
            return "최종 입력 듣기를 끄면"
        if self.stereo.active:
            return "Chrome 공유를 끄면"
        mixer = getattr(getattr(self.view, "library", None), "mixer", None)
        if mixer is not None and mixer.player.playing:
            return "믹스 재생을 멈추면"
        return ""

    def find_cable(self, again=False) -> bool:
        """VB-CABLE installed while the app runs: Windows lists it at once, but the sound card
        list the app's streams open from was read at start. Once Windows lists both ends and
        nothing is open on that list (audio_wait), it is read again, once per cable (again:
        F5, once more) and the devices after it; the 가상 마이크 card then comes back where it
        was, with a notice (render). True when the list was read again with the cable in it."""
        rows = self.endpoints.items.values() if self.endpoints else ()
        source, sink = cable_pair(rows)
        if self.cable is not None or source is None or sink is None or not self.app.native_audio:
            self.cable_wait = ""
            if source is None or sink is None:
                self.cable_tried = None
            return False
        seen = (source.name, sink.name)
        if seen == self.cable_tried and not again:
            return False
        self.cable_wait = self.audio_wait()
        reload = getattr(self.services, "reload_audio", None)
        if self.cable_wait or reload is None:
            return False
        self.cable_tried = seen
        if not reload(self.app.audio):
            return False
        self.scan()
        if self.cable is None:
            return False  # not in the list yet: the card says Windows must restart first
        self.cable_back = True
        self.app.refresh_devices()
        return True

    def cable_line(self) -> str:
        """The 가상 마이크 card's status line while VB-CABLE is missing (its title stays 가상
        마이크): VB-CABLE 없음 and the way out; once Windows lists a new cable, what reading
        it waits for; read and still not there, a restart of Windows (the driver is not
        running until then)."""
        if self.cable_wait:
            return say(f"{self.cable_wait} VB-CABLE을 불러옵니다.")
        if self.cable_tried is not None:
            return CABLE_RESTART
        return CABLE_MISSING

    def cable_sentence(self) -> str:
        """The warning line's sentence for VB-CABLE: NO_CABLE, or once Windows lists a new
        cable, that it is installed and what comes next (cable_line)."""
        if self.cable_wait:
            return say(f"VB-CABLE이 설치되었습니다. {self.cable_wait} 불러옵니다.")
        if self.cable_tried is not None:
            return say(f"VB-CABLE이 설치되었습니다. {CABLE_RESTART}")
        return NO_CABLE

    def cable_found(self):
        """The cable read in (find_cable) and in the output list: a notice, and the 가상
        마이크 card marked where it came back (on 소리 길 now, or when it is next shown)."""
        self.cable_back = False
        self.say(CABLE_FOUND, tone="quiet")
        marks = {(self.virtual_card, None): None}
        if self.on_page(self.home):
            self.marks.play(marks)
        else:
            self.pending_marks = (lambda: marks, time.monotonic())

    # --- the cards' own actions ----------------------------------------------------------------
    def show_receivers(self):
        """The apps that opened CABLE Output, the virtual mic's recording side."""
        names = self.paths.receivers
        text = "조회할 수 없습니다." if names is None else (
            "\n".join(names) or "감지된 앱이 없습니다.")
        messagebox.showinfo(say("CABLE Output 입력을 연 앱"),
                            text + "\n\n입력을 열어 둔 상태입니다. 실제 녹화나 상대방 수신 여부는 해당 앱에서 확인하세요.",
                            parent=self.root)

    def mic_name(self, name):
        """A microphone as 앱 마이크's popups name it."""
        return "가상 마이크" if is_cable_source(name) else self.device_name(name)

    def assign_mic(self, key, name):
        """앱 마이크's popup: the app gets this microphone from the next time it opens one."""
        rows = self.endpoints.items.values() if self.endpoints else ()
        device = next((d.key for d in rows if d.capture and d.name == name), None)
        if name == DEFAULT_MIC:
            device = ""
        if device is None or self.mics is None:
            return
        app = self.mics.state.get(key)
        self.mics.assign(key, device)
        if app is not None and app.open and device not in app.open:
            self.say("앱이 마이크를 다시 열면 바뀝니다")

    def _mic_keys(self, state):
        """The apps to read: the browsers, and every app the volume engine reports."""
        sessions = (s.get("Key") or "" for s in state.get("Sessions") or [])
        return tuple(dict.fromkeys((*BROWSERS, *(k for k in sessions if k and k not in NOT_APPS))))

    def _mic_apps(self, state):
        """앱 마이크's rows, or None where the system cannot pick a microphone per app."""
        mics = getattr(self, "mics", None)
        if mics is None:
            return None
        self.app_names.want(mics.state)
        own = {s.get("Key"): s.get("Name") for s in state.get("Sessions") or []}
        devices = {d.key: d.name for d in self.endpoints.items.values()} if self.endpoints else {}
        return mic_rows(mics.state, devices,
                        lambda key: self.app_names.name(key, own.get(key) or key))

    def _render_mics(self, rows):
        if rows is None:
            return
        choices = [DEFAULT_MIC, *sorted((d.name for d in self.endpoints.items.values() if d.capture)
                                        if self.endpoints else (), key=lambda n: not is_cable_source(n))]
        icons = {row.key: self.app_names.icon(row.key) for row in rows}
        self.mics_card.set_rows(rows, choices, icons, MICS_OFF if self.mics.error else NO_MIC_APPS)
        found = {row.key: row for row in rows}
        for view in self.mic_sheet:
            if view.row.key in found and not view.choosing:
                view.show_row(found[view.row.key], choices, icons[view.row.key])
        for key in self.mics.take_failed():
            name = found[key].name if key in found else key
            self.app.show_warning("마이크를 바꿀 수 없습니다",
                                  say(f"Windows가 {name}의 마이크 변경을 거절했습니다. Windows 소리 설정의 "
                                      "볼륨 믹서에서 바꿔 보세요."))

    def show_app_mics(self):
        """Every app's microphone in one list: the 앱 마이크 line, or the card's 외 N개."""
        state = self.host.state if self.host else {}
        rows = self._mic_apps(state) or ()
        sheet = Sheet(self.root, "앱 마이크", "앱마다 쓸 마이크", MICS_NOTE)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.viewport().setAutoFillBackground(False)
        holder = QWidget()
        holder.setAutoFillBackground(False)
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 8, 0)
        column.setSpacing(0)
        views = []
        for row in rows:
            view = MicRowView(self.assign_mic, self.mic_name)
            view.setFixedHeight(40)
            view.row = row
            views.append(view)
            column.addWidget(view)
        if not rows:
            column.addWidget(label(NO_MIC_APPS, tone="quiet"))
        column.addStretch(1)
        area.setWidget(holder)
        area.setFixedHeight(40 * min(8, max(1, len(rows))) + 4)
        sheet.box.addWidget(area)
        self.mic_sheet = views
        self._render_mics(None if self.mics is None else rows)
        sheet.finished.connect(lambda _: setattr(self, "mic_sheet", []))
        sheet.buttons(("닫기", sheet.accept, True))
        sheet.open() if os.environ.get("QT_QPA_PLATFORM") == "offscreen" else sheet.exec()
        return sheet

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
        if key == "mics":  # nor can this one: each app opens its microphone itself
            self.show_app_mics()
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
                say("Windows 출력은 끌 수 없습니다"),
                say("아무 장치에도 소리를 보내지 않는 설정은 Windows에서 지원하지 않습니다.\n"
                f"{device_title(row)}을(를) 기본 출력으로 유지합니다. 다른 장치의 선을 누르면 그쪽으로 옮깁니다."))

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
        hub = HUB_SENTENCE if names else "" if rows else HUB_NO_LIST
        if self.hub_note.text() != hub:
            self.hub_note.setText(hub)

    def windows_outputs(self):
        """The devices 앱 소리 출력's popup offers, by their Windows names ([] before the
        list is read)."""
        rows = self.endpoints.items.values() if self.endpoints else ()
        return [d.name for d in self.default_choices(rows)]

    def windows_default(self):
        """앱 소리 출력: the Windows default output's name ("" before the list is read)."""
        rows = self.endpoints.items.values() if self.endpoints else ()
        return next((d.name for d in self.default_choices(rows) if d.default), "")

    def make_default(self, name=None):
        """앱 소리 출력's popup: make the device picked there (or name, for a scene's recall)
        the Windows default output. The list knows it at once; the roles are read again on
        the next tick."""
        rows = list(self.endpoints.items.values()) if self.endpoints else []
        name = self.default_output.get() if name is None else name
        row = next((d for d in self.default_choices(rows) if d.name == name), None)
        if row is None or row.default:
            return
        try:
            self.services.set_default(row.key)
        except OSError as exc:
            text, detail = explain(exc, "장치 연결을 확인하고 다시 시도하세요.")
            messagebox.showerror("기본 출력 변경 실패", text, parent=self.root, detail=detail)
        else:
            for d in rows:
                if not d.capture:
                    d.default = d is row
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
            self.app.show_warning("장치 음량", say("이 장치는 Windows 소리 설정에서 확인하세요."))
            return
        sheet = Sheet(self.root, say("Windows 장치 음량"), row.name,
                      "바로 적용되며 이 장치를 쓰는 다른 앱에도 적용됩니다.")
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
        sheet = Sheet(self.root, say("VB-CABLE 설치 안내"), say("가상 마이크에는 VB-CABLE이 필요합니다"),
                      # A device's name never breaks across lines (no-break spaces).
                      say("VB-Audio 사이트에서 설치하세요. Windows에 CABLE\u00a0Input과 CABLE\u00a0Output이 "
                      "나타나면 앱이 알아서 찾습니다. 설치 프로그램이 Windows를 다시 시작하라고 하면 "
                      "따르세요.\n"
                      "이미 설치했다면 Windows 소리 설정에서 CABLE\u00a0Input과 CABLE\u00a0Output이 "
                      "켜져 있는지 확인하세요."))

        def site():
            sheet.accept()
            QDesktopServices.openUrl(QUrl(CABLE_SITE))

        def sound():
            sheet.accept()
            self.settings()

        sheet.buttons(("닫기", sheet.reject, False), (say("Windows 소리 설정"), sound, False),
                      (say("VB-CABLE 사이트 열기"), site, True))
        sheet.open() if os.environ.get("QT_QPA_PLATFORM") == "offscreen" else sheet.exec()
        return sheet

    def settings(self):
        try:
            self.services.open_settings("sound")
        except OSError as exc:
            self.app.show_warning(say("Windows 소리 설정"), *explain(exc, say("Windows 설정 → 시스템 → 소리를 직접 여세요.")))

    # --- 장면 ---------------------------------------------------------------------------------
    def open_scene_menu(self):
        """The 장면 button's menu, under it (left edges aligned, as a Mac pull-down)."""
        self.fill_scene_menu()
        button = self.scene_button
        self.scene_menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

    def fill_scene_menu(self):
        """The four slots in order, each scene with its Ctrl+Shift key and a check on the
        one the app is in (an empty slot before a later scene as 비어 있음), then the scenes
        with no number; 현재 상태를 장면으로 저장…; then 덮어쓰기, 이름 바꾸기 and 삭제
        (each a list of the scenes) and 단축키 바꾸기…. Right after a recall, while nothing
        was changed by hand, the first line takes it back. While a take runs the scenes are
        off and the first line says why."""
        menu, book = self.scene_menu, self.scenes
        menu.clear()
        active, matches = book.state(self)
        why = REFUSED.get(self.app.state, "")
        if why and book.scenes:
            menu.addAction(f"{why} 장면을 불러올 수 없습니다").setEnabled(False)
            menu.addSeparator()
        loaded = book.undoable(self)
        receivers = self.paths.receivers
        # What choosing each scene would change now, worked out once for the whole menu.
        changes = {scene.name: would_change(self, scene.setup, self.device_name, receivers)
                   for scene in book.scenes}
        fold = None  # changed by hand: (going back's changes, the changes every scene makes)
        if loaded:
            back = menu.addAction(f"‘{loaded}’ 불러오기 전으로 되돌리기")
            back.setEnabled(not why)
            back.setToolTip("\n".join(f"{part}: {words}" for part, words
                                       in describe(book.undo.before, self.device_name)))
            back.triggered.connect(lambda _=False: self.take_back_scene())
            menu.addSeparator()
        elif active and not matches:
            # Changed by hand since the scene: going back and overwriting, side by side, the
            # first saying what going back would change (what changed by hand).
            back = changes[active]
            # A change every scene would make (what was changed by hand) is said once, on
            # going back; each scene's line leads with a change of its own.
            every = [{words for words, risky in rows if not risky} for rows in changes.values()]
            fold = (back, set.intersection(*every) if len(every) > 1 else set())
            self._scene_row(menu, f"‘{active}’{toward(active)} 돌아가기", "", back,
                            not why, lambda _=False, n=active: self.recall_scene(n))
            over = menu.addAction(f"현재 상태로 ‘{active}’ 덮어쓰기")
            over.setEnabled(not why)
            over.setToolTip("지금 설정을 이 장면으로 저장합니다")
            over.triggered.connect(lambda _=False, n=active: self.overwrite_scene(n))
            menu.addSeparator()
        slots = book.slots()
        later = len(book.scenes)  # scenes still to list after each slot
        for slot, scene in enumerate(slots, 1):
            if scene is None:
                # An empty slot shows while a scene comes after it: the numbers stay put.
                if later:
                    empty = menu.addAction(f"비어 있음\t{shortcut(slot)}")
                    empty.setEnabled(False)
                    empty.setToolTip("새로 저장하는 장면이 이 번호를 씁니다")
                continue
            later -= 1
            self._scene_action(menu, scene, active, matches, why, changes[scene.name], fold)
        for scene in book.scenes:
            if not scene.slot:
                self._scene_action(menu, scene, active, matches, why, changes[scene.name], fold)
        if not book.scenes:
            menu.addAction("저장된 장면 없음").setEnabled(False)
        menu.addSeparator()
        menu.addAction(SCENE_SAVE).triggered.connect(lambda _=False: self.save_scene())
        if book.scenes:
            for title, command, more in (("현재 상태로 덮어쓰기", self.overwrite_scene, ""),
                                          ("이름 바꾸기", self.rename_scene, "…"),
                                          ("삭제", self.delete_scene, "")):
                sub = menu.addMenu(title)
                sub.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                sub.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
                for name in book.names():
                    sub.addAction(name + more).triggered.connect(
                        lambda _=False, n=name, run=command: run(n))
            menu.addAction(SCENE_ORDER).triggered.connect(lambda _=False: self.order_scenes())
        return menu

    def _scene_action(self, menu, scene, active, matches, why, changes, fold=None):
        # Each scene says what choosing it would change now, not the whole setup.
        checked = scene.name == active and matches
        action = self._scene_row(menu, scene.name, shortcut(scene.slot), changes, not why,
                                 lambda _=False, n=scene.name: self.recall_scene(n), checked=checked,
                                 fold=fold)
        action.setCheckable(True)
        action.setChecked(checked)
        return action

    def _scene_row(self, menu, name, keys, changes, enabled, run, checked=False, fold=None):
        """A two-line row of the 장면 menu (shell.SceneRow): its action keeps the one-line
        words (name and key) for a screen reader. Its line leads with the change that matters
        most (my voice to the virtual mic's listeners, a part left out: the yellow ones lead)
        and counts the rest (외 2개); the whole list is its tooltip and description. fold:
        changed by hand since a scene, (going back's changes, the changes every scene makes):
        a scene that would do just what going back does says so, and a change every scene
        makes never leads a scene's line (going back names it)."""
        action = QWidgetAction(menu)
        action.setText(name + (f"\t{keys}" if keys else ""))
        line, more = scene_line(changes, fold)
        row = SceneRow(menu, action, name, keys, line, checked, more=more)
        action.setDefaultWidget(row)
        action.setEnabled(enabled)
        lines = [words for words, _ in changes]
        tip = ("\n".join(["고르면 바뀌는 것", *lines]) if lines
               else "지금과 같아 바뀌는 것이 없습니다")
        action.setToolTip(tip)
        row.setAccessibleName(name)
        row.setAccessibleDescription(tip)
        action.triggered.connect(run)
        menu.addAction(action)
        return action

    def scene_key(self, slot):
        """Ctrl+Shift+1..4: recall the scene in that slot (not behind an open sheet). A key
        is easily mistyped while multitasking, so a recall that changed anything says so and offers
        되돌리기 beside its notice for UNDO_MS, with the keyboard on it: Space or Enter takes
        it back without the mouse. Then the keyboard goes back where it was."""
        if self.root.grab_current() is not None:
            return
        book = self.scenes
        prior, focus = book.undo, QApplication.focusWidget()
        keyed = focus is not None and key_focus(focus)
        if focus is self.scene_undo:  # a key again while 되돌리기 is offered: where it came from
            focus, keyed = self.scene_undo_from or (self.scene_button, True)
        text = self._loaded(lambda: book.recall_slot(self, slot))
        if book.undo is None or book.undo is prior:
            return  # nothing changed (or refused, or an empty slot): the notice says it
        name = book.undo.name
        self.offer_scene_undo(text or Notice(f"‘{name}’{obj(name)} 불러왔습니다.", "장면을 불러왔습니다."),
                              kind="recall",
                              tone="amber" if text else "quiet", focus=(focus, keyed))

    def recall_scene(self, name):
        self._loaded(lambda: self.scenes.recall(self, name))

    def take_back_scene(self, say_done=False):
        """불러오기 전으로 되돌리기: the setup from before the last recall, through the same
        clicks (a device gone since is left out, and the notice says so). say_done: say it
        also when all of it went back (되돌리기 beside the notice, pressed perhaps without
        looking)."""
        name = self.scenes.undo.name if self.scenes.undo else ""
        text = self._loaded(lambda: self.scenes.take_back(self))
        if say_done and name and not text:
            self.say(Notice(f"‘{name}’ 불러오기를 되돌렸습니다.", "불러오기를 되돌렸습니다."))

    def _loaded(self, load):
        """Run a load (a recall, a take-back) and show what it did: its notice, and on 소리
        길 the marks of what it changed. A load ends a keyboard recall's 되돌리기 (it would
        no longer take back what its notice names). Returns the load's sentence."""
        if self.scene_undo_kind == "recall":
            self.clear_scene_undo()
        before, seen = capture(self), self.shown()
        text = load()
        self.left_switch(before, capture(self))
        self.say(text, tone="amber")
        self.render()
        self.mark_scene(before, capture(self), seen)
        return text

    def left_switch(self, before, after):
        """A load that placed my voice's device or 앱 소리 출력 ends 튠 → 기본 출력's switch:
        my voice is where the scene puts it, with no way back to draw (the map would keep
        the old device as the switch's home when the new default is my device)."""
        if (before.local, before.app_output) != (after.local, after.app_output):
            self.voice_home, self.voice_home_undo = "", ""

    def finish_scene(self):
        """A scene loaded with a device missing, once that device is back: the rest of it,
        loaded by itself (SceneBook.finish), with a notice and the board's marks."""
        seen = self.shown()
        done = self.scenes.finish(self)
        if done is None:
            return False
        self.left_switch(done.before, done.after)
        self.say(done.text, tone="quiet")
        self.render()
        self.mark_scene(done.before, done.after, seen)
        return True

    def shown(self):
        """What 소리 길 shows of each part a load can change, as the marks' (widget, region)
        -> (what it names, whether its switch is on): the 마이크 popup and 내 목소리's switch,
        the 가상 마이크 and Chrome 공유 switches (each on only for what really runs), each
        듣는 장치 row's device and 목소리 switch (a row with no switch, such as 출력 장치
        없음, is never on), 앱 소리 출력's popup (on while it names a device: Windows always
        plays to its default) and 녹화 소리's picks. Read from the widgets, so off 소리 길 it is
        the board as last drawn."""
        rows = self.output_card.rows

        def row(index, switch):
            on = switch.isChecked() and not rows[index].switch.isHidden()
            return rows[index].name.full(), on

        return {(self.voice_card, None): (self.mic.get(), self.voice.isChecked()),
                (self.virtual_card, None): ("", self.virtual.isChecked()),
                (self.chrome_card, None): ("", self.share.isChecked()),
                (self.output_card, 0): row(0, self.local),
                (self.output_card, 1): row(1, self.branch),
                (self.windows_card, None): (self.default_output.get(),
                                            bool(self.default_output.get())),
                (self.summary, 2): (tuple(self.record_picks()), False)}

    # The colour a part's mark takes when its line turned on (white, None, when it went off).
    MARK_COLORS = {"voice": VOICE, "virtual": VIRTUAL, "chrome": VIRTUAL, "lane0": VOICE,
                   "lane1": VOICE, "windows": CHROME, "record": None}

    def scene_marks(self, before, after, seen, now):
        """(widget, region) -> colour for what a load changed, where 소리 길 shows it: the
        card or device row whose switch, popup or line it flipped, in the colour of the line
        that turned on (None, white, for one that turned off), and the summary band's 녹화
        part for 녹화 소리's picks. before and after are the setups the load went between;
        seen and now are the board as shown before it and after its render (shown()). A part
        is marked only where the load set out to change it and its card shows the change: a
        part it could not apply (the share with no virtual mic, my voice with no device to
        play it) keeps its look and gets no mark; the notice names it."""
        if before == after:
            return {}
        sends = [s.voice in ("cable", "both") for s in (before, after)]
        hears = [s.voice in ("local", "both") for s in (before, after)]
        tried = {
            (self.voice_card, None): ("voice", before.mic != after.mic
                                      or (before.voice == "off") != (after.voice == "off")),
            (self.virtual_card, None): ("virtual", sends[0] != sends[1]),
            (self.chrome_card, None): ("chrome", before.share != after.share),
            (self.output_card, 0): ("lane0", hears[0] != hears[1] or before.local != after.local),
            (self.output_card, 1): ("lane1", before.mirror != after.mirror),
            (self.windows_card, None): ("windows", before.app_output != after.app_output),
            (self.summary, 2): ("record", before.record != after.record),
        }
        marks = {}
        for target, (part, changed) in tried.items():
            if changed and seen.get(target) != now.get(target):
                on = now[target][1]
                marks[target] = self.MARK_COLORS[part] if on else None
        return marks

    def mark_scene(self, before, after, seen):
        """Mark on 소리 길 what a load changed, from what its cards show once drawn; loaded on
        another page, the board is drawn and marked when 소리 길 shows within MARKS_WAIT_S
        (then the board just shows the setup)."""
        if before == after:
            return
        if self.on_page(self.home):
            self.pending_marks = None
            marks = self.scene_marks(before, after, seen, self.shown())
            if marks:
                self.marks.play(marks)
        else:
            self.pending_marks = (lambda: self.scene_marks(before, after, seen, self.shown()),
                                  time.monotonic())

    def _play_pending_marks(self):
        """Called once 소리 길 has rendered: the marks of a load done on another page."""
        pending, self.pending_marks = self.pending_marks, None
        if pending and time.monotonic() - pending[1] <= MARKS_WAIT_S:
            marks = pending[0]()
            if marks:
                self.marks.play(marks)

    def say(self, text, tone="quiet"):
        """One sentence beside the toolbar's controls for NOTE_MS ("" clears it now). While
        되돌리기 is on offer, its notice keeps the line until the offer ends; another notice
        ends the offer (its words would no longer say what 되돌리기 undoes)."""
        if text and self.scene_undo_id is not None:
            self.clear_scene_undo(keep_note=True)
        elif not text and self.scene_undo_id is not None:
            return
        if self.note_id is not None:
            self.root.after_cancel(self.note_id)
            self.note_id = None
        self.toolbar.say(text, tone if text else "quiet")
        if text:
            self.note_id = self.root.after(NOTE_MS, lambda: self.say(""))

    def offer_scene_undo(self, text, note="", kind="removed", tone=None, focus=None):
        """Its notice and 되돌리기 beside it for UNDO_MS, as 모두 중지 offers 다시 켜기:
        after a 삭제 or a 덮어쓰기, done at once (kind "removed"), or after a scene recalled
        from the keyboard (kind "recall", focus: (the widget the keyboard was on, whether it
        had the ring)). A 삭제 or 덮어쓰기 chosen from the keyboard, and every keyboard
        recall, put the keyboard on 되돌리기, so Space or Enter takes it back."""
        keyed = focus is not None or key_focus(self.scene_button)
        self.say("")
        self.clear_scene_undo()
        if self.note_id is not None:
            self.root.after_cancel(self.note_id)
            self.note_id = None
        if tone is None:
            tone = "amber" if note else "quiet"
        # With a note (the file could not be written) the note is the point when both do
        # not fit; without one, the sentence's own short forms.
        self.toolbar.say(Notice(f"{text} {note}".strip(), *(getattr(note, "brief", ()) if note
                                                            else getattr(text, "brief", ()))), tone)
        back = ("불러오기 전 설정으로 돌아갑니다" if kind == "recall"
                else "되돌리면 장면이 그대로 돌아옵니다")
        self.scene_undo.setToolTip(f"{text.rstrip('.')}. {back}")
        self.scene_undo.setAccessibleDescription(text)
        self.scene_undo.show()
        self.scene_undo_kind, self.scene_undo_from = kind, focus
        self.scene_undo_id = self.root.after(UNDO_MS, self.clear_scene_undo)
        if keyed:
            self.scene_undo.setFocus(Qt.FocusReason.TabFocusReason)

    def clear_scene_undo(self, keep_note=False):
        if self.scene_undo_id is None:
            return
        self.root.after_cancel(self.scene_undo_id)
        self.scene_undo_id = None
        kind, came_from = self.scene_undo_kind, self.scene_undo_from
        self.scene_undo_kind, self.scene_undo_from = "", None
        if kind == "removed":
            self.scenes.removed = None
        # A recall keeps the menu's 불러오기 전으로 되돌리기 (SceneBook.undo) until a change.
        focused = self.scene_undo.hasFocus()
        self.scene_undo.hide()
        if focused:
            self._focus_back(came_from)
        if not keep_note:
            self.toolbar.say("", "quiet")

    def _focus_back(self, came_from):
        """The keyboard leaves 되돌리기: to 장면 after a 삭제 or 덮어쓰기, back where it was
        after a keyboard recall (with the ring only if it had it), or nowhere."""
        if came_from is None:
            self.scene_button.setFocus(Qt.FocusReason.TabFocusReason)
            return
        widget, keyed = came_from
        try:
            here = widget is not None and widget.isVisible() and widget.isEnabled()
        except RuntimeError:  # gone with its page
            here = False
        if here:
            widget.setFocus(Qt.FocusReason.TabFocusReason if keyed else Qt.FocusReason.OtherFocusReason)
        else:
            self.scene_undo.clearFocus()

    def undo_scene(self):
        """되돌리기 beside the notice: a keyboard recall taken back (the menu's 불러오기 전으로
        되돌리기), or the scene deleted or overwritten put back."""
        if self.scene_undo_kind == "recall":
            self.clear_scene_undo()
            self.take_back_scene(say_done=True)
            return
        self.restore_scene()

    def restore_scene(self):
        """되돌리기: the scene deleted or overwritten just now, exactly as it was."""
        removed = self.scenes.removed
        if removed is None:
            self.clear_scene_undo()
            return
        note = self.scenes.restore()
        self.clear_scene_undo()
        verb = "삭제" if removed.kind == "delete" else "덮어쓰기"
        self.say(note or Notice(f"‘{removed.scene.name}’ {verb}를 되돌렸습니다.", f"장면 {verb}를 되돌렸습니다."),
                 tone="amber" if note else "quiet")
        self.render()

    def save_scene(self):
        """현재 상태를 장면으로 저장…: a name for what the app is in now."""
        setup = capture(self)
        return self.name_sheet("장면 저장", "현재 상태를 장면으로 저장", "", "저장", "",
                               lambda name: self.scenes.add(name, setup), setup)

    def overwrite_scene(self, name):
        """덮어쓰기, at once: the scene takes the setup now; 되돌리기 puts the old one back."""
        note = self.scenes.overwrite(name, capture(self))
        self.offer_scene_undo(Notice(f"‘{name}’{obj(name)} 현재 상태로 덮어썼습니다.",
                                     f"‘{name}’{obj(name)} 덮어썼습니다.", "장면을 덮어썼습니다."), note)
        self.render()

    def rename_scene(self, name):
        return self.name_sheet("장면 이름 바꾸기", f"‘{name}’의 새 이름", name, "이름 바꾸기", name,
                               lambda new: self.scenes.rename(name, new))

    def delete_scene(self, name):
        """삭제, at once: its slot stays empty (no other scene changes number); 되돌리기
        puts it back as it was."""
        note = self.scenes.delete(name)
        self.offer_scene_undo(Notice(f"‘{name}’{obj(name)} 삭제했습니다.", "장면을 삭제했습니다."), note)
        self.render()

    def order_scenes(self):
        """단축키 바꾸기…: the four slots (Ctrl+Shift+1 to 4) and the scenes with no number.
        The keys stay on their rows and the scenes move between them (drag, or 위로 옮기기 and
        아래로 옮기기, or Alt+Up and Alt+Down); 완료 keeps the new slots."""
        book = self.scenes
        sheet = Sheet(self.root, "장면 단축키", "장면 단축키", SCENE_ORDER_NOTE)
        slots = [s.name if s else None for s in book.slots()]
        rest = [s.name for s in book.scenes if not s.slot]
        rows = sheet.list = SceneSlots(slots, rest, book.active)
        sheet.box.addWidget(rows)
        sheet.box.addSpacing(10)
        line = QHBoxLayout()
        line.setSpacing(8)
        up = sheet.up_button = pill("위로 옮기기", lambda: rows.move(-1), role="paper")
        down = sheet.down_button = pill("아래로 옮기기", lambda: rows.move(1), role="paper")
        for button in (up, down):
            line.addWidget(button)
        line.addStretch(1)
        sheet.box.addLayout(line)

        def ends():
            up.setEnabled(rows.can_move(-1))
            down.setEnabled(rows.can_move(1))

        rows.changed.connect(ends)
        ends()

        def accept():
            sheet.accept()
            if rows.arrangement() != (slots, rest):
                self.say(book.arrange(*rows.arrangement()), tone="amber")
                self.render()

        _cancel, done = sheet.buttons(("취소", sheet.reject, False), ("완료", accept, True))
        sheet.done_button = done
        rows.setFocus()
        sheet.open() if os.environ.get("QT_QPA_PLATFORM") == "offscreen" else sheet.exec()
        return sheet

    def name_sheet(self, title, heading, name, verb, keep, store, setup=None):
        """A sheet asking for a scene's name: the field (at most MAX_NAME characters), under
        it what keeps the name from being used, and (saving) what the scene will hold.
        store(name) runs on the default button and returns a note for the toolbar."""
        sheet = Sheet(self.root, title, heading, SCENE_NOTE if setup else
                      "이름은 메뉴와 툴바에 그대로 보입니다.")
        if setup is not None:
            grid = QGridLayout()
            grid.setHorizontalSpacing(16)
            grid.setVerticalSpacing(6)
            # Where the new scene lands: the first empty slot, or no number when all four
            # are taken.
            keys = shortcut(self.scenes.free_slot())
            place = ("단축키", keys or f"없음 (네 번호가 모두 쓰이고 있습니다. "
                                      f"{SCENE_ORDER.rstrip('…')}에서 바꿀 수 있습니다)")
            for line, (part, words) in enumerate([*describe(setup, self.device_name), place]):
                grid.addWidget(label(part, tone="quiet"), line, 0, Qt.AlignmentFlag.AlignTop)
                value = label(words, tone="quiet" if part == "단축키" and not keys else None)
                value.setWordWrap(True)
                grid.addWidget(value, line, 1, Qt.AlignmentFlag.AlignTop)
            grid.setColumnStretch(1, 1)
            sheet.box.addLayout(grid)
            sheet.box.addSpacing(18)
        field = sheet.field = QLineEdit(name)
        field.setMaxLength(MAX_NAME)
        field.setPlaceholderText("예: 합창, 커버 녹음")
        field.setAccessibleName("장면 이름")
        sheet.box.addWidget(field)
        sheet.box.addSpacing(6)
        # One line kept for the reason, so the buttons never move when it comes and goes.
        problem = sheet.problem = label("", kind="small", tone="amber")
        problem.setFixedHeight(problem.fontMetrics().lineSpacing() + 2)
        sheet.box.addWidget(problem)

        def check():
            why = name_problem(field.text(), self.scenes.names(), keep)
            # An empty field is not an error yet: only the button waits for a name.
            problem.setText("" if not field.text().strip() else why)
            done.setEnabled(not why)
            set_why(done, why)
            return not why

        def accept():
            if not check():
                return
            sheet.accept()
            self.say(store(field.text()), tone="amber")
            self.render()

        _cancel, done = sheet.buttons(("취소", sheet.reject, False), (verb, accept, True))
        sheet.done_button = done
        field.textChanged.connect(check)
        field.returnPressed.connect(accept)
        check()
        field.selectAll()
        field.setFocus()
        sheet.open() if os.environ.get("QT_QPA_PLATFORM") == "offscreen" else sheet.exec()
        return sheet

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
        """The Chrome share switch (also 다시 켜기 and a scene's recall). Turning it on takes
        the DLL's one loopback, so 키 찾기 stops listening first, as for a take; the toolbar
        says so, since the analysis may be running on a page that is not shown."""
        if self.stereo.active:
            self.stereo.stop()
        elif self.app.state == "idle" and self.cable is not None and self.app.native_audio:
            if self.release_loopback():
                self.say(KEYFIND_STOPPED, tone="amber")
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
        if self.mics is not None and self.on_page(self.home):
            self.mics.poll(self._mic_keys(self.host.state if self.host else {}))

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
            if self.cable is None or self.cable_wait:
                self.find_cable()  # VB-CABLE installed while the app runs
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
            self._status(say("Windows 장치를 읽지 못했습니다. 연결을 확인하세요"), "red")
        finally:
            if not self.closed:
                self.tick_id = self.root.after(120, self.tick)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.root.after_cancel(self.tick_id)
        self.badge.close()
        if self.keyfind is not None:
            self.keyfind.close()
        self.stop_preview(restore=False)
        self.stereo.stop()
        if self.host:
            self.host.close()
        if self.mics is not None:
            self.mics.close()
        if self.endpoints:
            self.endpoints.close()

    # --- every tick ----------------------------------------------------------------------------
    def render(self):
        if self.scenes.partial is not None and not self.finishing:
            # A device a scene's load left out is back: the rest of the scene first (it
            # renders what it did).
            self.finishing = True
            try:
                if self.finish_scene():
                    return
            finally:
                self.finishing = False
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
        self._show_finding()
        self._status(status, tone, *status_ring(app.state == "recording", bool(sent), live,
                                                bool(opened.preview), peak),
                     more_tone="red" if app.state == "recording" else "")
        name, matches = self.scenes.state(self)
        scene = self.scenes.scene(name) if name else None
        self.scene_button.show_scene(name, not matches, self.scenes.missing(self),
                                     self.scenes.drift(self, self.device_name),
                                     self.scenes.returned(self), WAIT.get(app.state, ""),
                                     shortcut(scene.slot) if scene else "")
        # A change by hand ends 불러오기 전으로 되돌리기, in the menu and beside the notice.
        if not self.scenes.undoable(self) and self.scene_undo_kind == "recall":
            self.clear_scene_undo()
        if self.cable_back and snapshot.available and enabled and v.cable_index is not None:
            self.cable_found()
        busy = app.monitor_on or self.stereo.active or self.preview.active
        if busy and self.undo:
            self.clear_undo()  # something is on again: 다시 켜기 would no longer mean "as before"
        stop_look(self.stop_button, busy=busy, undo=bool(self.undo))
        if self.video and self.on_page(self.video.frame):
            self.video.update(snapshot)
        if self.keyfind and self.on_page(self.keyfind.frame) and self.keyfind.state != "listening":
            self.keyfind.update()  # a take starting or ending opens or shuts 분석 시작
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
        self.toolbar.show_status(text, tone, role, fraction, getattr(self.sidebar, "aside", ""))
        # The same ring on the taskbar button, for a glance from another window (qtui.taskbar).
        sentence = text.partition("\n")[0]
        if more_tone == "red":  # recording: its timer stays off the badge's words
            sentence = f"녹음 중, {sentence}"
        self.badge.show(role, sentence)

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
            hint = say("녹음 중입니다. 녹음실에서 저장하거나 Ctrl+S를 누르세요.")
        elif causes:
            _cause, hint, hint_tone = causes[0]
        elif sent or app.dual or app.is_cable(v.monitor_output.get()):
            # An app already holds the virtual mic: no instruction left, only what is so.
            who = listeners_name(self.paths.receivers)
            hint = (f"{who}{subject(who)} 가상 마이크를 듣고 있습니다." if who
                    else "앱 마이크에서 받는 앱의 마이크를 가상 마이크로 고르세요."
                    if getattr(self, "mics", None) is not None
                    else say("받는 앱의 입력을 CABLE Output으로 고르세요.")) + (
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
        # Where Chrome plays is the Chrome card's own line ("… 에서 재생 중"), so the warning
        # line does not repeat it: it speaks only to warn or to say what to do.
        if self.paths.direct:
            explain = "Chrome이 가상 마이크로 직접 재생 중입니다. 공유를 꺼도 소리가 들어갈 수 있습니다."
        if opened.preview:
            explain = say("CABLE Output을 그대로 듣는 중입니다. Chrome 원래 소리도 함께 들릴 수 있습니다.")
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
        app_mics = self._mic_apps(state)
        self.diagram.draw(
            mic=device_title(mic_row) if mic_row else mic, local=local_name,
            voice_on=snapshot.audible, virtual=opened.voice, stereo_on=snapshot.music,
            voice_peak=v.level if live else 0, chrome_peak=self.stereo.peak,
            cable_peak=snapshot.sink.level if snapshot.sink else None, cable_available=available, effect=effect,
            input_db=app.monitor.input_db() if live else None, virtual_db=levels.get("Cable"),
            local_peak=local_device.level if local_device else 0, paths=self.paths, local_db=levels.get("Local"),
            dual=bool(opened.local and opened.voice),
            local_muted=bool(local_device and local_device.muted), cable_muted=snapshot.cable_muted,
            peak_db=app.monitor.peak_db() if live else None, mic_open=live,
            missing_mic=missing_mic, missing_output=missing_output and not local_name,
            preview=bool(opened.preview), tuned=bool(app.autotune_on and PRESETS[app.autotune_version].strength), default_output=default,
            devices=devices, partner=self.partner, apps=others, mics=app_mics,
            mirror=opened.mirror, switch_only=bool(opened.voice or opened.chrome or app.monitor.native is None),
            voice_target=default if default_monitor_target(default, app.outputs) else "",
            local_switch=local_name == (opened.local or selected), home=self.voice_home)
        apps = self._apps(state)
        self._render_cards(snapshot, apps, missing_output, live)
        self._render_apps(others)
        self._render_mics(app_mics)
        self._render_summary(snapshot, apps)
        self._render_hush(causes)
        self.stations.set_rows(rows)
        if self.device_hint.isHidden() == bool(rows):
            self.device_hint.setVisible(bool(rows))
        if self.devices_note.isHidden() == (not rows):
            self.devices_note.setVisible(not rows)

    def _render_hush(self, causes):
        """While a missing device leads the warning line (no mic, or no output at all), what
        waits on it dims into the ground: the cards downstream of it, their off connectors
        and the summary parts they feed. The yellow line and the card that holds 새로고침 stay
        lit, so the eye goes straight to the fix; a sound that really runs stays lit too.
        With no output at all every card waits: nothing can be heard or sent anywhere."""
        lead = lead_cause(self.app, causes)
        said = {cause: words for cause, words, _tone in causes}
        nowhere = lead in ("mic", "output") and said.get("output") == NO_OUTPUT
        board = self.diagram
        quiet = set(board.cards) if nowhere else {"tune", "virtual"} if lead == "mic" else set()
        if self.voice_card.side.currentWidget() is self.mic_fix:
            quiet.discard("voice")
        if getattr(self, "output_gone", False):
            quiet.discard("outputs")
        quiet -= {"outputs" if end.startswith("lane") else end
                  for seg in board.segments if seg.on for end in (seg.src, seg.dst)}
        board.hush(quiet)
        parts = {1, 2} if nowhere else set()
        if "virtual" in quiet:
            parts.add(0)
        self.summary.hush(parts)
        self.key_hush.hold(nowhere)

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
        # Tuning, the caption names what the ring measures (the popup above already names the
        # preset); otherwise it says why nothing is tuned (꺼짐, 원음 통과 or 대기).
        self.tune_card.level.set_reading(app.monitor.output_db() if live else None,
                                         "출력 레벨" if spot.on else spot.detail, VOICE, live)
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
        # Missing, the status line says VB-CABLE is not there and the way out, the whole
        # warning sentence on hover; the title keeps the card's name.
        line = self.cable_line() if spot.missing else spot.note
        self.listeners.configure(text=line, tip=NO_CABLE if line == CABLE_MISSING else "")
        polish_tone(self.listeners, "" if spot.live else "quiet")
        known = self.paths.receivers is not None and not spot.missing
        if self.listeners_button.isHidden() == known:
            self.listeners_button.setVisible(known)
        # Sending with no reading of CABLE Input: say so, never an empty dash or a made-up level.
        self.virtual_card.level.set_reading(spot.db, spot.detail, spot.color or VIRTUAL, spot.on,
                                            unread=UNREAD if spot.on else "")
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
            if index:
                card.show_rule(index, bool(spot and (spot.title or spot.detail)))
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
        gone = self.output_gone = board.spots["lane0"].missing and not lanes and not mic_fix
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
        # No output at all: the row is a placeholder (출력 장치 없음), with no switch to offer.
        card.rows[0].show_switch(bool(lanes))
        self._feedback(0, self.local, snapshot)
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
        self._feedback(1, self.branch, snapshot)
        more = [self.device_name(n) for n, d in snapshot.devices.items()
                if d.sounding and n not in lanes and not is_cable(n)]
        card.show_more(more)

    def _feedback(self, index, switch, snapshot):
        """A device Windows reports as speakers: my voice there can reach the mic and howl.
        Its row says so in yellow as the 목소리 switch is about to be pressed (OutputRow), and
        the switch's description says it to a screen reader. Any other device (earphones,
        a monitor, a line out Windows cannot see past) says nothing."""
        lanes = self.diagram.lanes
        name = lanes[index] if index < len(lanes) else ""
        device = snapshot.devices.get(name) if name else None
        risky = device is not None and device.listener == LISTENERS[SPEAKERS]
        self.output_card.rows[index].show_risk(FEEDBACK if risky else "",
                                                FEEDBACK_WHY if risky else "")
        if switch.isEnabled():  # off for a reason, the description is that reason (set_why)
            said = FEEDBACK_WHY if risky and not switch.isChecked() else ""
            if switch.accessibleDescription() != said:
                switch.setAccessibleDescription(said)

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
        screen recording each get, from the readings the cards show."""
        app, board = self.app, self.diagram
        muted = snapshot.cable_muted
        preset = PRESETS.get(app.autotune_version)
        # The preset by its name only (스냅): its VER code is the preset popup's and the
        # tooltips', not the glance sentence's.
        tune = (preset.name
                if app.autotune_on and preset and preset.strength and snapshot.voice else "")
        part = send_part(self.paths.receivers, snapshot.available, muted, snapshot.voice,
                         snapshot.music, self.paths.direct, tune)
        self.summary.show_part(0, part.title, part.main, part.detail, part.voice, part.chrome,
                               listener=part.listener, brief=part.brief)

        # Every device my voice (or the final listen) is heard on, the one that sounds first;
        # with neither on any, the first row's device.
        def heard(index, sources=("tune", "virtual")):
            return any(s.on and s.src in sources and s.dst == f"lane{index}"
                       for s in board.segments)

        rows = [i for i, lane in enumerate(board.lanes) if lane and heard(i)]
        if not rows and board.lanes:
            rows = [0]

        def sounding(index):
            device = snapshot.devices.get(board.lanes[index])
            return bool(device and device.sounding)

        # Each device by what it really plays: my voice and the final listen by their lit
        # lines to it, the apps by the device they play on (summary band: real paths only).
        listen = board.segment("preview")
        listening = bool(listen and listen.on)

        def hears(index):
            lane = board.lanes[index]
            here = []
            for _, name, where, _ in apps:
                if lane in where and name not in here:
                    here.append(name)
            if not here and any(s.on and s.key == f"win{index}" for s in board.segments):
                here = ["다른 앱 소리"]
            # The final listen plays where its line lands (or, with no line lit, the device
            # the part names, as before).
            fed = heard(index)
            return Heard(board.spots[f"lane{index}"].title, heard(index, ("tune",)), tuple(here),
                         listening and (heard(index, ("virtual",)) or not fed))

        heard_on = [hears(i) for i in rows]
        # The device the apps play on leads (its title), then the one that sounds.
        order = sorted(range(len(rows)), key=lambda k: (not heard_on[k].apps,
                                                       not sounding(rows[k])))
        heard_on = [heard_on[k] for k in order]
        devices = [snapshot.devices.get(board.lanes[rows[k]]) for k in order]
        part = listen_part(heard_on, muted=bool(devices) and all(d and d.muted for d in devices),
                           receivers=self.paths.receivers)
        self.summary.show_part(1, part.title, part.main, part.detail, part.voice, part.chrome,
                               listener=part.listener, brief=part.brief)

        mode, mic, chat = (keys.index(key) for keys, key in zip(RECORD_KEYS, self.record_picks(),
                                                                strict=True))
        voice = snapshot.voice and not muted
        chrome = snapshot.music and not muted
        pick = ("off", "cable", "raw")[max(0, mic)]
        rows = record_rows(mode == 1, pick, voice, chrome,
                           ("unknown", "same", "separate", "browser")[max(0, chat)],
                           snapshot.local, mode == 2, self.capture)
        audio = ("선택한 앱만", "모두", "없음")[max(0, mode)]
        source = ("꺼짐", "가상 마이크", "실제 마이크")[max(0, mic)]
        part = record_part(rows, audio, source, "" if mode == 2 else capture_off(self.capture, pick))
        self.summary.show_part(2, part.title, part.main, part.detail, part.voice, part.chrome,
                               part.tone, listener=part.listener, brief=part.brief)


def scene_line(changes, fold=None):
    """A 장면 menu row's line, as (the changes it shows, how many more it counts): the one
    that matters most, then 외 N개. changes: (words, risky), the riskiest first. fold: in a
    menu changed by hand, (going back's changes, the words every scene would change): a
    scene that does just what going back does reads 돌아가기와 같음, and its line leads with
    a change of its own before one every scene makes."""
    if not changes:
        return [], 0
    if fold is not None:
        back, every = fold
        if sorted(changes) == sorted(back):
            return [(SAME_AS_BACK, False)], 0
        own = [c for c in changes if c[1] or c[0] not in every]
        if own:
            return [own[0]], len(changes) - 1
    return [changes[0]], len(changes) - 1


SAME_AS_BACK = "돌아가기와 같음"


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
        causes.append(("cable_muted", say("Windows에서 CABLE Output의 음소거와 입력 음량을 확인하세요."), "red"))
    if host and host.state.get("Error") and not host.worker.is_alive():
        causes.append(("host", host.state["Error"], "red"))
    if not sent and not any(not app.is_cable(name) for _, name in app.outputs):
        # No output at all reads as the studio says it; only CABLE Input (a virtual mic's
        # input, never a place to listen) leaves no earphones or speakers.
        causes.append(("output", NO_EARPHONES if app.outputs else NO_OUTPUT, "amber"))
    if app.native_audio and desk.endpoints is not None and not snapshot.available:
        causes.append(("cable", desk.cable_sentence(), "amber"))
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
