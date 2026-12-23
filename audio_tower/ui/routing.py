"""Read one set of engine and endpoint observations for all console pages."""

from ..words import say
from dataclasses import dataclass

from ..core.gamebar import preview
from ..core.routes import LiveRoutes, is_cable, is_cable_source, live_routes, outputs


def is_virtual_mic(row):
    """VB-CABLE's recording side, CABLE Output: the virtual mic voice chat listens to."""
    return bool(row.capture and is_cable_source(row.name))


def cable_pair(rows):
    source = next((d for d in rows if is_virtual_mic(d)), None)
    sink = next((d for d in rows if not d.capture and is_cable(d.name)), None)
    return source, sink


def muted(row):
    return bool(row and (row.muted or row.percent == 0))


@dataclass(frozen=True)
class Routing:
    live: LiveRoutes
    devices: dict
    cable: object
    sink: object
    available: bool
    audible: bool
    music: bool

    @property
    def voice(self):
        return self.live.voice and self.audible

    @property
    def local(self):
        return self.audible and any(name and not self.devices[name].muted
                                    for name in (self.live.local, self.live.mirror))

    @property
    def cable_muted(self):
        return muted(self.cable) or muted(self.sink)


def routing(desk):
    app = desk.app
    rows = desk.endpoints.items.values() if desk.endpoints else ()
    devices = outputs(rows)
    cable, sink = cable_pair(rows)
    available = desk.cable is not None and cable is not None and sink is not None
    targets = app.monitor.open_outputs if app.monitor_on else ()
    preview = desk.preview.target if desk.preview.active and desk.preview.stream.active else ""
    live = live_routes(targets, desk.stereo.active and desk.stereo.healthy(),
                       preview, devices, available)
    return Routing(live, devices, cable, sink, available,
                   bool(live.local or live.voice) and desk.view.monitor_volume.get() > 0,
                   live.chrome and desk.stereo.gain > 0)


# What 모두 중지 (Ctrl+Shift+X) turns off: its tooltip and the F1 sheet say the same.
STOP_PARTS = "마이크 송출, Chrome 공유, 최종 입력 듣기"

# Why a control is off, as its tooltip says it: what blocks it, then what to do.
BUSY = {
    "loading": "장치 목록을 읽는 중입니다.",
    "starting": "녹음 중에는 바꿀 수 없습니다.",
    "recording": "녹음 중에는 바꿀 수 없습니다.",
    "saving": "녹음을 저장하는 중입니다.",
    "tuning": "녹음에 음정 효과를 적용하는 중입니다.",
}
# Why 녹음 시작 is off (the takes list's pill says it; the record ring shows the status).
RECORD_BUSY = {**BUSY, "starting": say("녹음 중입니다. 멈추려면 Ctrl+S를 누르세요."),
               "recording": say("녹음 중입니다. 멈추려면 Ctrl+S를 누르세요.")}
RECORD_SHARING = "Chrome 공유 중에는 녹음할 수 없습니다. 공유를 끈 뒤 녹음하세요."
NO_ENGINE = "튠 엔진을 불러오지 못했습니다. 앱을 다시 설치하세요."
# The engine's file, for a report: said only in a tooltip, never in the message itself.
ENGINE_DETAIL = "불러오지 못한 파일: ta_tune.dll"
# One sentence per cause, shared by every page that says it (소리 길's warning line, studio,
# 녹화 소리, tooltips); cards keep their short states (VB-CABLE 없음, 출력 장치 없음).
# VB-CABLE has one recovery everywhere: its install guide (the 가상 마이크 card's button, the
# button on 녹화 소리). The app watches Windows' device list and reads the cable in as soon as
# it appears there (or on F5), so the app need not start again (Console.find_cable).
NO_CABLE = say("VB-CABLE을 찾지 못했습니다. 설치 안내를 따르면 앱이 알아서 찾습니다.")
NO_MIC = "마이크를 찾지 못했습니다. 연결한 뒤 F5 또는 새로고침을 누르세요."
NO_OUTPUT = "출력 장치를 찾지 못했습니다. 이어폰이나 스피커를 연결한 뒤 F5 또는 새로고침을 누르세요."
NO_EARPHONES = "이어폰이나 스피커를 찾지 못했습니다. 연결한 뒤 F5 또는 새로고침을 누르세요."
NO_CABLE_INPUT = say("출력 목록에 CABLE Input이 없습니다. VB-CABLE 연결을 확인하고 F5 또는 새로고침을 누르세요.")
NO_TUNE_OUTPUT = "출력 장치가 있어야 튠을 켤 수 있습니다. 위 출력부터 연결하세요."
# My voice on a device Windows reports as speakers (EndpointFormFactor Speakers) can reach
# the mic again and howl: 듣는 장치's row says so as its 목소리 switch is about to be pressed.
# Only that report counts; a monitor or a line out may be speakers or a headphone jack, and
# Windows cannot tell, so nothing is said there.
FEEDBACK = "켜면 하울링이 날 수 있음"
FEEDBACK_WHY = (say("Windows가 이 장치를 스피커로 알립니다. 마이크가 여기서 나는 내 목소리를 다시 들으면 "
                "하울링이 날 수 있습니다. 이어폰으로 듣거나 스피커 음량을 낮추세요."))
