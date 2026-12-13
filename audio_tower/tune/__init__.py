"""Pitch correction ("튠") through the native vocal-tune-engine DLL.

Live monitoring and saved takes share the same DSP. Public listening versions
are defined in presets.py. Native engine IDs and strengths belong to the DLL.
"""

from .native import (
    MAX,
    OFF,
    ON,
    VER1,
    VER2,
    VER3,
    AutoTune,
    available,
)
from .notes import NOTE_NAMES, SOLFEGE, describe_pitch, note_label, notes_name, scale_notes
from .render import apply_to_take, tune_file

__all__ = [
    "MAX", "OFF", "ON", "VER1", "VER2", "VER3", "AutoTune",
    "available", "NOTE_NAMES", "SOLFEGE", "describe_pitch", "note_label",
    "notes_name", "scale_notes", "apply_to_take", "tune_file",
]
