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
    1: Preset("스냅", "목표 음에 빠르게 붙어 음이 바뀌는 순간이 또렷해요.", VER1, MAX),
    3: Preset("에코", "음정을 강하게 고정하고 딜레이로 끝음을 반복해요.", VER3, MAX),
    4: Preset("노튠", "부른 음정을 그대로 살려요. 믹스를 켜면 음색과 잔향만 다듬어요.", VER3, OFF),
    5: Preset("그립", "스치는 음은 건너뛰고 새 음절은 짧게 꺾어 모음에 단단히 붙여요. 자동은 A Major / F# Minor 음계예요.",
              GRIP, ON, default_key=(9, False), built_in_mix=True),
    7: Preset("글라이드", "음을 밀어 올릴 때는 부드럽게 흐르고 끝에서 음정을 잡아 줘요.", GLIDE, ON, built_in_mix=True),
    9: Preset("클린", "믹스 없이 모음의 음정만 잡고 빠른 말끝은 풀어 줘요. 자동은 Eb Major / C Minor예요.",
              CLEAN, ON, default_key=(3, False)),
}


def version_label(version):
    preset = PRESETS[version]
    return f"VER{version} {preset.name}" if preset.strength else preset.name