# The cause behind each reason, so a page says one cause once (see Console.render).
CAUSE = {NO_ENGINE: "engine", NO_CABLE: "cable", NO_CABLE_INPUT: "cable", NO_MIC: "mic",
         NO_OUTPUT: "output", NO_EARPHONES: "output", NO_TUNE_OUTPUT: "output"}


def cause_tone(reason: str) -> str:
    """The notes' severity scale: red when the engine failed, amber for a device to check
    or connect, quiet for anything else (guidance, a recorder busy for a moment)."""
    cause = CAUSE.get(reason)
    return "red" if cause == "engine" else "amber" if cause else "quiet"


def blockers(desk, snapshot):
    """For each send control the reason it is off ("" when nothing blocks it). The checks
    mirror the console's own enable conditions: device first, then a busy recorder."""
    app, v = desk.app, desk.view
    busy = BUSY.get(app.state, "")
    devices = getattr(app, "devices", None)
    outputs = getattr(app, "outputs", None)
    mic = NO_MIC if devices is not None and not devices else ""
    output = mic or (NO_OUTPUT if outputs is not None and not outputs else "")
    cable = NO_ENGINE if not app.autotune_ready else "" if snapshot.available else NO_CABLE
    return {
        "voice": output or busy,
        "local": mic or (NO_EARPHONES if getattr(v, "local_index", None) is None else "") or busy,
        "virtual": cable or output or (NO_CABLE_INPUT if v.cable_index is None else "") or busy,
        "share": cable or busy,
    }


# --- 소리 길's summary band: what each listener gets, from the same readings as the cards ---

def subject(word: str) -> str:
    """이 or 가 after a word: Hangul by its final consonant, Latin and digits by how Korean
    reads them (Discord가, Steam이, 3이)."""
    word = word.rstrip(" )")
    if not word:
        return "가"
    last = word[-1]
    if "가" <= last <= "힣":
        return "이" if (ord(last) - 0xAC00) % 28 else "가"
    if last.isdigit():
        return "가" if last in "2459" else "이"
    return "이" if word.lower().endswith(("l", "m", "n", "ng")) else "가"


def obj(word: str) -> str:
    """을 or 를 after a word: Hangul by its final consonant, Latin and digits by how Korean
    reads them (목소리를, Chrome을, Discord를). A Latin word's silent final e is not read
    (Chrome is 크롬, Game 게임)."""
    word = word.rstrip(" )")
    if not word:
        return "를"
    last = word[-1]
    if "가" <= last <= "힣":
        return "을" if (ord(last) - 0xAC00) % 28 else "를"
    if last.isdigit():
        return "를" if last in "2459" else "을"
    low = word.lower()
    if len(low) > 2 and low.endswith("e") and low[-2] not in "aeiouy":
        low = low[:-1]
    return "을" if low.endswith(("l", "m", "n", "ng")) else "를"


