"""Public listening versions and their fixed settings in the existing DSP."""
from dataclasses import dataclass

from .native import CLEAN, GLIDE, GRIP, MAX, OFF, ON, STAGE, VER1, VER2, VER3


@dataclass(frozen=True)
class Preset:
    name: str
    description: str
    engine: int
    strength: int
    built_in_mix: bool = False
    # 비트 키 자동: the DLL finds the key in the singing (chromatic until then); otherwise the
    # preset tunes chromatically until a key is chosen.
    finds_key: bool = False
    # The sound in two or so plain words: the 녹음실 button's second line, under the name
    # (the VER code is in its tooltip). 원음 has no button, so none.
    sound: str = ""

    def use_mix(self, switch: bool) -> bool:
        return self.built_in_mix or (self.engine != CLEAN and switch)

    @property
    def always_mixed(self) -> bool:
        """Mixed whatever the 믹스 switch says: a built-in mix, or a tuning VER3, whose own
        chain already is the mix (the DLL skips a second one: ta_tune.cpp mixing())."""
        return self.built_in_mix or (self.engine == VER3 and self.strength != OFF)

    @property
    def mix_switch(self) -> bool:
        """The 믹스 switch changes this preset's sound (스냅, 자연 and 원음 only)."""
        return not self.always_mixed and self.engine != CLEAN


# Every version the studio plays. 4 원음 (DRY) is no tune: the studio shows it as its own
# switch over the tune presets (TUNES), which are the rest.
PRESETS = {
    1: Preset("스냅", "목표 음에 빠르게 붙어 음이 바뀌는 순간이 또렷합니다.", VER1, MAX, finds_key=True,
              sound="빠르게 딱"),
    2: Preset("자연", "음정만 살짝 맞추고 비브라토는 그대로 둡니다. 튠 티가 거의 나지 않습니다.", VER2, ON,
              sound="티 안 나게"),
    3: Preset("에코", "음정을 강하게 고정하고 딜레이로 끝음을 반복합니다.", VER3, MAX,
              sound="끝음 메아리"),
    4: Preset("원음", "부른 음정을 그대로 살립니다. 믹스를 켜면 음색과 잔향만 다듬습니다.", VER3, OFF),
    5: Preset("그립", "스치는 음은 건너뛰고 새 음절은 짧게 꺾어 모음에 단단히 붙입니다. 음계는 부르는 음에서 찾습니다.",
              GRIP, ON, built_in_mix=True, finds_key=True, sound="음절마다 꺾임"),
    7: Preset("글라이드", "음을 밀어 올릴 때는 부드럽게 흐르고 끝에서 음정을 잡아 줍니다.", GLIDE, ON, built_in_mix=True,
              sound="흐르다 붙음"),
    8: Preset("무대", "음을 로봇처럼 평평하게 고정하고, 작고 긴 잔향을 깔아 무대에서 부르는 소리를 냅니다. "
              "음계는 부르는 음에서 찾습니다.", STAGE, ON, built_in_mix=True, finds_key=True,
              sound="로봇, 긴 잔향"),
    9: Preset("플로우", "랩과 노래가 섞인 곡에 맞습니다. 길게 부르는 모음만 음정을 잡고 말하듯 움직이는 부분은 "
              "보정을 풀어 줍니다. 믹스는 넣지 않습니다. 음계는 부르는 음에서 찾습니다.", CLEAN, ON, finds_key=True,
              sound="랩은 그대로"),
}
DRY = 4
TUNES = [version for version in PRESETS if version != DRY]


# What keeps the 믹스 switch off, when it would change nothing: its tooltip while it is off.
MIX_NEEDS_PRESET = "스냅, 자연 또는 원음을 켜면 믹스를 켜고 끌 수 있습니다."
MIX_ALWAYS = "이 모드는 믹스가 항상 들어갑니다."
MIX_NEVER = "플로우는 믹스 없이 음정만 잡습니다."


def mix_state(version, on, switch):
    """The 믹스 switch for the running preset: (what it shows, why it is off). why is "" while
    the switch changes the sound; then it shows the saved value. Off, it shows what really
    happens (mixed or not) for a running preset, the saved value while no preset runs."""
    preset = PRESETS[version]
    if not on:
        return switch, MIX_NEEDS_PRESET
    if preset.mix_switch:
        return switch, ""
    if preset.always_mixed:
        return True, MIX_ALWAYS
    return False, MIX_NEVER


def version_code(version):
    """The preset's VER code (VER1), "" for 원음: the quiet second word beside its name."""
    return f"VER{version}" if PRESETS[version].strength else ""


def version_label(version):
    """The preset as one line of text: its own name first, the VER code after (스냅 VER1),
    as the 녹음실 preset buttons set them; 원음 has no code."""
    code = version_code(version)
    return f"{PRESETS[version].name} {code}" if code else PRESETS[version].name


def with_mix(name):
    """A sound's name with 믹스 joined by the particle Korean wants after it: 스냅 VER1과 믹스,
    자연 VER2와 믹스, 원음과 믹스, 내 목소리와 믹스. A digit is read as Korean reads it."""
    last = name[-1:]
    closed = ("가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 != 0) or last in "013678"
    return f"{name}{'과' if closed else '와'} 믹스"
