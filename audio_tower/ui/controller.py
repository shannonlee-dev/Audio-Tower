"""Coordinate signal routing, live monitoring, recording and take playback."""

from __future__ import annotations

from ..words import say
import functools
import queue
import tempfile
import threading
import time
from pathlib import Path

from .. import tune
from ..bootstrap import select_platform
from ..config import SONG, Mode, load_mix, load_settings, save_mix, save_settings
from ..core.monitor import Monitor
from ..core.recorder import Recorder, RecordingResult
from ..core.takes import companions
from ..qtui.song import DRY_TITLE, LISTEN_OFF, PRESET_KEYS, VERSION_SHORTCUTS, SongView
from ..tune.presets import DRY, PRESETS, mix_state, version_label, with_mix
from .routing import (
    BUSY,
    NO_MIC,
    NO_OUTPUT,
    NO_TUNE_OUTPUT,
    RECORD_BUSY,
    RECORD_SHARING,
    STOP_PARTS,
)

# Input-clipping warning on the status line (it covers the status for CLIP_HOLD seconds).
CLIP_WARNING = "입력이 너무 큽니다. 오인페 GAIN을 낮추세요"
CLIP_THRESHOLD = 0.891  # -1 dBFS
CLIP_HOLD = 3.0  # seconds the warning stays up

# The F1 sheet in the console: a few lines on reading the app, then the keys.
HELP_TITLE = "도움말과 단축키"
# The F1 sheet's 이럴 때 rows: a moment in the owner's words, what to check there (the card
# or line by its name on screen) and the view a click opens (Console.show_<view>).
# The last part names what the row's words point at (Console.land): it is marked there.
HELP_GUIDES = [
    ("통화 상대가 제 목소리를 못 들어요",
     say("가상 마이크 카드의 보내기를 켜고, 아래 요약 첫 칸에 내 목소리가 있는지 보세요. "
     "통화 앱의 입력 장치를 CABLE Output으로 설정하세요."), "소리 길", "map", "virtual"),
    ("이어폰에서 내 목소리가 안 들려요",
     "듣는 장치 카드에서 그 장치 줄의 목소리를 켜세요. 줄이 없으면 장치 추가로 고르세요.",
     "소리 길", "map", "outputs"),
    ("녹화에 상대방 목소리가 안 담겨요",
     "상대방 목소리 출처를 통화하는 방식대로 고르고, 영상에 들어갈 소리의 상대방 목소리 줄을 보세요.",
     "녹화 소리", "video", "team"),
    ("반주 키를 모르겠어요",
     "분석 시작을 누르고 Chrome에서 반주를 재생하세요. 띠링 소리가 나면 찾은 키가 녹음실 비트 키에 들어가 있습니다.",
     "키 찾기", "keyfind", "start"),
]
HELP_ROWS = [
    ("소리 길", "왼쪽에서 난 소리가 가운데를 거쳐 오른쪽에서 들립니다. 점선은 꺼진 길입니다."),
    ("키 찾기", "Chrome 반주를 키가 확실해질 때까지 듣고 찾아 녹음실 비트 키에 넣습니다. 찾는 동안은 크로매틱입니다."),
    ("장면", "툴바의 장면 메뉴에서 장치와 송출 설정을 저장하고 불러옵니다. 튠은 바뀌지 않습니다."),
    ("녹음 파일", say("녹음실의 저장 위치에 남습니다. Ctrl+O로 그 폴더를 엽니다.")),
]


def preset_rows():
    """The F1 sheet's tune keys: Alt+digit by the 튠 grid's rows (a button's place is its
    key), the first keys once in one quiet line (still working, in the same order), then
    원음's Ctrl+I. Names only: the VER codes stay in the buttons' tooltips."""
    per_row = 4  # the 튠 grid's columns (SongView)
    keys = list(PRESET_KEYS.items())
    rows = []
    for start in range(0, len(keys), per_row):
        part = keys[start:start + per_row]
        first, last = part[0][0], part[-1][0].removeprefix("Alt+")
        names = " / ".join(PRESETS[version].name for _key, version in part)
        rows.append((first if len(part) == 1 else f"{first}~{last}", f"{names} 켜기/끄기"))
    letters = ", ".join(key.upper() for key, version in VERSION_SHORTCUTS.items() if version != DRY)
    rows.append(("", f"예전 키 Ctrl+{letters}도 같은 순서로 됩니다"))
    dry = next(key for key, version in VERSION_SHORTCUTS.items() if version == DRY)
    rows.append((f"Ctrl+{dry.upper()}", f"{DRY_TITLE} 켜기/끄기"))
    return rows


class KeyGroup(list):
    """One group of the F1 sheet's keys, (key, action) pairs, under a short section label."""

    def __init__(self, title, keys=()):
        super().__init__(keys)
        self.title = title


def said(group):
    """A group with its keys as this platform's keyboard names them (audio_tower.words)."""
    return KeyGroup(group.title, [(say(key), say(action)) for key, action in group])