def toward(word: str) -> str:
    """으로 or 로 after a word (헤드폰으로, MiniFuse 1 Start로, JBL Tour Pro 3으로)."""
    word = word.rstrip(" )")
    if not word:
        return "로"
    last = word[-1]
    if "가" <= last <= "힣":
        final = (ord(last) - 0xAC00) % 28
        return "으로" if final and final != 8 else "로"  # 8 is ㄹ, which takes 로
    if last.isdigit():
        return "로" if last in "1245789" else "으로"  # 일 이 사 오 칠 팔 구 take 로
    return "으로" if word.lower().endswith(("m", "n", "ng")) else "로"


def also(word: str) -> str:
    """과 or 와 after a word, read as subject() reads it (JBL Tour Pro 3과, MiniFuse 1 Start와)."""
    return "과" if subject(word) == "이" else "와"


def listeners_name(receivers) -> str:
    """The apps that opened the virtual mic, as one name: Discord, Discord 외 1개 앱."""
    if not receivers:
        return ""
    return receivers[0] + (f" 외 {len(receivers) - 1}개 앱" if len(receivers) > 1 else "")


@dataclass(frozen=True)
class Part:
    """One part of the summary band: whose sound, what is in it, and one line about it."""
    title: str
    main: str
    detail: str
    voice: bool = False
    chrome: bool = False
    tone: str = "quiet"  # the detail's: amber when the owner has a setting to check
    # Who listens, as the band's label in both its heights and every state: the app that has
    # the virtual mic open (Discord), the device that plays (JBL Tour Pro 3), 녹화. title is
    # the same as a sentence (Discord가 듣는 소리), for a screen reader and the tooltip.
    listener: str = ""
    # main summed up (내 목소리와 앱 3개), said instead when main does not fit its line; ""
    # when main is already as short as it gets.
    brief: str = ""


def brief_list(words, apps=()) -> str:
    """A list summed up for a narrow line: the apps among words counted (내 목소리와 앱 3개),
    or the first word and how many more (게임 소리 외 4개). "" when it would not be shorter."""
    words = list(words)
    if len(words) < 3:
        return ""
    named = [w for w in words if w in apps]
    if len(named) > 1:
        rest = [w for w in words if w not in apps]
        first = next(i for i, w in enumerate(words) if w in apps)
        items = rest[:first] + [f"앱 {len(named)}개"] + rest[first:]
        if len(items) == 2:
            return f"{items[0]}{also(items[0])} {items[1]}"
        return ", ".join(items)
    return f"{words[0]} 외 {len(words) - 1}개"


# A part's listener while there is none to name: the virtual mic with no app on it, no
# output device.
NO_LISTENER = ("가상 마이크", "듣는 장치", "녹화")


def devices_name(names) -> str:
    """Devices that hear the same, as one label: JBL Tour Pro 3, JBL Tour Pro 3 외 1개."""
    if not names:
        return ""
    return names[0] + (f" 외 {len(names) - 1}개" if len(names) > 1 else "")


def send_part(receivers, available, muted, voice, chrome, direct=False, tune="") -> Part:
    """What the apps listening to the virtual mic hear. receivers: the apps that opened
    CABLE Output (None: not known yet); voice, chrome: what is sent now; tune: the preset
    my voice passes through ("" when it is not tuned)."""
    who = listeners_name(receivers)
    title = f"{who}{subject(who)} 듣는 소리" if who else "가상 마이크로 가는 소리"
    listener = who or NO_LISTENER[0]
    if not available:
        # Why is the 가상 마이크 card's to say (VB-CABLE 없음 and its install guide), once.
        return Part(title, "보내는 소리 없음", "", listener=listener)
    chrome = chrome or direct
    if muted and (voice or chrome):
        return Part(title, "들리는 소리 없음", say("Windows에서 CABLE Output이 음소거되어 있습니다."),
                    listener=listener)
    named = "내 목소리" + (f", 튠 {tune}" if tune else "")
    if voice and chrome:
        main = f"내 목소리({tune})와 Chrome" if tune else "내 목소리와 Chrome"
        detail = "Chrome 탭의 알림과 통화 소리도 함께 갑니다."
    elif voice:
        main, detail = named, "Chrome 소리는 보내지 않습니다."
    elif chrome:
        main, detail = "Chrome", "내 목소리는 보내지 않습니다."
    else:
        main, detail = "보내는 소리 없음", "마이크 송출과 Chrome 공유가 꺼져 있습니다."
    if direct:
        detail = "Chrome이 가상 마이크로 직접 재생합니다. 공유를 꺼도 들어갑니다."
    elif (voice or chrome) and receivers is not None and not receivers:
        detail = "가상 마이크를 연 앱이 없어 지금은 아무도 듣지 않습니다."
    return Part(title, main, detail, voice, chrome, listener=listener)


