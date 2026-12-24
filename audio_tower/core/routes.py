"""Separate Windows playback sessions from explicit sends to VB-CABLE."""

from ..words import say
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Routes:
    local: bool
    direct: bool
    other: tuple[str, ...]
    peak: float
    receivers: tuple[str, ...] | None
    playback: tuple[tuple[str, ...], ...]
    booster: str


# The virtual cable's two ends, by the start of their device names (lower case). VB-CABLE on
# Windows. A platform whose cable is named otherwise adds it once at start (macOS: BlackHole,
# one device that is both ends).
CABLE_SINKS = ["cable input", "cable in 16"]
CABLE_SOURCES = ["cable output"]


def add_cable(prefix):
    """Also read devices named prefix... as the virtual cable, both of its ends."""
    prefix = prefix.lower()
    for ends in (CABLE_SINKS, CABLE_SOURCES):
        if prefix not in ends:
            ends.append(prefix)


def is_cable(name):
    # The cable's playback side: the virtual mic's input, never a place to listen.
    return name.lower().startswith(tuple(CABLE_SINKS))


def is_cable_source(name):
    # The cable's recording side: the virtual mic voice chat listens to.
    return name.lower().startswith(tuple(CABLE_SOURCES))


# EndpointFormFactor (mmdeviceapi.h): what Windows knows is plugged into an output.
SPEAKERS, LINE_LEVEL, HEADPHONES, HEADSET, HANDSET, SPDIF, DISPLAY = 1, 2, 3, 5, 6, 8, 9
LISTENERS = {SPEAKERS: "스피커", HEADPHONES: "이어폰", HEADSET: "헤드셋", HANDSET: "수화기",
             DISPLAY: "모니터", SPDIF: "디지털", LINE_LEVEL: "라인 출력"}
# Built-in and virtual devices have no container of their own.
NO_CONTAINER = ("", "00000000-0000-0000-0000-000000000000", "00000000-0000-0000-ffff-ffffffffffff")
AUDIBLE_PEAK = 1e-3  # -60 dBFS on the endpoint meter


def device_title(row):
    """A node title from Windows' properties, not from parsing the endpoint name: the hardware
    ("JBL Tour Pro 3"), except for one cable of a shared chip (HDMI, S/PDIF) where only the
    endpoint description tells the outputs apart ("LG ULTRAGEAR")."""
    # Windows numbers a second device of one model: "2- MiniFuse 1 Start".
    hardware = re.sub(r"^\d+-\s*", "", getattr(row, "hardware", "") or "")
    if hardware and getattr(row, "form", None) not in (SPDIF, DISPLAY):
        return hardware
    return getattr(row, "description", "") or row.name


# What the studio's output picker appends to a device's name (platforms' output_choices).
SAME_DEVICE, DEFAULT_MARK = " (마이크와 같은 장치)", " (기본)"
# Endpoint words worth shortening once the device's name leads: Main Left/Right -> Main L/R.
SHORT_WORDS = ((re.compile(r"\bLeft\s*/\s*Right\b", re.I), "L/R"),
               (re.compile(r"\bFront\s+Left\s*/\s*Front\s+Right\b", re.I), "Front L/R"))


def bare_name(label):
    """An output label without the picker's marks: the Windows endpoint name."""
    return label.removesuffix(SAME_DEVICE).removesuffix(DEFAULT_MARK)


def split_endpoint(name):
    """Windows writes an endpoint as "Endpoint(Device)", the device name itself sometimes with
    brackets of its own ("스피커(Realtek(R) Audio)") or cut short with no closing bracket by
    an old API ("Mic/Line/Inst 1-2(2- MiniFuse 1"). Returns (endpoint, device), device "" when
    there is none."""
    name = name.strip()
    if name.endswith(")"):
        depth = 0
        for i in range(len(name) - 1, -1, -1):
            depth += {")": 1, "(": -1}.get(name[i], 0)
            if depth == 0:
                if i == 0:
                    return name, ""
                return name[:i].strip(), name[i + 1:-1].strip()
        return name, ""
    if "(" in name and name.count("(") > name.count(")"):
        i = name.rfind("(")
        return name[:i].strip(), name[i + 1:].strip()
    return name, ""


def device_label(name, title=""):
    """An output as people name it: the device first, then which of its outputs, shortened.
    "Main Left/Right(2- MiniFuse 1 Start) (마이크와 같은 장치)" -> "MiniFuse 1 Start (Main L/R)";
    "헤드폰(JBL Tour Pro 3)" -> "JBL Tour Pro 3 (헤드폰)". title: Windows' own hardware name for
    it (device_title), when known, leads instead of the name in brackets. VB-CABLE keeps its
    endpoint names (CABLE Input, CABLE Output): those are what its guides say."""
    bare = bare_name(name or "")
    if is_cable(bare) or is_cable_source(bare):
        return bare
    endpoint, device = split_endpoint(bare)
    device = re.sub(r"^\d+-\s*", "", device)
    first = (title or device).strip()
    if not first:
        return bare
    if not device and not title:
        return bare
    rest = endpoint
    for pattern, short in SHORT_WORDS:
        rest = pattern.sub(short, rest)
    if not rest or rest.casefold() == first.casefold() or rest.casefold() in first.casefold():
        return first
    return f"{first} ({rest})"


