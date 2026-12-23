"""장면 (scenes): a named setup the owner saves and recalls in one action.

A scene holds where sound goes, never how the voice sounds: the microphone, the devices my
voice is heard on (the first 듣는 장치 row and 동시 듣기), where my voice is sent (듣는 장치,
가상 마이크 or both), the Chrome share, 녹화 소리's three picks and the Windows default output
(앱 소리 출력: where Chrome and the other apps play). The tune (preset, beat key, 원음, 믹스)
is not part of it, so recalling a scene never changes the tune.

Devices are kept by their Windows names without the pickers' marks (" (기본)"), so a scene
still finds a device after Windows moves its default. This module only describes; reading
the state and recalling it through the app's own clicks is ui.scenes.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ..words import say

MAX_NAME = 20  # characters: the toolbar's button and the menu stay one width
# Four slots, Ctrl+Shift+1 to Ctrl+Shift+4. A scene owns its slot: deleting another scene
# never moves it, and a slot left empty stays empty until a new scene or the owner fills it.
SHORTCUTS = 4

# Where my voice goes: nowhere (마이크 꺼짐), the device I hear it on, the virtual mic, both.
VOICE = ("off", "local", "cable", "both")
# 녹화 소리's picks, as keys in the order its popups list them.
RECORD_AUDIO = ("game", "all", "none")      # 녹음할 오디오
RECORD_MIC = ("off", "cable", "raw")        # 녹화 마이크
RECORD_CHAT = ("unknown", "same", "separate", "browser")  # 상대방 목소리 출처
RECORD_DEFAULT = (RECORD_AUDIO[0], RECORD_MIC[0], RECORD_CHAT[0])


@dataclass(frozen=True)
class Setup:
    """What a scene sets; equal setups mean the app is in that scene."""

    mic: str = ""          # the microphone ("" = none known)
    voice: str = "off"     # one of VOICE
    local: str = ""        # the device my voice is heard on (듣는 장치's first row)
    mirror: str = ""       # 동시 듣기: one more device my voice is heard on, "" for none
    share: bool = False    # Chrome 공유 to the virtual mic
    record: tuple = RECORD_DEFAULT  # 녹화 소리: (녹음할 오디오, 녹화 마이크, 상대방 목소리 출처)
    # 앱 소리 출력: the Windows default output by its Windows name. "" (a scene saved before
    # it was kept, or with no list read) leaves the default output as it is.
    app_output: str = ""

    def without(self, *parts: str) -> Setup:
        """This setup with the parts that cannot run now left out: "local" (its device is
        gone: my voice is no longer heard there), "cable" (no virtual mic: nothing is sent
        and no share), "mirror" (no 동시 듣기)."""
        voice = self.voice
        if "local" in parts:
            voice = {"local": "off", "both": "cable"}.get(voice, voice)
        if "cable" in parts:
            voice = {"cable": "off", "both": "local"}.get(voice, voice)
        share = self.share and "cable" not in parts
        # 동시 듣기 is a second output of my voice on its own: the virtual mic (sent, or the
        # share) holds that output, as clicking 동시 듣기 then only switches the device.
        mirror = "" if "mirror" in parts or voice != "local" or share else self.mirror
        return replace(self, voice=voice, mirror=mirror, share=share)


@dataclass(frozen=True)
class Scene:
    name: str
    setup: Setup
    slot: int = 0  # its Ctrl+Shift number, 1 to SHORTCUTS; 0 for none


def clean(name) -> str:
    """A name as it is kept: one line, single spaces, no spaces at the ends."""
    return " ".join(str(name).split())


def name_problem(name, names, keep: str = "") -> str:
    """Why a name cannot be used ("" when it can). keep is the scene being renamed, which
    may keep its own name or change only its letter case."""
    name = clean(name)
    if not name:
        return "이름을 입력하세요."
    if len(name) > MAX_NAME:
        return f"이름은 {MAX_NAME}자까지 쓸 수 있습니다."
    if any(other.casefold() == name.casefold() and other != keep for other in names):
        return "같은 이름의 장면이 있습니다. 다른 이름을 쓰세요."
    return ""


def shortcut(slot: int) -> str:
    """The keys of a slot (1 to SHORTCUTS); "" for a scene with no number (slot 0)."""
    return say(f"Ctrl+Shift+{slot}") if 1 <= slot <= SHORTCUTS else ""


def ordered(scenes) -> list:
    """Scenes as the menu lists them: the numbered ones by their number, then the ones with
    no number in the order they were saved."""
    return sorted(scenes, key=lambda s: (not s.slot, s.slot))


def voice_step(current: str, target: str):
    """The next click on the way from one voice route to another, as the owner would click:
    "stop" (마이크 끄기), "local" (the line to 듣는 장치) or "virtual" (the line to 가상
    마이크); None once there. With the mic on, one line's click adds or removes that side,
    so a switch of side goes through both (local -> both -> cable)."""
    if current == target:
        return None
    if target == "off":
        return "stop"
    if current == "off":
        return "virtual" if target == "cable" else "local"
    if current == "local":
        return "virtual"
    if current == "cable":
        return "local"
    return "virtual" if target == "local" else "local"


def to_data(scenes) -> list:
    """Scenes as JSON-ready dicts, each with its slot (0 for no number)."""
    return [{"name": s.name, "slot": s.slot, "mic": s.setup.mic, "voice": s.setup.voice,
             "local": s.setup.local, "mirror": s.setup.mirror, "share": s.setup.share,
             "record": dict(zip(("audio", "mic", "chat"), s.setup.record, strict=True)),
             "app_output": s.setup.app_output}
            for s in scenes]


def unslotted(data) -> bool:
    """A file from before the slots: scenes kept in order, the order giving the shortcuts.
    from_data gives its first four scenes the slots 1 to 4 in that order."""
    items = [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
    return bool(items) and not any("slot" in item for item in items)


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _pick(value, choices) -> str:
    return value if value in choices else choices[0]


def from_data(data) -> list:
    """Scenes read back from to_data's form, in the menu's order (ordered). An entry that is
    not a scene is skipped, a value it does not know takes its default, a name already taken
    (or too long) is not loaded twice, and a slot already taken (or not 1 to 4) leaves the
    scene with no number: a hand-edited file never breaks the menu or loses a scene. A file
    from before the slots (unslotted) gives its first four scenes 1 to 4 in its order."""
    old = unslotted(data)
    scenes: list[Scene] = []
    for item in data if isinstance(data, list) else ():
        if not isinstance(item, dict):
            continue
        name = clean(_text(item.get("name")))
        if name_problem(name, [s.name for s in scenes]):
            continue
        record = item.get("record") if isinstance(item.get("record"), dict) else {}
        setup = Setup(
            mic=_text(item.get("mic")),
            voice=_pick(item.get("voice"), VOICE),
            local=_text(item.get("local")),
            mirror=_text(item.get("mirror")),
            share=item.get("share") is True,
            record=(_pick(record.get("audio"), RECORD_AUDIO), _pick(record.get("mic"), RECORD_MIC),
                    _pick(record.get("chat"), RECORD_CHAT)),
            app_output=_text(item.get("app_output")))
        slot = item.get("slot") if not old else len(scenes) + 1
        taken = {s.slot for s in scenes}
        if type(slot) is not int or not 1 <= slot <= SHORTCUTS or slot in taken:
            slot = 0
        scenes.append(Scene(name, setup.without(), slot))
    return ordered(scenes)