@dataclass(frozen=True)
class Heard:
    """What one output device plays of the summary's sounds: my voice, the apps playing
    there (by name) and the final listen (가상 마이크로 가는 소리)."""
    device: str
    voice: bool = False
    apps: tuple = ()
    preview: bool = False

    def words(self) -> list:
        return ((["내 목소리"] if self.voice else []) + list(self.apps)
                + (["가상 마이크로 가는 소리"] if self.preview else []))


def listen_part(device, voice=False, apps=(), preview=False, muted=False, receivers=None) -> Part:
    """What I hear on my output devices. device: one name as the cards show it ("" when
    there is none), or a list: names (each hears voice, apps and preview alike), or Heard,
    one per device my voice (or the final listen) is heard on, the sounding one first.

    Devices that hear the same are one title (JBL Tour Pro 3과 MiniFuse 1 Start로). When
    they differ, the part is titled by the first (where the apps play) and says what it
    hears; the detail line names what each other device hears, so no device is said to
    play a sound it does not."""
    items = [device] if isinstance(device, str) else list(device)
    heard = [d if isinstance(d, Heard) else Heard(d, voice, tuple(apps), preview)
             for d in items]
    heard = [d for d in heard if d.device]
    if not heard:
        # Only its own state, what is heard: the warning line above the board names the
        # missing device and what to connect, and the 듣는 장치 card keeps its row with 새로고침.
        return Part("듣는 소리", "들리는 소리 없음", "", listener=NO_LISTENER[1])
    groups = {}  # what is heard -> the devices hearing it, in the given order
    for d in heard:
        groups.setdefault(tuple(d.words()), []).append(d)
    (words, lead), *others = groups.items()
    names = [d.device for d in lead]
    first, last = names[0], names[-1]
    both = f"{first}{also(first)} {last}" if len(names) > 1 else first
    title = f"{both}{toward(last)} 듣는 소리"
    listener = devices_name(names)
    if muted:
        return Part(title, "들리는 소리 없음", say("Windows에서 이 장치가 음소거되어 있습니다."),
                    listener=listener)
    main = ", ".join(words) or "들리는 소리 없음"
    brief = brief_list(words, lead[0].apps)
    chrome = any("Chrome" in d.apps for d in lead)
    voiced = any(d.voice for d in lead)
    if others:
        detail = " ".join(_also_heard([d.device for d in group], list(rest))
                          for rest, group in others)
        return Part(title, main, detail, voiced, chrome, listener=listener, brief=brief)
    if lead[0].preview:
        who = listeners_name(receivers) or "가상 마이크"
        detail = f"최종 입력 듣기가 켜져 있어 {who}에 가는 소리도 함께 듣습니다."
    elif voiced:
        detail = "내 목소리를 튠을 거쳐 바로 듣습니다."
    else:
        detail = "내 목소리는 듣지 않습니다."
    return Part(title, main, detail, voiced, chrome, listener=listener, brief=brief)


def _also_heard(devices, words) -> str:
    """One sentence for devices that hear something else than the part's title device:
    MiniFuse 1 Start에서는 내 목소리만 듣습니다."""
    where = f"{devices[0]}{also(devices[0])} {devices[-1]}" if len(devices) > 1 else devices[0]
    if not words:
        return f"{where}에서는 아무 소리도 듣지 않습니다."
    what = ", ".join(words)
    return f"{where}에서는 {what}{'만' if len(words) == 1 else obj(what)} 듣습니다."


