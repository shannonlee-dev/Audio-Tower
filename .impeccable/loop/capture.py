"""impeccable-loop capture for Audio Tower: render each view offscreen to PNG.

Usage: sh .impeccable/loop/capture.sh <out-dir> [WxH ...]  (runs this under .venv-win)
Writes <out-dir>/<view>-<W>x<H>.png for map, mixer (fake engine host), video, studio, keyfind. Uses test fakes: no real
audio devices are opened and no settings are written.
"""

import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from PySide6.QtWidgets import QApplication  # noqa: E402

out = Path(sys.argv[1] if len(sys.argv) > 1 else "loop-shots")
sizes = [tuple(int(n) for n in s.split("x")) for s in (sys.argv[2:] or ["1840x940", "1280x760"])]
out.mkdir(parents=True, exist_ok=True)

app = QApplication([])
from audio_tower.qtui import kit, theme  # noqa: E402
from audio_tower.ui import controller  # noqa: E402
from test_recorder import FakeAudio  # noqa: E402

theme.apply(app)
folder = Path(tempfile.mkdtemp())


def pump(seconds=0.4):
    t = time.monotonic()
    while time.monotonic() - t < seconds:
        app.processEvents()


patches = [patch("audio_tower.qtui.dialogs.notice")]
for target, value in (("desktop_folder", folder), ("settings_file", folder / "prefs.json")):
    try:
        patches.append(patch(f"audio_tower.platforms.windows.desktop.{target}", return_value=value))
        patches[-1].start()
        patches[-1].stop()
    except Exception:
        patches.pop()
for p in patches:
    p.start()

root = kit.Root()
rec = controller.RecorderApp(root, FakeAudio())
root.setMinimumSize(1, 1)
root.show()
pump(1.0)
desk = rec.console


def show_mixer():
    """App mixer over a fake engine host (same shape as tests/test_screen_capture.py)."""
    from types import SimpleNamespace

    from audio_tower.platforms.windows.booster import Controls

    def session(key, name, out, pct, playing, muted=False):
        return {"Key": key, "Name": name, "Output": out, "Percent": pct,
                "Muted": muted, "Playing": playing}

    controls = Controls()
    controls.boost("chrome", 150)
    host = SimpleNamespace(controls=controls, mixer=True, set_active=lambda *a, **k: None, state={
        "Output": {"Name": "헤드폰 (MiniFuse 1)"}, "Sink": {"Name": "스피커"},
        "SinkCandidates": [{"Id": "spk", "Name": "스피커"}],
        "Apps": [{"Key": "chrome", "IsBoosting": True}],
        "Sessions": [session("chrome", "Chrome", "헤드폰 (MiniFuse 1)", 40, True),
                     session("teams", "Teams", "헤드폰 (MiniFuse 1)", 80, True),
                     session("player", "Windows Media Player Legacy", "JBL Tour Pro 3", 65, False),
                     session("system", "시스템 소리", "헤드폰 (MiniFuse 1)", 30, False, True)]})
    saved, desk.host = desk.host, host
    try:
        desk.show_mixer()
        pump()
    finally:
        desk.host = saved


views = [("map", desk.show_map), ("mixer", show_mixer), ("video", desk.show_video),
         ("studio", desk.show_studio), ("keyfind", desk.show_keyfind)]
for w, h in sizes:
    root.resize(w, h)
    for name, show in views:
        show()
        pump()
        path = out / f"{name}-{w}x{h}.png"
        root.grab().save(str(path))
        print(path)
rec.shutdown()
