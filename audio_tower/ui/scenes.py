"""장면 on the console: read the setup the app is in (capture) and recall a saved one through
the calls the owner's own clicks make: the 마이크 popup, 장치 추가, the lines to 듣는 장치 and
가상 마이크, the 동시 듣기 branch, 앱 소리 출력's popup (the Windows default output), the
Chrome share switch and 녹화 소리's popups. A recalled scene therefore behaves exactly as
clicking it would, and the tune is never touched.

desk is the console (qtui.console.Console). Nothing here imports Qt, so the rules are tested
with a stand-in desk."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from ..words import say
from ..config import load_scenes, save_scenes
from ..core.routes import bare_name
from ..core.scenes import (
    SHORTCUTS,
    Scene,
    Setup,
    clean,
    from_data,
    name_problem,
    ordered,
    shortcut,
    to_data,
    unslotted,
    voice_step,
)
from .routing import listeners_name, obj, subject, toward


class Notice(str):
    """A sentence for the toolbar's notice that carries shorter forms of itself (brief), the
    point first, said in order when the whole does not fit beside the status at 1280; the
    whole is then the tooltip and what a screen reader hears. It is the whole sentence as a
    str, so it compares and joins as one."""

    brief: tuple = ()

    def __new__(cls, text: str, *brief: str):
        notice = super().__new__(cls, text)
        notice.brief = tuple(b for b in brief if b and b != text)
        return notice


def few(names) -> str:
    """Names for a short notice: one or two as they are, more as the first and how many
    others (마이크 외 2개)."""
    names = list(names)
    return ", ".join(names) if len(names) <= 2 else f"{names[0]} 외 {len(names) - 1}개"


# Why a scene is not recalled now, by the controller's state: a take is never interrupted.
REFUSED = {
    "loading": "장치 목록을 읽는 중이라",
    "starting": "녹음 중이라",
    "recording": "녹음 중이라",
    "saving": "녹음을 저장하는 중이라",
    "tuning": "녹음에 튠을 적용하는 중이라",
}
# What a scene waiting to be finished (its device came back) waits for, by the same states.
WAIT = {
    "loading": "장치 목록을 다 읽으면",
    "starting": "녹음이 끝나면",
    "recording": "녹음이 끝나면",
    "saving": "녹음을 저장하면",
    "tuning": "튠 적용이 끝나면",
}
# A part of a scene, as the notice names it when it could not be applied.
PARTS = {"mic": "마이크", "voice": "목소리 송출", "local": "듣는 장치", "mirror": "동시 듣기",
         "app_output": "앱 소리 출력", "share": "Chrome 공유", "record": "녹화 소리 설정"}
CABLE = "가상 마이크"  # the device a scene sends to, named as its card names it
UNSAVED = Notice("설정 파일에 쓸 수 없어 장면이 이번 실행에만 남습니다.", "장면이 이번 실행에만 남습니다.")
KEYFIND_STOPPED = Notice("Chrome 공유를 켜려고 키 찾기 분석을 멈췄습니다.", "키 찾기 분석을 멈췄습니다.")


def voice_route(desk) -> str:
    """Where my voice goes now: off, local, cable or both (core.scenes.VOICE)."""
    app = desk.app
    if not app.monitor_on:
        return "off"
    if app.dual:
        return "both"
    return "cable" if app.is_cable(desk.view.monitor_output.get()) else "local"


def capture(desk) -> Setup:
    """The setup the app is in now, as a scene would hold it."""
    app, v = desk.app, desk.view
    voice = voice_route(desk)
    mirror = app.mirror_output if voice == "local" else ""
    return Setup(mic=bare_name(v.mic.get()), voice=voice, local=bare_name(app.local_output or ""),
                 mirror=bare_name(mirror), share=bool(desk.stereo.active),
                 record=tuple(desk.record_picks()), app_output=desk.windows_default())


def held(setup: Setup, now: Setup) -> Setup:
    """setup as it holds against now: a scene that names no 앱 소리 출력 (one saved before it
    was kept) leaves the default output as it is, so any default output is in it."""
    return setup if setup.app_output else replace(setup, app_output=now.app_output)


# off: the mic stays on its own; the voice is only neither heard nor sent.
VOICE_WORDS = {"off": "듣지도 보내지도 않음", "local": "듣는 장치로 듣기", "cable": "가상 마이크로 보내기",
               "both": "듣고 가상 마이크로 보내기"}
RECORD_WORDS = ({"game": "선택한 앱만", "all": "모두", "none": "없음 (무음 영상)"},
                {"off": "꺼짐", "cable": "가상 마이크", "raw": "실제 마이크"},
                {"unknown": "잘 모름", "same": "앱 소리에 섞임", "separate": "별도 통화 앱",
                 "browser": "공유하는 Chrome 탭"})


def describe(setup: Setup, device=lambda name: name) -> list:
    """What a scene sets, as (part, words) rows; device(name) names a device for people."""
    local = device(setup.local) if setup.local else "없음"
    if setup.mirror:
        local += f", 동시 듣기 {device(setup.mirror)}"
    audio, mic, chat = (words[key] for words, key in zip(RECORD_WORDS, setup.record, strict=True))
    # The 녹화 소리 page's own part names; its 잘 모름 reads as 출처 모름 inside the line.
    chat = "모름" if setup.record[2] == "unknown" else chat
    record = (audio if setup.record[0] == "none"
              else f"{audio}, 녹화 마이크 {mic}, 상대방 목소리 출처 {chat}")
    return [("마이크", setup.mic or "없음"), ("내 목소리", VOICE_WORDS[setup.voice]),
            ("듣는 장치", local),
            ("앱 소리 출력", device(setup.app_output) if setup.app_output else "바꾸지 않음"),
            ("Chrome 공유", "켜짐" if setup.share else "꺼짐"), ("녹화 소리", record)]


# One part of a setup as the owner reads it, for what a recall would change and for what
# changed since one: (part, words for each value). Riskiest first: my voice to the virtual
# mic (what voice chat hears), the share, then what I hear (my voice, then the apps' sound
# on 앱 소리 출력), then the 녹화 소리 picks.
RECORD_PARTS = ("녹음할 오디오", "녹화 마이크", "상대방 목소리 출처")


def _on(value) -> str:
    return "켜짐" if value else "꺼짐"


def _parts(setup: Setup, device) -> list:
    """(key, part, words) for each part of setup, riskiest first."""
    record = [(f"record{i}", part, words[key].split(" (")[0])
              for i, (part, words, key) in enumerate(zip(RECORD_PARTS, RECORD_WORDS, setup.record,
                                                         strict=True))]
    return [("send", "가상 마이크로 목소리", _on(setup.voice in ("cable", "both"))),
            ("share", "Chrome 공유", _on(setup.share)),
            ("hear", "내 목소리 듣기", _on(setup.voice in ("local", "both"))),
            ("local", "듣는 장치", device(setup.local) if setup.local else "없음"),
            ("mirror", "동시 듣기", device(setup.mirror) if setup.mirror else "꺼짐"),
            ("app_output", "앱 소리", device(setup.app_output) if setup.app_output else "없음"),
            ("mic", "마이크", setup.mic or "없음"),
            *record]


def differences(scene: Setup, now: Setup, device=lambda name: name) -> list:
    """(key, part, the scene's words, the words now) for each part that differs, riskiest
    first. A part the scene leaves as it is (no mic or device named) is not a difference."""
    if not scene.mic:
        scene = replace(scene, mic=now.mic)
    if not scene.local:
        scene = replace(scene, local=now.local)
    scene = held(scene, now)
    return [(key, part, want, have) for (key, part, want), (_, _, have)
            in zip(_parts(scene, device), _parts(now, device), strict=True) if want != have]


def change_words(key, part, words, receivers=None) -> str:
    """One part as it would become: Chrome 공유 켜짐, 듣는 장치 JBL Tour Pro 3으로,
    앱 소리: JBL Tour Pro 3, 녹음할 오디오: 모두. My voice to the virtual mic names who hears
    it there now (Teams로 가는 목소리 꺼짐), the question before a load is whether it cuts
    my voice to them."""
    if key == "send":
        who = listeners_name(receivers) or "가상 마이크"
        return f"{who}{toward(who)} 가는 목소리 {words}"
    if key in ("local", "mic") or (key == "mirror" and words != "꺼짐"):
        return f"{part} {words}{toward(words)}"
    if key.startswith("record") or key == "app_output":
        return f"{part}: {words}"
    return f"{part} {words}"


def planned(desk, setup: Setup) -> tuple:
    """(the setup a recall of setup would leave now, the devices it would leave out), as
    recall works it out, without a click."""
    app, v = desk.app, desk.view
    now = capture(desk)
    gone, parts = [], []
    if setup.mic and setup.mic not in (bare_name(n) for n in v.mic["values"]):
        gone.append(setup.mic)
    if setup.local and _output(app, setup.local) is None:
        gone.append(setup.local)
        parts.append("local")
    if (setup.voice in ("cable", "both") or setup.share) and v.cable_index is None:
        gone.append(CABLE)
        parts.append("cable")
    if setup.mirror and _output(app, setup.mirror) is None:
        gone.append(setup.mirror)
        parts.append("mirror")
    if setup.app_output and setup.app_output not in desk.windows_outputs():
        _leave(gone, setup.app_output)
        parts.append("app_output")
    target = setup.without(*parts)
    target = replace(target, mic=now.mic if setup.mic in gone or not setup.mic else target.mic,
                     local=now.local if setup.local in gone or not setup.local else target.local,
                     app_output=now.app_output if "app_output" in parts else target.app_output)
    return target, tuple(gone)


def _leave(gone, name) -> None:
    """A device not connected, named once (my device is often also 앱 소리 출력)."""
    if name not in gone:
        gone.append(name)


def would_change(desk, setup: Setup, device=lambda name: name, receivers=None) -> list:
    """What recalling setup would change right now, as (words, risky): my voice leaving the
    virtual mic and a device not connected are risky (said in yellow). [] when nothing
    would change."""
    target, gone = planned(desk, setup)
    rows = [(change_words(key, part, want, receivers), key == "send" and want == "꺼짐")
            for key, part, want, _ in differences(target, capture(desk), device)]
    rows += [(f"{name}{subject(name)} 없어 일부 빠짐", True) for name in gone]
    return sorted(rows, key=lambda row: not row[1])  # stable: the risky ones lead


def drift_lines(desk, setup: Setup, device=lambda name: name) -> list:
    """What changed by hand since the scene, one line each: Chrome 공유: 장면은 켜짐, 지금 꺼짐."""
    return [f"{part}: 장면은 {want}, 지금 {have}"
            for _, part, want, have in differences(setup, capture(desk), device)]


def _output(app, name):
    """The monitor popup's label of a device known by its Windows name, None when absent."""
    return next((label for _, label in app.outputs
                 if bare_name(label) == name and not app.is_cable(label)), None)


def connected(desk, name) -> bool:
    """A device a recall named as not connected (a mic, an output or the virtual mic) is
    there now."""
    if name == CABLE:
        return desk.view.cable_index is not None
    return (name in (bare_name(n) for n in desk.view.mic["values"])
            or _output(desk.app, name) is not None or name in desk.windows_outputs())


@dataclass(frozen=True)
class Outcome:
    """What a recall could not do: the devices not connected (named), the parts that did
    not take, and whether 키 찾기 stopped listening for the share. meant is the setup the
    recall set out to leave once the parts needing those devices were left out."""

    gone: tuple = ()
    failed: tuple = ()
    keyfind: bool = False
    meant: Setup | None = field(default=None, compare=False)


def recall(desk, setup: Setup) -> Outcome:
    """Put the app in setup in the order a person would click it, each step through the
    console's or controller's own handler. A device that is not connected leaves out what
    needs it (my voice is never moved to a device the scene does not name) and the rest is
    applied. The order: the mic (it lists the outputs), my device, what frees the engine's
    second output (동시 듣기 off, the share off), my voice line by line, 동시 듣기, 앱 소리
    출력, the share, 녹화 소리. 앱 소리 출력 moves only the apps' sound (my voice plays on the
    devices named above whatever Windows' default is), so it comes once my voice is where the
    scene puts it, and before the share, so Chrome is on its device before its sound is sent.
    A scene that names no 앱 소리 출력 leaves it as it is. Expects the controller idle
    (SceneBook.recall checks)."""
    app, v = desk.app, desk.view
    gone, parts = [], []
    names = [bare_name(n) for n in v.mic["values"]]
    if setup.mic and setup.mic not in names:
        gone.append(setup.mic)
    elif setup.mic and bare_name(v.mic.get()) != setup.mic:
        v.mic.current(names.index(setup.mic))  # the 마이크 popup's choice
        v.mic.event_generate("<<ComboboxSelected>>")
    if setup.local:
        label = _output(app, setup.local)
        if label is None:
            gone.append(setup.local)
            parts.append("local")
        elif bare_name(app.local_output or "") != setup.local:
            app.choose_local(label)  # 장치 추가
    if (setup.voice in ("cable", "both") or setup.share) and v.cable_index is None:
        gone.append(CABLE)
        parts.append("cable")
    if setup.mirror and _output(app, setup.mirror) is None:
        gone.append(setup.mirror)
        parts.append("mirror")
    if setup.app_output and setup.app_output not in desk.windows_outputs():
        _leave(gone, setup.app_output)
        parts.append("app_output")
    target = setup.without(*parts)

    # Free the second output first: the lit 동시 듣기 branch's click, the share's switch.
    if app.mirror_output and bare_name(app.mirror_output) != target.mirror:
        app.restart_monitor()
    if desk.stereo.active and not target.share:
        desk.toggle_share()
    for _ in range(3):  # at most off -> local -> both -> cable, one line's click each
        now = voice_route(desk)
        step = voice_step(now, target.voice)
        if step is None:
            break
        if step == "stop":
            desk.stop_voice()
        else:
            desk.toggle_edge(step)
        if voice_route(desk) == now:
            break  # the click could not run (its own message says why)
    if target.mirror and voice_route(desk) == "local" and not app.mirror_output:
        index = next((i for i, label in app.outputs if bare_name(label) == target.mirror), None)
        if index is not None:
            app.restart_monitor(mirror=index)  # as 다시 켜기 brings 동시 듣기 back
    if ("app_output" not in parts and target.app_output
            and desk.windows_default() != target.app_output):
        desk.make_default(target.app_output)  # 앱 소리 출력's popup
    keyfind = False
    if target.share and not desk.stereo.active:
        # The share takes the DLL's one loopback: 키 찾기 stops listening first, as for a take.
        keyfind = bool(desk.release_loopback())
        desk.toggle_share()
    if tuple(desk.record_picks()) != tuple(target.record):
        desk.set_record(target.record)

    after = capture(desk)
    # What the scene meant to leave as it is (a device not connected) is not a failure.
    meant = replace(target, mic=after.mic if setup.mic in gone or not setup.mic else target.mic,
                    local=after.local if setup.local in gone or not setup.local else target.local,
                    app_output=after.app_output if "app_output" in parts else target.app_output)
    fits = held(meant, after)
    failed = tuple(part for part in ("mic", "voice", "local", "mirror", "app_output", "share",
                                     "record") if getattr(after, part) != getattr(fits, part))
    return Outcome(tuple(gone), failed, keyfind, meant)


def recalled_text(outcome: Outcome, done: str = "불러왔습니다") -> str:
    """The one sentence a recall leaves beside the toolbar's 장면 button, which names the
    scene ("" when all of it applied). done: 되돌렸습니다 for 불러오기 전으로 되돌리기.

    Short and outcome first, so it fits beside the status at 1280: what was left out and
    that the rest came in. Why (the device is not connected) stays on the 장면 button's
    tooltip while its "일부 빠짐" shows, after the notice has gone. Where the whole does not
    fit, its brief says the part that matters (목소리 송출만 못 바꿨습니다): 만 keeps that
    the rest came in."""
    if outcome.gone:
        what = ", ".join(outcome.gone)
        several = f"{few(outcome.gone)}만 빼고 {done}." if len(outcome.gone) > 1 else ""
        return Notice(f"{what} 빼고 {done}.", several, f"장치 {len(outcome.gone)}개만 빼고 {done}.")
    if outcome.failed:
        names = [PARTS[part] for part in outcome.failed]
        what = ", ".join(names)
        missed = "못 바꿨습니다" if done == "불러왔습니다" else f"못 {done}"
        return Notice(f"{what}{obj(what)} 바꾸지 못하고 나머지를 {done}.",
                      f"{few(names)}만 {missed}.", f"{len(names)}가지만 {missed}.")
    if outcome.keyfind:
        return KEYFIND_STOPPED
    return ""


@dataclass(frozen=True)
class Partial:
    """A recall that left parts out: the scene, what it then meant to leave, and the
    devices that were not connected."""

    name: str
    meant: Setup
    gone: tuple


@dataclass(frozen=True)
class Undo:
    """What 불러오기 전으로 되돌리기 puts back: the setup before a recall, the scene that
    was active then (and its left-out parts), and the setup the recall left, which must
    still be what the app is in."""

    name: str
    before: Setup
    active: str
    partial: Partial | None
    after: Setup


@dataclass(frozen=True)
class Removed:
    """What 되돌리기 puts back after a 삭제 or a 덮어쓰기, done at once without a question:
    the scene as it was (name, setup and slot), and the book's active scene, left-out parts
    and recall to take back as they were then."""

    kind: str  # "delete" or "overwrite"
    scene: Scene
    active: str
    partial: Partial | None
    undo: Undo | None


@dataclass(frozen=True)
class Finished:
    """A partial recall completed once its devices came back: the scene, the devices that
    came back, and what the app was in before and after (for the board's marks)."""

    name: str
    back: tuple
    before: Setup
    after: Setup
    text: str


class SceneBook:
    """The saved scenes, each in its own slot (Ctrl+Shift+1 to 4) or with no number, the one
    last recalled or saved, and the file they live in (song-settings.json's "scenes").
    self.scenes is kept in the menu's order (core.scenes.ordered)."""

    def __init__(self, path):
        self.path = path
        data = load_scenes(path) if path else []
        self.scenes: list[Scene] = from_data(data)
        self.active = ""  # the scene last recalled or saved; "" for none
        self.partial: Partial | None = None  # the active scene's last recall left parts out
        self.undo: Undo | None = None  # the last recall, while it can be taken back
        self.removed: Removed | None = None  # the last 삭제 or 덮어쓰기, while it can be undone
        if unslotted(data):
            self._store()  # the old file's order becomes the slots, written once

    def names(self) -> list[str]:
        return [scene.name for scene in self.scenes]

    def scene(self, name) -> Scene | None:
        return next((s for s in self.scenes if s.name == name), None)

    def index(self, name) -> int:
        return self.names().index(name)

    def slots(self) -> list:
        """The four slots in order: the scene in each, None while it is empty."""
        held = {s.slot: s for s in self.scenes if s.slot}
        return [held.get(slot) for slot in range(1, SHORTCUTS + 1)]

    def free_slot(self) -> int:
        """The first empty slot, which a new scene takes; 0 when all four are taken."""
        return next((i for i, s in enumerate(self.slots(), 1) if s is None), 0)

    def _put(self, scenes) -> None:
        self.scenes = ordered(scenes)

    def _store(self) -> str:
        try:
            save_scenes(self.path, to_data(self.scenes))
        except OSError:
            return UNSAVED  # kept for this run
        return ""

    def _check(self, name, keep="") -> str:
        problem = name_problem(name, self.names(), keep)
        if problem:
            raise ValueError(problem)
        return clean(name)

    def add(self, name, setup: Setup) -> str:
        """Save setup under a new name in the first empty slot (none when all four are
        taken: it is listed after the numbered ones); it becomes the active scene. Returns a
        note when the file could not be written ("" saved). ValueError: a name problem."""
        name = self._check(name)
        self._put([*self.scenes, Scene(name, setup.without(), self.free_slot())])
        self.active, self.partial, self.removed = name, None, None
        return self._store()

    def overwrite(self, name, setup: Setup) -> str:
        """The scene takes the setup now, keeping its name and slot; 되돌리기 (restore)
        puts the old setup back."""
        old = self.scene(name)
        self.removed = Removed("overwrite", old, self.active, self.partial, self.undo)
        self.scenes[self.index(name)] = replace(old, setup=setup.without())
        self.active, self.partial = name, None
        return self._store()

    def rename(self, name, new) -> str:
        index = self.index(name)
        new = self._check(new, keep=name)
        self.scenes[index] = replace(self.scenes[index], name=new)
        if self.active == name:
            self.active = new
        if self.partial and self.partial.name == name:
            self.partial = replace(self.partial, name=new)
        if self.undo and self.undo.name == name:
            self.undo = replace(self.undo, name=new)
        if self.undo and self.undo.active == name:
            self.undo = replace(self.undo, active=new)
        self.removed = None
        return self._store()

    def delete(self, name) -> str:
        """Delete a scene at once: its slot stays empty (no other scene changes number) and
        되돌리기 (restore) puts it back as it was, in its slot."""
        scene = self.scene(name)
        self.removed = Removed("delete", scene, self.active, self.partial, self.undo)
        self._put([s for s in self.scenes if s.name != name])
        if self.active == name:
            self.active, self.partial = "", None
        if self.undo and name in (self.undo.name, self.undo.active):
            self.undo = None  # it would put back, or name, a scene that is gone
        return self._store()

    def restore(self) -> str:
        """되돌리기 after a 삭제 or a 덮어쓰기: the scene exactly as it was (name, setup,
        slot), and what was active then. Any other change to the scenes (a save, a rename,
        new slots) ends the offer first, so its name and slot are free."""
        removed, self.removed = self.removed, None
        if removed is None:
            return ""
        if removed.kind == "delete":
            self._put([*self.scenes, removed.scene])
        else:
            self.scenes[self.index(removed.scene.name)] = removed.scene
        self.active, self.partial, self.undo = removed.active, removed.partial, removed.undo
        return self._store()

    def arrange(self, slots, rest) -> str:
        """New slots: slots holds a name or None for each of the four, rest the scenes with
        no number in their order; every scene once."""
        names = [n for n in slots if n] + list(rest)
        if len(slots) != SHORTCUTS or sorted(names) != sorted(self.names()):
            raise ValueError("the names must be the scenes' own")
        number = {n: i for i, n in enumerate(slots, 1) if n}
        self.scenes = ordered([replace(self.scene(n), slot=number.get(n, 0)) for n in names])
        self.removed = None
        return self._store()

    def refused(self, desk, name) -> str:
        """Why the scene cannot be recalled now ("" when it can)."""
        why = REFUSED.get(desk.app.state, "")
        return Notice(f"{why} ‘{name}’{obj(name)} 불러오지 않았습니다.", f"{why} 불러오지 않았습니다.",
                      "장면을 불러오지 않았습니다.") if why else ""

    def in_slot(self, slot) -> str:
        """The name of the scene in a slot ("" while it is empty)."""
        scene = self.slots()[slot - 1] if 1 <= slot <= SHORTCUTS else None
        return scene.name if scene else ""

    def recall_slot(self, desk, slot) -> str:
        """Ctrl+Shift+N: the scene in that slot; an empty slot says so."""
        name = self.in_slot(slot)
        if not name:
            return f"{shortcut(slot) or say(f'Ctrl+Shift+{slot}')}에 저장된 장면이 없습니다."
        return self.recall(desk, name)

    def recall(self, desk, name) -> str:
        """Recall a scene by name; the sentence to show ("" when all of it applied)."""
        refused = self.refused(desk, name)
        if refused:
            return refused
        scene = self.scene(name)
        before, prior = capture(desk), (self.active, self.partial)
        self.active = scene.name
        outcome = recall(desk, scene.setup)
        self.partial = Partial(scene.name, outcome.meant, outcome.gone) if outcome.gone else None
        after = capture(desk)
        # Taken back through the same clicks: offered while the app is as the recall left it.
        self.undo = Undo(scene.name, before, *prior, after) if after != before else None
        return recalled_text(outcome)

    def undoable(self, desk) -> str:
        """The scene whose recall 불러오기 전으로 되돌리기 would take back ("" for none): the
        last recall, while nothing was changed by hand since. A change drops it for good."""
        if self.undo and capture(desk) != self.undo.after:
            self.undo = None
        return self.undo.name if self.undo else ""

    def take_back(self, desk) -> str:
        """Put back the setup from before the last recall, through the same clicks, and the
        scene that was active then; the sentence to show ("" when all of it went back)."""
        if not self.undoable(desk):
            return ""
        why = REFUSED.get(desk.app.state, "")
        if why:
            return f"{why} 되돌리지 않았습니다."
        undo, self.undo = self.undo, None
        outcome = recall(desk, undo.before)
        self.active, self.partial = undo.active, undo.partial
        return recalled_text(outcome, "되돌렸습니다")

    def _active(self):
        return next((s for s in self.scenes if s.name == self.active), None)

    def state(self, desk):
        """(name, matches): the active scene and whether the app is still in it (as far as
        its last recall could take it; missing says what it left out); ("", False) with none
        active."""
        scene = self._active()
        if scene is None:
            return "", False
        now = capture(desk)
        return scene.name, now == held(scene.setup, now) or bool(self._left_out(scene, now))

    def _left_out(self, scene, now) -> tuple:
        partial = self.partial
        if (partial and partial.name == scene.name and now == self._meant(scene, now)
                and now != held(scene.setup, now)):
            return partial.gone
        return ()

    def _meant(self, scene, now) -> Setup:
        """What the active scene's partial recall meant to leave, as it holds against now.
        Windows often makes a device the default output as it connects: 앱 소리 출력 on the
        scene's own device is no change by hand."""
        meant = held(self.partial.meant, now)
        if now.app_output and now.app_output == scene.setup.app_output:
            meant = replace(meant, app_output=now.app_output)
        return meant

    def drift(self, desk, device=lambda name: name) -> list:
        """What changed by hand since the active scene, one line each ([] while the app is
        still in it): against what its last recall could set, when it left parts out."""
        scene = self._active()
        if scene is None:
            return []
        partial = self.partial
        now = capture(desk)
        setup = self._meant(scene, now) if partial and partial.name == scene.name else scene.setup
        if now == held(setup, now):
            return []
        return drift_lines(desk, setup, device)

    def missing(self, desk) -> list:
        """(device, connected now) for what the active scene's last recall left out, while
        the app is still as that recall left it; [] otherwise. A device that came back is
        listed (connected True) only until finish() can complete the scene: during a take."""
        scene = self._active()
        if scene is None:
            return []
        return [(name, connected(desk, name)) for name in self._left_out(scene, capture(desk))]

    def returned(self, desk) -> list:
        """The devices the active scene's last recall left out that are connected now, also
        after a change by hand (when finish() leaves the scene as it is)."""
        partial = self.partial
        if partial is None or partial.name != self.active or self._active() is None:
            return []
        return [name for name in partial.gone if connected(desk, name)]

    def finish(self, desk) -> Finished | None:
        """Complete a partial recall once a device it left out is connected again: the same
        recall, through the same handlers, only while nothing was changed by hand since
        (missing() still lists it) and never during a take (it waits for the take to end).
        A recall to take back keeps pointing to the setup before the first, partial load."""
        back = [name for name, there in self.missing(desk) if there]
        if not back or REFUSED.get(desk.app.state):
            return None
        scene = self._active()
        before = capture(desk)
        kept = self.undo if self.undo and self.undo.name == scene.name and self.undo.after == before else None
        outcome = recall(desk, scene.setup)
        self.partial = Partial(scene.name, outcome.meant, outcome.gone) if outcome.gone else None
        after = capture(desk)
        self.undo = replace(kept, after=after) if kept else None
        what = ", ".join(back)
        # The brief says what came in first; the device that came back is the tooltip's.
        if outcome.gone:
            text = Notice(f"{what}{subject(what)} 연결되어 ‘{scene.name}’의 그 부분을 불러왔습니다.",
                          f"{few(back)} 부분을 불러왔습니다.", "장면의 일부를 더 불러왔습니다.")
        else:
            text = Notice(f"{what}{subject(what)} 연결되어 ‘{scene.name}’{obj(scene.name)} 마저 불러왔습니다.",
                          f"‘{scene.name}’{obj(scene.name)} 마저 불러왔습니다.", "장면을 마저 불러왔습니다.")
        if outcome.failed and not outcome.gone:
            text = recalled_text(outcome)
        return Finished(scene.name, tuple(back), before, after, text)
