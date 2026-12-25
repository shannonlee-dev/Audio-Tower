"""앱 마이크: which microphone each app gets, as the platform reports it and the map shows it."""

from dataclasses import dataclass

from ..words import say
from .routes import is_cable_source

DEFAULT_MIC = say("Windows 기본")  # the app follows the system's default microphone
GONE_MIC = "연결 안 된 장치"  # the microphone picked for the app is unplugged
# Always asked about while they run: a browser shows no session until a page uses sound.
BROWSERS = ("chrome", "msedge")
# Audio Tower itself (the final listen opens the virtual mic) and Windows' own hosts.
NOT_APPS = frozenset(("audiotower", "audio_tower", "speaking_recorder", "volumebooster.consolehost",
                      "audiodg", "svchost", "system", "[system process]", "@system"))


@dataclass(frozen=True)
class AppMic:
    """One running app: the microphone picked for it (an endpoint ID, "" for the default),
    the microphones it holds open now, and whether the pick still waits for the app."""
    mic: str = ""
    open: tuple = ()
    pending: bool = False


@dataclass(frozen=True)
class MicRow:
    """An AppMic in names: what a row of the 앱 마이크 card shows."""
    key: str
    name: str
    mic: str = DEFAULT_MIC
    open: tuple = ()
    pending: bool = False

    @property
    def virtual(self):
        """It hears the virtual mic now: only an open microphone counts, never the pick."""
        return any(is_cable_source(name) for name in self.open)

    @property
    def waiting(self):
        """The virtual mic is picked for it, and it has no microphone open."""
        return not self.open and is_cable_source(self.mic)


def mic_rows(state, devices, name):
    """state: app key -> AppMic; devices: endpoint ID -> name; name(key): the app's name. The
    browsers first, then by name: a pick or an opened microphone never reorders the rows."""
    rows = [MicRow(key, name(key), devices.get(app.mic, GONE_MIC) if app.mic else DEFAULT_MIC,
                   tuple(devices[i] for i in app.open if i in devices), app.pending)
            for key, app in state.items()]
    return tuple(sorted(rows, key=lambda r: (r.key not in BROWSERS, r.name.casefold())))


def fitted(rows, slots):
    """The rows a card with that many slots shows, in their order: when there are more, the
    ones in use or with a pick of their own stay, then the first ones."""
    if len(rows) <= slots:
        return tuple(rows)
    first = sorted(rows, key=lambda r: (not r.open, r.mic == DEFAULT_MIC))[:slots]
    return tuple(r for r in rows if r in first)
