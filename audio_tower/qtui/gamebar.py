"""녹화 소리: Xbox Game Bar setup and the sound a recording should carry, as a Settings-style
page of grouped lists. Never simulate Game Bar keystrokes."""

from __future__ import annotations

from ..words import say
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ..ui.routing import (
    CAPTURE_AUDIO_OFF,
    CAPTURE_UNKNOWN,
    ENGINE_DETAIL,
    MIC_ONLY,
    NO_CABLE,
    NO_ENGINE,
    blockers,
    capture_off,
    cause_tone,
    record_rows,
    routing,
)
from . import theme
from .app_mixer import (
    INSET,
    LEAD,
    Code,
    Elided,
    Glyph,
    Text,
    footnote,
    group_line,
    paint_tag,
    section,
    settings_page,
    tag,
)
from .kit import Combo, Group, Marks, Switch, hand_keyboard, pill

PAGE_STYLE = f"""
QLabel#Key {{
  background: {theme.RAISED}; color: {theme.TEXT};
  border: 1px solid {theme.HOVER}; border-bottom: 2px solid {theme.mix(theme.BG, theme.RAISED, .3)};
  border-radius: 5px; padding: 0 7px; font-size: 12px; font-weight: 500;
}}
"""

# How each predicted state reads (app_mixer.tag_style): tinted with the row's role when the
# sound is in the video, grey when it is not, yellow for anything the owner has to check
# (확인 필요, 포함 가능, 중복 주의).
TAG_OF = {"포함": "in", "제외": "out"}
SAVED_VALUES = ("켜짐", "꺼짐", "미확인")
SEND_NOTE = "두 스위치는 음성 채팅에도 즉시 반영됩니다.\nChrome 안의 통화와 알림도 함께 전달됩니다."
# The five predicted sources: title, what names it (a code shared with the 소리 길 cards, or a
# glyph where the sound has no code), and its role colour.
SOURCES = (("게임 소리", "game", theme.CHROME), ("팀원 목소리", "team", theme.CHROME),
           ("내 목소리", "V", theme.VOICE), ("Chrome", "C", theme.CHROME),
           ("다른 앱과 알림", "bell", theme.CHROME))
SHORTCUTS = ((("Win", "G"), "설정 확인"), (("Win", "Alt", "R"), "녹화 시작과 종료"),
             (("Win", "Alt", "M"), "녹화 중 마이크 전환"))
CONTROL_WIDTH = 300  # the condition popups, one width so their left edges line up
# The guide's note while a Windows capture switch keeps the picks out of the video.
AUDIO_NOTE = say("Windows 캡처에서 소리가 꺼져 있어 영상에 소리가 담기지 않습니다.")
MIC_NOTE = say("Windows 캡처에서 마이크가 꺼져 있어 녹화 마이크 소리가 담기지 않습니다.")
# 내 목소리's line while 녹화 마이크 is 꺼짐: the row follows that pick.
VOICE_FOLLOWS = "녹화 마이크 설정을 따릅니다."


def saved_text(audio, mic):
    # Windows' own two switches (GameDVR AudioCaptureEnabled, MicrophoneCaptureEnabled), read
    # as what Windows captures, beside the "Windows 캡처 설정" button that opens them: a
    # setting of a different kind from the page's per-recording picks (녹음할 오디오, 녹화 마이크).
    if audio == MIC_ONLY:
        return "마이크 소리만"
    return f"소리 {audio}, 마이크 {mic}"


def _press(button):
    """Run a view button: kit.Action and Tk buttons invoke(), a QPushButton click()s."""
    (getattr(button, "invoke", None) or button.click)()


def key(text):
    """One keycap, as macOS draws a key: a raised rounded key with a deeper bottom edge."""
    label = QLabel(text)
    label.setObjectName("Key")
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setFixedHeight(24)
    label.setMinimumWidth(26)
    return label


def keycaps(keys):
    """A shortcut as separate keycaps; a screen reader hears it as Win + G."""
    holder = QWidget()
    line = QHBoxLayout(holder)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(4)
    for name in keys:
        line.addWidget(key(name))
    holder.setAccessibleName(" + ".join(keys))
    return holder


def send_note(voice, chrome):
    """The words under the two send switches, given what keeps each off (""): one reason for
    the pair, on the notes' scale: the engine red, a device to connect amber."""
    if voice and chrome:
        # Both off: the same cause, or a busy recorder that blocks both (Chrome's reason).
        reason = text = chrome
    elif voice:
        reason, text = voice, "내 목소리를 보낼 수 없습니다. " + voice
    elif chrome:
        reason, text = chrome, "Chrome 소리를 보낼 수 없습니다. " + chrome
    else:
        return {"text": SEND_NOTE, "tone": "quiet"}
    return {"text": text, "tone": cause_tone(reason)}


