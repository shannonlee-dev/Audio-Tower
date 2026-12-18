"""Public listening versions and their fixed settings in the existing DSP."""
from dataclasses import dataclass

from .native import CLEAN, GLIDE, GRIP, MAX, OFF, ON, VER1, VER3


@dataclass(frozen=True)
class Preset:
    name: str
    description: str
    engine: int
    strength: int
    default_key: tuple[int, bool] | None = None
    built_in_mix: bool = False

    def use_mix(self, switch: bool) -> bool:
        return self.built_in_mix or (self.engine != CLEAN and switch)


PRESETS = {
    1: Preset("스냅", "목표 음에 빠르게 붙어 음이 바뀌는 순간이 또렷합니다.", VER1, MAX),
    3: Preset("에코", "음정을 강하게 고정하고 딜레이로 끝음을 반복합니다.", VER3, MAX),
    4: Preset("원음", "부른 음정을 그대로 살립니다. 믹스를 켜면 음색과 잔향만 다듬습니다.", VER3, OFF),
    5: Preset("그립", "스치는 음은 건너뛰고 새 음절은 짧게 꺾어 모음에 단단히 붙입니다. 자동은 A Major / F# Minor 음계입니다.",
              GRIP, ON, default_key=(9, False), built_in_mix=True),
    7: Preset("글라이드", "음을 밀어 올릴 때는 부드럽게 흐르고 끝에서 음정을 잡아 줍니다.", GLIDE, ON, built_in_mix=True),
    9: Preset("클린", "믹스 없이 모음의 음정만 잡고 빠른 말끝은 풀어 줍니다. 자동은 Eb Major / C Minor입니다.",
              CLEAN, ON, default_key=(3, False)),
}


def version_label(version):
    preset = PRESETS[version]
    return f"VER{version} {preset.name}" if preset.strength else preset.name


def with_mix(name):
    """A sound's name with 믹스 joined by the particle Korean wants after it: VER1 스냅과 믹스,
    원음과 믹스, 내 목소리와 믹스."""
    last = name[-1:]
    closed = "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 != 0
    return f"{name}{'과' if closed else '와'} 믹스"