@dataclass(frozen=True)
class Output:
    """One output endpoint as the map draws it."""
    name: str  # Windows friendly name: the key everywhere else
    title: str
    listener: str  # what is listened through: 이어폰, 스피커, ...
    level: float = 0
    muted: bool = False
    default: bool = False
    container: str = ""

    @property
    def sounding(self):
        return self.level > AUDIBLE_PEAK and not self.muted


def outputs(rows):
    """Every real output from the endpoint rows, keyed by name."""
    return {r.name: Output(r.name, device_title(r),
                           LISTENERS.get(getattr(r, "form", None), "출력"),
                           r.level, r.muted or getattr(r, "percent", None) == 0, r.default, getattr(r, "container", "") or "")
            for r in rows if not r.capture and not is_cable(r.name)}


def companion(mic, devices):
    """The output of the mic's own physical device (an interface, a headset), by ContainerId."""
    container = (getattr(mic, "container", "") or "").lower()
    if container in NO_CONTAINER:
        return ""
    return next((o.name for o in devices.values() if o.container.lower() == container), "")


def second_lane(local, other, devices, default="", partner=""):
    """The one more output drawn after Windows besides my voice's: Chrome playing elsewhere,
    else any output that is sounding (the Windows default first), else the Windows default,
    else the mic's own device. So whatever makes sound has a node."""
    sounding = sorted((o for o in devices.values() if o.sounding), key=lambda o: not o.default)
    for name in (*other, *(o.name for o in sounding), default, partner):
        if name in devices and name != local and not is_cable(name):
            return name
    return ""


def default_monitor_target(name, choices):
    """Match an endpoint to the monitor combo, whose startup default may have changed."""
    if not name or is_cable(name) or re.search(r"\bMiniFuse\s*1\b", name, re.I):
        return None
    return next((label for _, label in choices
                 if bare_name(label) == name), None)


def map_output(state, selected, available, default, monitoring):
    """The output drawn on the map: my voice's earphones while monitoring, otherwise live Chrome
    playback, otherwise the earphones picked for my voice (waiting), else the Windows default."""
    physical = [n for n in available if not is_cable(n)]
    if monitoring and selected in physical:
        return selected
    playback = routes(state, default)
    if playback.local and default in physical:
        return default
    for name in playback.other:
        if name in physical:
            return name
    if selected in physical:
        return selected
    return default if default in physical else ""


def routes(state, local_name, *, available=None):
    boosted = next((a for a in state.get("Apps") or []
                    if a["Key"] == "chrome" and a["IsBoosting"]), None)
    booster = ""
    if boosted:
        booster = say("Volume Booster")
        if percent := boosted.get("EffectivePercent"):
            booster += f" {percent}%"
    peak = 0.0
    outputs = set()
    for row in state.get("Chrome") or []:
        if row["Muted"]:
            continue
        name = row["Output"]
        if boosted and state.get("Output"):
            name = state["Output"]["Name"]
        if available is not None and name not in available:
            continue
        outputs.add(name)
        peak = max(peak, row["Peak"])
    if not outputs:
        booster = ""
    direct = {n for n in outputs if is_cable(n)}
    receivers = state.get("Receivers")
    if receivers is not None:
        # The local preview is drawn separately from external capture clients.
        receivers = [n for n in receivers if n.casefold() not in ("audiotower", "audio_tower", "speaking_recorder")]
    prefix = ("Chrome", booster, say("Windows")) if booster else ("Chrome", say("Windows"))
    playback = tuple(prefix + ((n, "가상 마이크") if is_cable(n) else (n,)) for n in sorted(outputs, key=lambda n: (n != local_name, n)))
    return Routes(local_name in outputs, bool(direct), tuple(sorted(outputs - direct - {local_name})),
                  peak, None if receivers is None else tuple(receivers),
                  playback, booster)



@dataclass(frozen=True)
class LiveRoutes:
    """Open destinations confirmed against the current Windows endpoint list."""
    local: str
    voice: bool
    chrome: bool
    preview: str
    mirror: str = ""


def live_routes(open_outputs, sharing, preview, physical, cable_available):
    listeners = [n for n in open_outputs if n in physical and not is_cable(n)]
    return LiveRoutes(
        listeners[0] if listeners else "",
        cable_available and any(is_cable(n) for n in open_outputs),
        cable_available and sharing,
        preview if cable_available and preview in physical else "",
        listeners[1] if len(listeners) > 1 else "",
    )


@dataclass(frozen=True)
class Lane:
    on: bool
    windows: bool
    muted: bool


def output_lane(out, *, voice, preview, chrome, muted=False):
    """A meter cannot identify the source of a local monitor or preview."""
    muted = muted or out.muted
    active = voice or preview or chrome or out.sounding
    windows = out.default or chrome or (out.sounding and not (voice or preview))
    return Lane(active and not muted, windows and not muted, muted)