class GameBar:
    def __init__(self, desk):
        self.desk = desk
        self.frame, self.scroller, column = settings_page(PAGE_STYLE)

        # 녹화 조건: the three popups change nothing in Game Bar or Windows; they only feed the
        # prediction below (and its guide line), so the footnote says that.
        section(column, "녹화 조건", first=True)
        group = Group()

        def choice(title, values):
            row, line = group_line(group)
            line.addWidget(Text(title), 1)
            box = Combo()
            box.setAccessibleName(title)
            box.configure(values=values)
            box.current(0)
            box.setFixedWidth(CONTROL_WIDTH)
            box.bind("<<ComboboxSelected>>", lambda _: self.update())
            line.addWidget(box)
            box.row = row  # where F1's guide marks it (Console.land)
            return box

        self.mode = choice("녹음할 오디오", ("게임", "모두 (다른 앱과 시스템 포함)", "없음 (무음 영상)"))
        self.mic = choice("녹화 마이크", ("꺼짐", say("가상 마이크 (CABLE Output)"), "실제 마이크 (원본)"))
        self.chat = choice("팀원 목소리 출처",
                           ("잘 모름", "게임 소리에 섞여 있음", "별도 통화 앱", "공유하는 Chrome 탭"))
        column.addWidget(group)
        column.addSpacing(8)
        column.addWidget(footnote(say("Xbox Game Bar 녹화를 준비합니다. Game Bar에서 고른 것과 같게 "
                                  "맞추면 아래에 녹화될 소리를 보여 줍니다.")))

        # 영상에 들어갈 소리: the predicted soundtrack, one source per row. Every row keeps
        # one height; only its words and tints change.
        section(column, "영상에 들어갈 소리")
        group = Group()
        self.rows = []
        self.source_rows = []  # the row widgets, as SOURCES orders them
        self.line_badges, self.marks = {}, {}
        for index, (title, mark, color) in enumerate(SOURCES):
            if len(mark) == 1:
                lead = Code(mark, color, LEAD, title)
                self.line_badges[index] = lead
            else:
                lead = Glyph(mark, color, name=title)
                self.marks[index] = lead
            source_row, line = group_line(group, lead)
            self.source_rows.append(source_row)
            name = Text(title)
            name.setFixedWidth(108)
            line.addWidget(name)
            reason = Elided(tone="quiet")
            line.addWidget(reason, 1)
            state = tag()
            line.addWidget(state)
            self.rows.append((state, reason))
        column.addWidget(group)
        column.addSpacing(8)
        # What to set in Game Bar: the two settings as separate labels, then what to check.
        guide = QHBoxLayout()
        guide.setContentsMargins(INSET, 0, INSET, 0)
        guide.setSpacing(6)
        guide.addWidget(Text(say("Game Bar에서 확인"), tone="quiet", size=12))
        self.guide_audio = Text("", size=12, weight="semibold")
        guide.addWidget(self.guide_audio)
        guide.addWidget(Text("/", tone="quiet", size=12))
        self.guide_mic = Text("", size=12, weight="semibold")
        guide.addWidget(self.guide_mic)
        guide.addStretch(1)
        column.addLayout(guide)
        column.addSpacing(4)
        # On the notes' one severity scale: quiet for guidance, amber only when the pick
        # has something the owner must check (the virtual mic, a mic held by this app, a
        # Windows capture switch that is off). Beside it, while a capture switch keeps the
        # picks out, the button that opens it; the line keeps the button's room either way,
        # so it coming and going moves nothing.
        warn = QHBoxLayout()
        warn.setContentsMargins(0, 0, INSET, 0)
        warn.setSpacing(12)
        self.warning = footnote()
        warn.addWidget(self.warning, 1, Qt.AlignmentFlag.AlignVCenter)
        self.capture_help = pill(say("Windows 캡처 설정"), self.open_settings)
        policy = self.capture_help.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.capture_help.setSizePolicy(policy)
        self.capture_help.hide()
        warn.addWidget(self.capture_help, 0, Qt.AlignmentFlag.AlignVCenter)
        column.addLayout(warn)
        # What Windows captures (sound, microphone) until the registry is read.
        self.captured = CAPTURE_UNKNOWN

        # Windows 캡처: what Windows itself captures, and the way to its settings.
        section(column, say("Windows 캡처"))
        group = Group()
        _row, line = group_line(group)
        line.addWidget(Text(say("Game Bar가 담는 소리와 마이크")), 1)
        # Filled from the registry when the page opens and every 3 s after. It keeps the room
        # of its longest reading, so a changed value never moves the button beside it.
        self.saved = Text("", tone="quiet", tabular=True)
        self.saved.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.saved.ensurePolished()  # the stylesheet's font is the one it paints with
        metrics = QFontMetrics(self.saved.font())
        self.saved.setMinimumWidth(max(metrics.horizontalAdvance(saved_text(a, m))
                                       for a in SAVED_VALUES for m in SAVED_VALUES) + 2)
        line.addWidget(self.saved)
        self.settings_button = pill(say("Windows 캡처 설정"), self.open_settings)
        line.addWidget(self.settings_button)
        column.addWidget(group)

        # 가상 마이크로 보내는 소리: the two sends as switches, named as the 소리 길 cards
        # name them; the M code is tinted while anything goes to the virtual mic.
        self.map_button = pill("소리 길에서 장치와 음량 조절", desk.show_map)
        self.send_badge = Code("M", theme.VIRTUAL, 20, "가상 마이크로 가는 소리")
        section(column, "가상 마이크로 보내는 소리", self.map_button, lead=self.send_badge)
        group = Group()
        self.voice_code = Code("V", theme.VOICE, LEAD, "내 목소리")
        _row, line = group_line(group, self.voice_code)
        line.addWidget(Text("내 목소리"), 1)
        self.voice = Switch(action=self.toggle_voice, label_left=False)
        self.voice.setAccessibleName("내 목소리를 가상 마이크로 보내기")
        line.addWidget(self.voice)
        self.chrome_code = Code("C", theme.CHROME, LEAD, "Chrome")
        _row, line = group_line(group, self.chrome_code)
        # Named as the 소리 길 card names the same switch (desk.toggle_share).
        line.addWidget(Text("Chrome 공유"), 1)
        self.chrome = Switch(action=desk.toggle_share, label_left=False)
        self.chrome.setAccessibleName("Chrome 공유")
        self.chrome.setToolTip("Chrome 소리를 가상 마이크로 보냅니다")
        line.addWidget(self.chrome)
        for switch in (self.voice, self.chrome):
            switch.setFixedWidth(44)  # the track and its focus ring, no room for words
        column.addWidget(group)
        column.addSpacing(8)
        # Under the switches: what they do, or what keeps them off; beside it, while
        # VB-CABLE is missing, the same install guide the 소리 길 card opens. The line keeps
        # its room, so the guide coming and going moves nothing.
        notes = QHBoxLayout()
        notes.setContentsMargins(0, 0, INSET, 0)
        notes.setSpacing(12)
        self.send_note = note = footnote(SEND_NOTE)
        note.setMinimumHeight(note.sizeHint().height())
        notes.addWidget(note, 1, Qt.AlignmentFlag.AlignTop)
        self.cable_help = QWidget()
        help_row = QHBoxLayout(self.cable_help)
        help_row.setContentsMargins(0, 0, 0, 0)
        help_row.addWidget(pill(say("VB-CABLE 설치 안내"), lambda: desk.cable_guide()))
        self.cable_help.hide()
        notes.addWidget(self.cable_help, 0, Qt.AlignmentFlag.AlignTop)
        column.addLayout(notes)

        # 게임으로 돌아가서: the Game Bar shortcuts as keycaps.
        section(column, "게임으로 돌아가서")
        group = Group()
        for keys, what in getattr(getattr(desk, "services", None), "record_shortcuts", None) or SHORTCUTS:
            _row, line = group_line(group)
            line.addWidget(Text(what), 1)
            line.addWidget(keycaps(keys))
        column.addWidget(group)
        column.addStretch(1)
        # What F1's guide points at, marked as a scene's load marks 소리 길 (land).
        self.flash = Marks(self.frame)

    def land(self, keyed=False):
        """F1's 녹화에 팀원 목소리가 안 담겨요 opened this page: 팀원 목소리 출처 and the 팀원
        목소리 row it decides are marked in apps blue (팀원 목소리's colour on this page), so
        the eye lands on them; chosen from the keyboard, the popup takes the keyboard."""
        team = self.source_rows[1]
        self.scroller.ensureWidgetVisible(team, 0, 24)
        self.scroller.ensureWidgetVisible(self.chat.row, 0, 24)
        self.flash.play({(self.chat.row, None): theme.CHROME, (team, None): theme.CHROME})
        if keyed:
            hand_keyboard(self.chat)

    @staticmethod
    def _tag(label, text, role="chrome"):
        paint_tag(label, TAG_OF.get(text, "check"), text, role)

    def show_saved(self, audio, mic):
        """What Windows stored for Game Bar audio and microphone capture; the prediction
        holds to it from the next update."""
        self.captured = (audio, mic)
        self.saved.configure(text=saved_text(audio, mic))

    def open_settings(self):
        try:
            self.desk.services.open_settings("gaming-gamedvr")
        except (OSError, AttributeError):
            self.desk.app.show_warning("캡처 설정", say("Windows 설정 → 게임 → 캡처를 직접 여세요."))

    def toggle_voice(self):
        app, v = self.desk.app, self.desk.view
        if routing(self.desk).live.voice:
            if app.dual and app.state == "idle":
                app.toggle_destination(True)
                return
            self.desk.stop_voice()
            return
        if app.state != "idle" or v.cable_index is None:
            return
        if app.monitor_on:
            app.toggle_destination(True)
        else:
            _press(v.cable_button)
            if v.monitor_output.current() == v.cable_index:
                self.desk.toggle_voice()

    def update(self, snapshot=None):
        desk, v, app = self.desk, self.desk.view, self.desk.app
        all_audio = self.mode.current() == 1
        silent = self.mode.current() == 2
        self.mic.configure(state="disabled" if silent else "readonly")
        self.chat.configure(state="disabled" if silent else "readonly")
        mic = ("off", "cable", "raw")[self.mic.current()]
        chat = ("unknown", "same", "separate", "browser")[self.chat.current()]
        snapshot = snapshot or routing(desk)
        live = snapshot.live.voice
        voice = snapshot.voice and not snapshot.cable_muted
        chrome = snapshot.music and not snapshot.cable_muted
        local = snapshot.local
        idle = app.state == "idle"
        why = blockers(desk, snapshot)
        self.voice.show_state(live, live or (idle and snapshot.available and v.cable_index is not None),
                              why=why["virtual"])
        self.chrome.show_state(snapshot.live.chrome, desk.stereo.active or (
            idle and snapshot.available and app.native_audio), why=why["share"])
        self.voice_code.paint(bool(live))
        self.chrome_code.paint(bool(snapshot.live.chrome))
        said = send_note(why["virtual"] if not self.voice.isEnabled() else "",
                         why["share"] if not self.chrome.isEnabled() else "")
        self.send_note.configure(**said)
        tip = ENGINE_DETAIL if NO_ENGINE in said["text"] else ""
        if self.send_note.toolTip() != tip:
            self.send_note.setToolTip(tip)
        missing_cable = NO_CABLE in said["text"]
        if self.cable_help.isHidden() == missing_cable:
            self.cable_help.setVisible(missing_cable)
        off = "" if silent else capture_off(self.captured, mic)
        result = record_rows(all_audio, mic, voice, chrome, chat, local, silent, self.captured)
        for index, ((state, reason), (label, detail)) in enumerate(zip(self.rows, result, strict=True)):
            color = SOURCES[index][2]
            self._tag(state, label, color)
            if index == 2 and mic == "off" and label == "제외" and not off:
                # The guide line under the rows says the mic pick (녹화 마이크: 꺼짐) and the
                # 제외 tag carries it: the row says where that comes from, not the pick again.
                detail = VOICE_FOLLOWS
            reason.configure(text=detail)
            # A code or glyph is tinted while its sound is (or may be) in the video, grey
            # when it is left out or not known; a screen reader hears the tag's words.
            lead = self.line_badges.get(index) or self.marks[index]
            lead.paint(label not in ("제외", "확인 필요"))
            if lead.accessibleDescription() != label:
                lead.setAccessibleDescription(label)
        # The virtual mic's code is tinted while something is sent to it.
        self.send_badge.paint(bool(voice or chrome))
        source = ("꺼짐", say("CABLE Output"), "실제 마이크")[self.mic.current()]
        audio = f"녹음할 오디오: {self.mode.get().split(' (')[0]}"
        note = say("10초 시험 녹화 후 Win + G 갤러리에서 실제 소리를 확인하세요.")
        tone = "quiet"
        if silent:
            audio, source = "녹음할 오디오: 없음", "꺼짐"
            note = "무음 녹화와 별개로 가상 마이크 송출은 계속됩니다."
        elif off:
            note, tone = AUDIO_NOTE if off == CAPTURE_AUDIO_OFF else MIC_NOTE, "amber"
        elif mic == "cable":
            tone = "amber"
            if not snapshot.available or snapshot.cable_muted:
                note = say("CABLE Output의 연결, 음소거, 음량을 먼저 확인하세요.")
            elif not (voice or chrome):
                note = "현재 가상 마이크로 보내는 소리가 없습니다."
            else:
                note = say("Game Bar 입력이 CABLE Output인지 확인하세요. 기본 마이크와 다를 수 있습니다.")
        elif mic == "raw" and app.monitor_on and app.monitor.using_native:
            note, tone = "마이크를 Audio Tower가 독점 중이면 원본 녹음이 안 될 수 있습니다.", "amber"
        if self.captured[0] == MIC_ONLY:
            audio = "앱 소리: 담지 않음"
        self.guide_audio.configure(text=audio)
        self.guide_mic.configure(text=f"녹화 마이크: {source}")
        self.warning.configure(text=note, tone=tone)
        if self.capture_help.isHidden() == bool(off):
            self.capture_help.setVisible(bool(off))