RECORD_ROWS = ("게임 소리", "팀원 목소리", "내 목소리", "Chrome", "다른 앱과 알림")
# Windows' own capture switches (GameDVR AudioCaptureEnabled, MicrophoneCaptureEnabled), as
# platforms' saved_settings reads them: 켜짐, 꺼짐 or 미확인. Before they are read, and while
# the registry cannot say, the prediction follows the page's picks alone.
CAPTURE_UNKNOWN = ("미확인", "미확인")
# A platform whose screen recording takes a microphone and no app's sound (macOS) reads its
# sound as this: only what reaches the picked microphone is in the video.
MIC_ONLY = "마이크만"
NO_APP_SOUND = "화면 기록은 앱 소리를 직접 담지 않습니다."
CAPTURE_AUDIO_OFF = say("Windows 캡처에서 소리가 꺼져 있습니다.")
CAPTURE_MIC_OFF = say("Windows 캡처에서 마이크가 꺼져 있습니다.")
CAPTURE_FIX = say("녹화 소리의 Windows 캡처 설정에서 켜세요.")


def capture_off(saved, mic):
    """The Windows capture switch that keeps the picks out of a recording, as its sentence
    ("" when none does): the sound first, as Windows has no microphone in a video without
    it; the microphone only when a 녹화 마이크 is picked."""
    audio_saved, mic_saved = saved
    if audio_saved == "꺼짐":
        return CAPTURE_AUDIO_OFF
    if mic_saved == "꺼짐" and mic != "off":
        return CAPTURE_MIC_OFF
    return ""


def record_rows(all_audio, mic, voice, chrome, chat, local=False, silent=False,
                saved=CAPTURE_UNKNOWN):
    """core.gamebar.preview for the picks on 녹화 소리, held to what Windows itself captures
    (saved: the two capture switches). With the sound off nothing is recorded; with the
    microphone off nothing reaches the video through it, the virtual mic included. A silent
    pick (녹음할 오디오: 없음) keeps its own reason: it asks for what Windows does anyway."""
    if silent:
        return preview(all_audio, mic, voice, chrome, chat, local, silent)
    if saved[0] == MIC_ONLY:
        _, team, me, browser, _ = preview(False, mic, voice, chrome, chat, local)
        out = ("제외", NO_APP_SOUND)
        through_cable = chat == "browser" and chrome and mic == "cable"
        return (out, team if through_cable else out, me,
                browser if browser[0] == "포함" else out, out)
    off = capture_off(saved, mic)
    if off == CAPTURE_AUDIO_OFF:
        return (("제외", off),) * len(RECORD_ROWS)
    rows = preview(all_audio, "off" if saved[1] == "꺼짐" else mic, voice, chrome, chat, local)
    if off and rows[2][0] == "제외":
        rows = (*rows[:2], ("제외", off), *rows[3:])
    return rows


def record_part(rows, audio, mic, off="") -> Part:
    """What a Game Bar recording will hold, from record_rows (one (tag, reason) per
    RECORD_ROWS) for the picks on 녹화 소리 (audio: 녹음할 오디오, mic: 녹화 마이크, as that
    page names them); off: the Windows capture switch that keeps them out (capture_off)."""
    tags = dict(zip(RECORD_ROWS, (tag for tag, _ in rows), strict=True))
    sure = [name for name, tag in tags.items() if tag == "포함"]
    maybe = [name for name, tag in tags.items() if tag not in ("포함", "제외")]
    main = ", ".join(sure) or "담길 소리 없음"
    basis = f"녹화 소리 설정을 따릅니다. 녹음할 오디오: {audio}, 녹화 마이크: {mic}."
    if off:
        basis = f"{off} {CAPTURE_FIX}"
    elif maybe:
        basis = f"{', '.join(maybe)}도 담길 수 있습니다. " + basis
    return Part("녹화에 담길 소리", main, basis, tags["내 목소리"] == "포함", tags["Chrome"] == "포함",
                "amber" if off else "quiet", listener=NO_LISTENER[2], brief=brief_list(sure))