class RecorderApp:
    def __init__(self, root, audio, mode: Mode | None = None, view=SongView, *, platform=None):
        self.platform = platform or select_platform()
        self.desktop = self.platform.desktop
        self.device_policy = self.platform.devices
        services = self.platform.console
        open_console = mode is None and services is not None
        mode = mode or SONG
        self.console = None
        self.root = root
        self.audio = audio
        self.mode = mode
        self.recorder = Recorder(audio)
        self.config = self.desktop.settings_file(mode.settings_name)
        saved, warning = load_settings(self.config)
        self.folder = saved if saved is not None else self.desktop.desktop_folder() / mode.folder_name
        self.state = "idle"
        self.started = None
        self.clip_until = 0.0  # monotonic time the clipping warning ends (0 = not shown)
        self.clip_restore = ""  # the status the warning covers, put back when it ends
        self.last_file = None
        self.playable = False
        self.close_mode = None
        self.device_events = queue.Queue()
        self.devices = []
        self.outputs = []
        self.local_output = None
        self.dual = False
        self.monitor = None
        # Whether the 튠 엔진 (ta_tune.dll) loaded: the one state every screen's 튠 엔진 message
        # reads (the studio's tune note, the map's hint, the dock and the recording preview).
        self.autotune_ready = mode is SONG and tune.available()
        # The DLL's monitor and MR capture need the real sound card, not a test double.
        self.native_audio = (services is not None and self.autotune_ready
                             and getattr(audio, "__name__", "") == "sounddevice")
        if mode is SONG:
            self.monitor = Monitor(audio, services.native_monitor() if self.native_audio else None,
                                   devices=self.device_policy, dsp=tune,
                                   capture=services.capture if services else None)
        self.recording_via_monitor = False
        self.monitor_on = False
        self.loopback_ok = True  # MR capture worked or was not tried yet this session
        self.backing_offered = False
        # Song mode: pitch correction for live monitoring and for the saved take.
        self.autotune_version = 1
        self.autotune_on = False
        self.tune_take = tune.OFF
        self.tune_version_take = 1
        self.autotune_key = None  # (tonic, minor) chosen to match the beat; None = 크로매틱
        self.take_key = None
        self.out_of_key = False  # "키 밖 음 허용": only acts with a chosen key (loose())
        self.take_out_of_key = False
        # 믹스: optional mixing and reverb after every preset but 에코, heard and on the take; saved.
        self.mix = self.autotune_ready and load_mix(self.config)
        self.take_mix = False
        self.tune_events = queue.Queue()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        actions = {
            "platform": self.platform,
            "refresh_devices": self.refresh_devices,
            "start": self.start,
            "stop": self.stop,
            "play": self.play,
            "open_folder": self.open_folder,
            "change_folder": self.change_folder,
            "show_shortcuts": self.show_shortcuts,
        }
        if self.monitor is not None:
            actions.update(
                toggle_listen=self.toggle_listen,
                monitor_output_changed=self.output_changed,
                both_outputs=self.both_outputs,
                monitor_volume=self.set_monitor_volume,
                key_changed=self.key_changed,
                out_of_key_changed=self.out_of_key_changed,
                mix_changed=self.mix_changed,
            )
        self.view = view(root, self.folder, mode, actions)
        self.view.mic.bind("<<ComboboxSelected>>", lambda event: self.mic_changed())
        self.view.library.on_deleted = self.on_recording_deleted
        if mode is SONG:
            self.view.library.audio = audio  # the mixer plays through it
            self.view.mix.set(self.mix)
            self.view.set_engine(self.autotune_ready)
        self.view.library.load(self.folder)
        # A view may omit a control; its shortcut then does nothing.
        self.shortcut_buttons = {
            key: button
            for key, button in {
                "r": self.view.start_button,
                "s": self.view.stop_button,
                "p": self.view.play_button,
                "o": self.view.open_folder_button,
                "F5": self.view.refresh_button,
            }.items()
            if button is not None
        }
        # 한글 IME에서도 Ctrl 단축키가 동작하도록 Windows 가상 키를 사용한다.
        root.bind("<Control-KeyPress>", self.on_control_shortcut)
        for key in ("F5", "F1", "Escape"):
            root.bind(f"<{key}>", lambda event, action=key: self.run_shortcut(action))
        if self.monitor is not None:
            # Alt+1 to Alt+7: the tune presets in the 튠 grid's reading order.
            for key in PRESET_KEYS:
                root.bind(f"<Alt-Key-{key.removeprefix('Alt+')}>",
                          lambda event, action=key: self.run_shortcut(action))
        if open_console:
            from ..qtui.console import Console

            self.console = Console(self)
        self.refresh_devices()
        self.poll_id = root.after(50, self.poll)
        if warning:
            root.after(100, lambda: self.show_warning("설정 안내", warning))

    def on_control_shortcut(self, event):
        # Windows Tk에서 0x8은 NumLock이다. Alt 비트만 검사한다.
        if event.state & 0x20000:  # AltGr 및 Ctrl+Alt 조합은 가로채지 않는다.
            return None
        key = {82: "r", 83: "s", 80: "p", 79: "o", 84: "t", 78: "n", 85: "u", 73: "i", 75: "k",
               74: "j", 56: "8", 57: "9", 70: "f"}.get(
            event.keycode, event.keysym.lower()
        )
        return self.run_shortcut(key)

    def run_shortcut(self, action):
        # 모달 창이 열린 동안에는 뒤쪽 녹음 버튼을 단축키로 실행하지 않는다.
        if self.root.grab_current() is not None:
            return None
        if action in self.shortcut_buttons:
            button = self.shortcut_buttons[action]
            if str(button.cget("state")) != "disabled":
                button.invoke()
        elif (action in VERSION_SHORTCUTS or action in PRESET_KEYS) and self.monitor is not None:
            version = VERSION_SHORTCUTS.get(action) or PRESET_KEYS[action]
            if str(self.view.listen_buttons[version].cget("state")) != "disabled":
                self.toggle_listen(version)
        elif action == "f" and self._keyfind_on_screen():
            self.console.keyfind.toggle()  # 분석 시작, or 취소 while it listens
        elif action == "F1":
            self.show_shortcuts()
        elif action == "Escape":
            self.stop_playback()
        else:
            return None
        return "break"

    def _keyfind_on_screen(self) -> bool:
        """Ctrl+F reaches 키 찾기 only while its page is the one shown."""
        console = getattr(self, "console", None)
        page = getattr(console, "keyfind", None)
        return page is not None and console.on_page(page.frame)

    def shortcut_rows(self):
        """The F1 sheet as groups of (key, action), in the words the buttons use: with the
        console, the window's own keys, the studio's (and 키 찾기's Ctrl+F) and moving
        around, each a KeyGroup under its label."""
        console = getattr(self, "console", None) is not None
        app = KeyGroup("앱 전체", [
            ("Ctrl+1~5", "소리 길 / 앱별 믹서 / 녹화 소리 / 녹음실 / 키 찾기"),
            ("Ctrl+Shift+1~4", "1~4번 장면 불러오기"),
            ("Ctrl+Shift+X", f"모두 중지 ({STOP_PARTS})"),
            ("F5", "장치 새로고침"),
            ("F1", HELP_TITLE),
        ])
        # Without the console the studio's window is the app: its keys need no labels.
        label = KeyGroup if console else (lambda _title, keys: list(keys))
        keys = label("녹음실과 키 찾기", [
            ("Ctrl+R", "녹음 시작"),
            ("Ctrl+S", "녹음 종료 및 저장"),
        ])
        if "p" in self.shortcut_buttons:  # the studio has no play button, so no Ctrl+P
            keys.append(("Ctrl+P", "최근 파일 재생"))
        keys += [
            ("Esc", "재생 중지 (녹음은 계속)"),
            ("Ctrl+O", "저장 폴더 열기"),
        ]
        if self.monitor is not None:
            keys += preset_rows()
        if console:
            keys.append(("Ctrl+F", "키 찾기: 분석 시작 / 취소"))
        else:
            keys += [("F5", "장치 새로고침"), ("F1", "단축키 안내")]
        moves = label("이동", [("Tab / Shift+Tab", "다음 / 이전 항목"), ("Space", "선택한 버튼 실행")])
        if console:
            moves.append(("화살표", say("소리 길의 연결선과 Windows 장치 사이 이동")))
        if console:
            return [HELP_ROWS, *(said(group) for group in (app, keys, moves))]
        # The studio alone (macOS): the keys as that keyboard names them.
        from ..qtui.kit import key_text
        return [[(key_text(key), key_text(action)) for key, action in group]
                for group in (keys, moves)]

    def help_guides(self):
        """The F1 sheet's 이럴 때 rows with the view each opens: (situation, check, view,
        action); none without the console's views. The action lands on the view with what
        the row names marked (Console.land)."""
        console = getattr(self, "console", None)
        if console is None:
            return []
        return [(situation, check, place, functools.partial(console.land, view, spot))
                for situation, check, place, view, spot in HELP_GUIDES]

    def show_shortcuts(self):
        from .dialogs import messagebox

        rows = self.shortcut_rows()
        guides = self.help_guides()
        about = rows.pop(0) if guides and rows and rows[0] is HELP_ROWS else ()
        messagebox.showinfo(
            HELP_TITLE if getattr(self, "console", None) is not None else "단축키 안내",
            "단축키는 앱 창이 활성화되어 있을 때 쓸 수 있습니다. "
            "사용할 수 없는 버튼의 단축키는 동작하지 않습니다.",
            parent=self.root,
            rows=rows,
            guides=guides,
            about=about,
        )

    def show_warning(self, title, message, detail=""):
        from .dialogs import messagebox

        messagebox.showwarning(title, message, parent=self.root, **({"detail": detail} if detail else {}))

    def refresh_devices(self):
        if self.state != "idle":
            return
        self.state = "loading"
        self.update_buttons()
        self.view.status.set("마이크 확인 중…")

        audio, results = self.audio, self.device_events

        def scan():
            try:
                devices, default = self.device_policy.microphone_choices(audio)
                results.put((devices, default, None))
            except Exception as exc:
                results.put(([], -1, str(exc)))

        threading.Thread(target=scan, name="Microphone list", daemon=True).start()

    def update_buttons(self):
        idle = self.state == "idle"
        self.view.library.set_idle(idle)
        self.view.start_button.configure(state="normal" if idle and self.devices else "disabled")
        self.view.stop_button.configure(state="normal" if self.state == "recording" else "disabled")
        self.view.mic.configure(state="readonly" if idle else "disabled")
        for button, enabled in (
            (self.view.refresh_button, idle),
            (self.view.folder_button, idle),
            (self.view.play_button, idle and self.playable),
        ):
            if button is not None:
                button.configure(state="normal" if enabled else "disabled")
        sharing = bool(self.console and self.console.stereo.active)
        if sharing:
            self.view.start_button.configure(state="disabled")
        if hasattr(self.view, "set_record_why"):
            self.view.set_record_why(
                RECORD_BUSY.get(self.state, "") if not idle else
                NO_MIC if not self.devices else RECORD_SHARING if sharing else "")
        if self.monitor is not None:
            ready = self.state != "loading" and bool(self.outputs)
            why = "" if ready else BUSY["loading"] if self.state == "loading" else NO_TUNE_OUTPUT
            self.view.set_listen(self.autotune_version, self.autotune_on and self.monitor_on,
                                 ready, why=why)
            # Switching output restarts the engine, which would cut a take fed by it.
            self.view.monitor_output.configure(state="readonly" if ready and idle else "disabled")
            self.update_route(ready and idle)
            self.view.set_key(self.autotune_key, self.autotune_ready and self.state != "tuning")
            # 믹스 is on wherever it changes the sound (every preset but 에코, whose own chain is
            # the mix); under 에코 it is off with its reason and shows on, its saved value kept.
            # While no preset can run it is off like the presets, with their reason.
            shown, mix_why = mix_state(self.autotune_version, self.autotune_on, self.mix)
            self.view.mix.set(shown)
            editable = (ready and self.autotune_ready and self.state != "tuning"
                        and not mix_why)
            self.view.mix_box.configure(state="normal" if editable else "disabled")
            if hasattr(self.view, "set_mix_why"):
                self.view.set_mix_why(why if not ready else mix_why if self.autotune_ready else "")

    def is_cable(self, name):
        return self.device_policy.virtual_output(name)

    def update_route(self, enabled):
        names = [name for _, name in self.outputs]
        current = self.view.monitor_output.current()
        virtual = 0 <= current < len(names) and self.is_cable(names[current])
        if 0 <= current < len(names) and not virtual:
            self.local_output = names[current]
        local = next((i for i, name in enumerate(names) if name == self.local_output), None)
        cable = next((i for i, name in enumerate(names)
                      if self.device_policy.preferred_virtual_output(name)), None)
        if local is None or cable is None or virtual:
            self.dual = False
        # What keeps all three route pills off (each pill adds its own missing device).
        if self.state != "loading" and not self.outputs:
            why = NO_MIC if not self.devices else NO_OUTPUT
        else:
            why = BUSY.get(self.state, "")
        self.view.set_route(local, cable, enabled, self.monitor_on, virtual, self.dual, why=why)

    def both_outputs(self):
        v = self.view
        if not self.platform.console or self.state != "idle" or v.local_index is None or v.cable_index is None:
            return
        v.monitor_output.current(v.local_index)
        self.dual = True
        self.restart_monitor()
        self.update_buttons()

    @property
    def mirror_output(self):
        targets = self.monitor.open_outputs if self.monitor_on else ()
        if len(targets) == 2 and not self.is_cable(targets[1]):
            return targets[1]
        return ""

    def toggle_destination(self, cable):
        v = self.view
        if self.state != "idle":
            return
        current_cable = self.is_cable(v.monitor_output.get())
        if self.dual:
            index = v.local_index if cable else v.cable_index
        elif current_cable == cable:
            if self.monitor_on:
                self.toggle_monitor()
                self.reset_tune()
                self.update_buttons()
            return
        else:
            self.both_outputs()
            return
        if index is not None:
            v.monitor_output.current(index)
            self.output_changed()

    def output_changed(self):
        self.dual = False
        self.restart_monitor()
        self.update_buttons()

    def choose_local(self, name):
        """Pick the earphones for my voice without touching the virtual mic: with both outputs
        the engine moves to them; with the virtual mic alone they are only remembered for
        오인페 → 이어폰."""
        names = [n for _, n in self.outputs]
        if self.state != "idle" or name not in names or self.is_cable(name):
            return
        self.local_output = name
        current = self.view.monitor_output.current()
        if 0 <= current < len(names) and self.is_cable(names[current]) and not self.dual:
            self.update_buttons()
            return
        self.view.monitor_output.current(names.index(name))
        self.restart_monitor()  # keeps self.dual
        self.update_buttons()

    def mic_changed(self):
        if self.monitor is None:
            return
        self.refresh_outputs()
        self.restart_monitor()

    def refresh_outputs(self):
        if self.monitor is None:
            return
        index = self.view.mic.current()
        try:
            outputs, preferred = (
                self.device_policy.output_choices(self.audio, self.devices[index][0]) if index >= 0 else ([], -1)
            )
        except Exception:
            outputs, preferred = [], -1
        previous = self.view.monitor_output.current()
        previous = self.outputs[previous][0] if 0 <= previous < len(self.outputs) else None
        self.outputs = outputs
        self.view.monitor_output["values"] = [name for _, name in outputs]
        indices = [i for i, _ in outputs]
        if outputs:
            local = [name for _, name in outputs if not self.is_cable(name)]
            if self.local_output not in local:
                self.local_output = next((name for i, name in outputs
                                          if i == preferred and name in local),
                                         local[0] if local else None)
            keep = previous if previous in indices else preferred
            self.view.monitor_output.current(indices.index(keep) if keep in indices else 0)
        else:
            self.view.monitor_output.set("")
            if self.monitor_on:
                self.toggle_monitor()
            self.reset_tune()
        self.update_buttons()

    def toggle_monitor(self, *, mirror=None):
        from .dialogs import messagebox

        if self.monitor is None:
            return
        if self.monitor_on:
            self.monitor_on = False
            if self.recording_via_monitor and self.state != "idle":
                self.monitor.gain = 0.0  # keep capturing for the take; just go silent
            else:
                self.monitor.stop()
            self.view.monitor_status.set(LISTEN_OFF)
        else:
            mic, out = self.view.mic.current(), self.view.monitor_output.current()
            if mic < 0 or out < 0:
                return
            if self.recording_via_monitor and self.state != "idle" and self.monitor.active:
                self.monitor.gain = self.view.monitor_volume.get() / 100  # un-mute the same engine
                self.monitor_on = True
                self.show_monitor_status()
                self.update_buttons()
                return
            try:
                if (self.device_policy.virtual_input(self.devices[mic][1])
                        and (self.dual or self.is_cable(self.outputs[out][1]))):
                    raise ValueError("소리가 반복됩니다. 입력을 실제 마이크로 바꾸세요.")
                if self.dual:
                    self.monitor.start(self.devices[mic][0], self.outputs[out][0],
                                       self.outputs[self.view.cable_index][0])
                elif mirror is not None:
                    self.monitor.start(self.devices[mic][0], self.outputs[out][0], mirror)
                else:
                    self.monitor.start(self.devices[mic][0], self.outputs[out][0])
            except Exception as exc:
                self.view.monitor_status.set("모니터링을 시작하지 못했습니다")
                messagebox.showerror("모니터링 시작 실패", str(exc), parent=self.root)
                self.update_buttons()
                return
            self.monitor_on = True
            self.show_monitor_status()
        self.update_buttons()

    def show_monitor_status(self):
        latency = self.monitor.latency_ms
        path = "저지연 엔진" if self.monitor.using_native else f"{self.monitor.rate:,} Hz"
        virtual = self.is_cable(self.view.monitor_output.get())
        voice = version_label(self.autotune_version) if self.autotune_on else "내 목소리"
        if self.mixed():
            voice = with_mix(voice)
        self.view.monitor_status.set(
            voice + (" 듣기와 송출 중" if self.dual else " 송출 중" if virtual else " 듣는 중")
            + f", {path}"
            + (f", 지연 {'최소' if self.monitor.latency_is_minimum else '약'} {latency} ms (추정)"
               if latency else "")
        )

    def restart_monitor(self, *, mirror=None):
        if self.monitor_on:
            self.toggle_monitor()
            self.toggle_monitor(mirror=mirror)
            if mirror is not None and not self.monitor_on:
                # An incompatible second endpoint must not silence the working monitor.
                self.toggle_monitor()
            if not self.monitor_on:
                self.reset_tune()
                self.update_buttons()

    def apply_preset(self, version, enabled, key):
        preset = PRESETS[version]
        strength = preset.strength if enabled else tune.OFF
        self.monitor.set_autotune(strength, key, preset.engine, self.loose(key),
                                  enabled and preset.use_mix(self.mix))

    def toggle_listen(self, version: int = 1):
        """Toggle one preset without stopping the microphone or its live sends."""
        from .dialogs import messagebox

        if self.monitor is None:
            return
        if not self.autotune_ready:
            version = DRY
        enabled = not (self.monitor_on and self.autotune_on and self.autotune_version == version)
        try:
            self.apply_preset(version, enabled, self.autotune_key)
        except OSError as exc:
            messagebox.showerror(f"{version_label(version)} 변경 실패", str(exc), parent=self.root)
            return
        self.autotune_version, self.autotune_on = version, enabled
        if not self.monitor_on:
            self.toggle_monitor()
        if self.monitor_on:
            self.show_monitor_status()
        else:
            self.reset_tune()
        self.update_buttons()

    def reset_tune(self):
        if not self.autotune_on:
            return
        self.autotune_on = False
        try:
            self.apply_preset(self.autotune_version, False, self.autotune_key)
        except OSError:
            pass

    def key_changed(self, key):
        from .dialogs import messagebox

        try:
            self.apply_preset(self.autotune_version, self.autotune_on, key)
        except OSError as exc:
            messagebox.showerror("튠 키 변경 실패", str(exc), parent=self.root)
            return
        self.autotune_key = key
        self.update_buttons()

    def loose(self, key) -> bool:
        """Out-of-key notes pass only with a chosen key."""
        return self.out_of_key and key is not None

    def out_of_key_changed(self, on: bool):
        from .dialogs import messagebox

        previous, self.out_of_key = self.out_of_key, on
        try:
            self.apply_preset(self.autotune_version, self.autotune_on, self.autotune_key)
        except OSError as exc:
            self.out_of_key = previous
            self.view.out_of_key.set(previous)
            messagebox.showerror("튠 모드 변경 실패", str(exc), parent=self.root)

    def mix_changed(self, on: bool):
        from .dialogs import messagebox

        previous, self.mix = self.mix, on
        try:
            self.apply_preset(self.autotune_version, self.autotune_on, self.autotune_key)
        except OSError as exc:
            self.mix = previous
            self.view.mix.set(previous)
            messagebox.showerror("믹스 변경 실패", str(exc), parent=self.root)
            return
        try:
            save_mix(self.config, on)
        except OSError:
            pass  # still applies this session
        if self.monitor_on:
            self.show_monitor_status()

    def mixed(self):
        """The 믹스 switch's own mix for a take: only where it changes the sound, as live."""
        return self.autotune_on and self.mix and PRESETS[self.autotune_version].mix_switch

    def begin_tuning(self, path, level, key, version, out_of_key, mix):
        self.state = "tuning"
        name = version_label(version)
        self.tuning_name = with_mix(name) if mix else name
        self.view.status.set(f"{self.tuning_name} 적용 중…")
        self.update_buttons()
        events = self.tune_events

        def work():
            try:
                tune.apply_to_take(path, level=level, key=key, version=PRESETS[version].engine,
                                   out_of_key=out_of_key, mix=mix)
                events.put((path, None))
            except Exception as exc:
                events.put((path, str(exc)))

        threading.Thread(target=work, name="Tune take", daemon=False).start()

    def set_monitor_volume(self, value):
        percent = int(float(value))
        if self.monitor_on or not self.recording_via_monitor:
            self.monitor.gain = percent / 100  # stays muted if switched off mid-take
        self.view.monitor_volume_text.configure(text=f"{percent}%")

    def stop_playback(self):
        self.view.library.stop()

    def start(self):
        from .dialogs import messagebox

        if self.state != "idle" or self.view.mic.current() < 0:
            return
        if self.console and self.console.stereo.active:
            self.show_warning("스믹 켜짐", RECORD_SHARING)
            return
        issue = self.desktop.microphone_access_issue()
        if issue:
            messagebox.showerror("마이크 접근 차단", issue, parent=self.root)
            return
        try:
            self.stop_playback()
            # A monitor holding the mic exclusively feeds the recorder the same samples.
            tap = self.monitor.capture_audio(self.audio) if self.monitor and self.monitor_on else None
            self.recorder.audio = tap or self.audio
            self.recording_via_monitor = tap is not None
            # Song takes also record the MR that other apps (a browser) play meanwhile.
            backing = None
            if self.native_audio and self.loopback_ok:
                if self.console is not None:
                    self.console.release_loopback()  # 키 찾기 hands the one loopback over
                backing = self.platform.console.loopback()
            self.backing_offered = backing is not None
            self.recorder.start(self.folder, self.devices[self.view.mic.current()][0], backing)
        except Exception as exc:
            messagebox.showerror("녹음 시작 실패", str(exc), parent=self.root)
            return
        self.state = "starting"
        self.started = None
        preset = PRESETS[self.autotune_version]
        self.tune_take = preset.strength if self.autotune_on else tune.OFF
        self.tune_version_take = self.autotune_version
        self.take_key = self.autotune_key
        self.take_out_of_key = self.loose(self.autotune_key)
        self.take_mix = self.mixed()
        self.view.timer.set("00:00")
        self.view.status.set("마이크 여는 중…")
        self.update_buttons()

    def stop(self):
        if self.state not in ("starting", "recording"):
            return
        self.recorder.stop()
        self.state = "saving"
        self.view.status.set("녹음 종료 및 저장 중…")
        self.view.rec_text.set("")
        self.update_buttons()

    def check_clipping(self, listen_peak: float):
        """Show the input-clipping warning for CLIP_HOLD seconds after a peak at or above
        -1 dBFS (the louder of the take's and the listening engine's peak). The recorder's
        peak is read here only, because reading resets it. When the warning ends, the status
        it covered comes back - unless something newer replaced the warning meanwhile."""
        peak = self.recorder.take_peak() if self.state == "recording" else 0.0
        now = time.monotonic()
        if max(peak, listen_peak) >= CLIP_THRESHOLD:
            self.clip_until = now + CLIP_HOLD
            if self.view.status.get() != CLIP_WARNING:
                self.clip_restore = self.view.status.get()
                self.view.status.set(CLIP_WARNING)
        elif self.clip_until and now >= self.clip_until:
            self.clip_until = 0.0
            if self.view.status.get() == CLIP_WARNING:
                self.view.status.set(self.clip_restore)

    def poll(self):
        self.view.library.poll()
        from .dialogs import messagebox

        try:
            devices, default, error = self.device_events.get_nowait()
            previous = self.view.mic.get()
            self.devices = devices
            self.view.mic["values"] = [name for _, name in devices]
            if devices:
                selected = next(
                    (i for i, (_, name) in enumerate(devices) if name == previous), None
                )
                if selected is None:
                    selected = next(
                        (i for i, (index, _) in enumerate(devices) if index == default), 0
                    )
                if not previous and self.device_policy.virtual_input(devices[selected][1]):
                    selected = next((i for i, (_, name) in enumerate(devices)
                                     if not self.device_policy.virtual_input(name)), selected)
                self.view.mic.current(selected)
                self.view.status.set("대기")
                self.refresh_outputs()
            else:
                self.view.mic.set("")
                self.view.status.set("마이크 없음")
                if self.console:
                    self.refresh_outputs()
                else:
                    messagebox.showerror(
                        "마이크 확인",
                        "사용 가능한 마이크가 없습니다.\n마이크 연결과 시스템 설정의 "
                        "마이크 권한을 확인하세요.\n"
                        "새 장치가 보이지 않으면 앱을 다시 실행하세요.\n" + (error or ""),
                        parent=self.root,
                    )
            self.state = "idle"
            self.update_buttons()
        except queue.Empty:
            pass
        while True:
            try:
                kind, data = self.recorder.events.get_nowait()
            except queue.Empty:
                break
            if kind == "started":
                self.started = data["started"]
                rate = data["rate"]
                suffix = ", 호환 레이트 사용" if rate != 48000 else ""
                if data.get("backing"):
                    suffix += ", MR 함께 녹음"
                elif self.backing_offered:
                    self.loopback_ok = False  # unsupported here: don't retry (and wait) every take
                self.view.format_text.set(f"WAV, PCM 16-bit, Mono, {rate:,} Hz{suffix}")
                if self.state == "starting":
                    self.state = "recording"
                    self.view.status.set("녹음 중")
                    self.view.rec_text.set("● REC")
                    self.update_buttons()
            elif kind == "finished":
                # 완료 이벤트 뒤 작업 스레드가 반환할 때까지 Tk를 막지 않고 기다린다.
                self.root.after(10, lambda result=data: self.finish(result))
        try:
            path, error = self.tune_events.get_nowait()
        except queue.Empty:
            pass
        else:
            self.state = "idle"
            name = self.tuning_name  # no new take starts while tuning
            if error:
                self.view.status.set(f"{name} 실패, 원본 그대로 저장됨")
                self.show_warning(f"{name} 적용 실패", f"원본 녹음은 그대로 남아 있습니다.\n{path}\n{error}")
            else:
                self.view.status.set(f"{name} 적용 완료")
            self.update_buttons()
            self.view.library.refresh()
        if self.monitor is not None:
            if self.monitor_on and not self.monitor.active:
                self.monitor.stop()
                self.monitor_on = False
                self.reset_tune()
                self.view.monitor_status.set("모니터링이 중단됐습니다. 장치 연결을 확인하세요")
                self.update_buttons()
            level = self.monitor.take_peak() if self.monitor_on else 0.0
            self.view.show_level(level, self.monitor.output_db() if self.monitor_on else None,
                                 self.monitor_on)
            self.check_clipping(level)
            # Pitch only while the button is ON, even if a muted engine still feeds a take.
            self.view.show_pitch(self.monitor.pitch() if self.monitor_on else None)
        if self.monitor is None:
            self.check_clipping(0.0)
        if self.state == "recording" and self.started is not None:
            seconds = int(time.monotonic() - self.started)
            self.view.timer.set(f"{seconds // 60:02d}:{seconds % 60:02d}")
        self.poll_id = self.root.after(50, self.poll)

    def finish(self, result: RecordingResult):
        from .dialogs import messagebox

        if self.recorder.thread.is_alive():
            self.root.after(10, lambda: self.finish(result))
            return
        if self.recording_via_monitor:
            self.recording_via_monitor = False
            self.recorder.audio = self.audio
            if not self.monitor_on:
                self.monitor.stop()
        self.state = "idle"
        self.view.rec_text.set("")
        seconds = result.frames // result.rate
        self.view.timer.set(f"{seconds // 60:02d}:{seconds % 60:02d}")
        discard = self.close_mode == "discard" and not result.error
        if discard and result.path is not None:
            try:
                for extra in companions(result.path):  # the MR and its record
                    extra.unlink()
                result.path.unlink()
            except OSError as exc:
                self.close_mode = None
                self.show_warning("녹음 삭제 실패", f"파일을 보존했습니다.\n{result.path}\n{exc}")
        if result.path is not None and not discard:
            self.last_file = result.path
            self.playable = result.playable
            self.view.file_text.set(f"최근 파일: {result.path.name}")
            self.view.path_text.set(str(result.path))
        saved = "저장 완료"
        if result.backing is not None:
            saved += ", MR 포함"
        elif result.backing_error:
            saved += ", MR 없음"
        self.view.status.set(
            "오류: 보존 파일을 확인하세요"
            if result.error
            else (saved if result.path else "대기: 녹음 데이터 없음")
        )
        if result.backing_error and result.path is not None and not discard \
                and not result.error and not self.close_mode:
            self.show_warning("MR 녹음", f"목소리는 그대로 저장됐습니다.\n{result.backing_error}")
        self.update_buttons()
        if (self.tune_take or self.take_mix) and result.path is not None and not discard \
                and not result.error and not self.close_mode:
            self.begin_tuning(result.path, self.tune_take, self.take_key, self.tune_version_take,
                              self.take_out_of_key, self.take_mix)
            return
        if result.error:
            self.close_mode = None
            messagebox.showerror(
                "녹음 / 저장 오류",
                result.error
                + "\n\n"
                + (
                    f"보존된 파일: {result.path}\n음성을 확인한 뒤 다시 녹음하세요."
                    if result.path
                    else "저장된 음성 파일이 없습니다."
                )
                + "\n마이크 권한, 연결 및 저장 공간을 확인하세요.",
                parent=self.root,
            )
        elif self.close_mode:
            self.shutdown()
        if not self.close_mode:
            self.view.library.refresh()

    def shutdown(self):
        self.root.after_cancel(self.poll_id)
        if self.console and self.console.host:
            self.console.host.request_stop()
        if getattr(self.view.library, "mixer", None) is not None:
            self.view.library.close_mixer()
        if self.monitor is not None:
            self.monitor.stop()
        self.stop_playback()
        if self.console:
            self.console.close()
        self.root.destroy()

    def on_recording_deleted(self, path):
        if self.last_file == path:
            self.last_file = None
            self.playable = False
            self.view.file_text.set("최근 녹음 삭제됨")
            self.view.path_text.set(f"저장 위치: {self.folder}")
            self.update_buttons()

    def open_folder(self):
        from .dialogs import messagebox

        try:
            folder = (
                self.last_file.parent
                if self.last_file and self.last_file.parent.exists()
                else self.folder
            )
            self.desktop.open_folder(folder)
        except OSError as exc:
            messagebox.showerror("폴더 열기 실패", str(exc), parent=self.root)

    def change_folder(self):
        from .dialogs import filedialog, messagebox

        selected = filedialog.askdirectory(
            title="녹음 저장 위치 선택", initialdir=str(self.folder), parent=self.root
        )
        if not selected:
            return
        try:
            folder = Path(selected)
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=folder):
                pass
            save_settings(self.config, folder)
        except OSError as exc:
            messagebox.showerror("저장 위치 변경 실패", str(exc), parent=self.root)
            return
        self.folder = folder
        self.view.library.load(folder)
        self.last_file = None
        self.playable = False
        self.view.file_text.set("최근 저장 파일 없음")
        self.view.path_text.set(f"저장 위치: {folder}")
        self.update_buttons()

    def play(self):
        from .dialogs import messagebox

        if self.state != "idle" or self.last_file is None:
            return
        try:
            self.desktop.play_file(self.last_file)
        except (OSError, RuntimeError) as exc:
            messagebox.showerror("재생 실패", str(exc), parent=self.root)

    def on_close(self):
        from .dialogs import messagebox

        if self.state in ("starting", "recording"):
            answer = messagebox.askyesnocancel(
                "녹음 중 종료",
                "현재 녹음을 저장하고 종료하시겠습니까?\n\n"
                "예: 저장 후 종료\n아니요: 현재 녹음 삭제 후 종료\n"
                "취소: 계속 녹음",
                parent=self.root,
            )
            # 모달 창이 열린 동안에도 녹음 오류로 완료 이벤트가 도착할 수 있다.
            if answer is None:
                return
            if self.state not in ("starting", "recording"):
                return
            self.close_mode = "save" if answer else "discard"
            self.stop()
        elif self.state in ("saving", "tuning"):
            self.show_warning("저장 중", "녹음 버퍼를 저장하고 있습니다. 잠시 기다리세요.")
        else:
            self.shutdown()
