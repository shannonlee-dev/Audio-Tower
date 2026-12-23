"""The macOS stand-in for the Windows volume engine (booster.AudioHost): the same controls and
the same state, read from Core Audio on a worker thread.

- Sessions: the apps Core Audio lists as doing output, by app (apps.app_of).
- An app's volume, mute and boost: macOS has no per-app volume, so an app whose gain is not
  100% is tapped muted and played again on its own output device at that gain (up to 400%).
  No spare device is involved and nothing else is muted.
- Chrome's routes, the apps recording from the virtual cable (Receivers) and the levels of
  the two outputs the console watches (Local, Cable).
"""

from __future__ import annotations

import json
import threading

from ...core.routes import is_cable_source
from . import apps, coreaudio
from .endpoints import uid_of


class Controls:
    """What the mixer asked for; the worker takes it on its next pass."""

    def __init__(self, on_change=lambda: None, store=None):
        self._on_change = on_change
        self.apps = {}  # key -> {"Enabled": True, "Percent": boost}, as the Windows engine's
        self.sink = None  # unused on macOS: a boost plays on the app's own device
        self.volumes = {}  # key -> [percent, muted]
        self._lock = threading.Lock()
        # Windows remembers each app's volume and mute itself; here the app does, in a file.
        # Boosts are not kept: they end with the app, as on Windows.
        self._store = store
        self._saved = None
        if store is not None:
            try:
                kept = json.loads(store.read_text(encoding="utf-8"))
                self.volumes = {str(key): [max(0, min(100, int(value[0]))), bool(value[1])]
                                for key, value in kept.items()}
            except (OSError, ValueError, TypeError, IndexError, AttributeError):
                self.volumes = {}
            self._saved = self._kept()

    def _kept(self):
        return {key: list(value) for key, value in sorted(self.volumes.items()) if value != [100, False]}

    def save(self):
        """Write the volumes if they changed (the worker calls this between passes)."""
        if self._store is None:
            return
        with self._lock:
            kept = self._kept()
        if kept == self._saved:
            return
        try:
            self._store.parent.mkdir(parents=True, exist_ok=True)
            temp = self._store.with_suffix(".tmp")
            temp.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
            temp.replace(self._store)
            self._saved = kept
        except OSError:
            pass  # the volumes still hold for this run

    def session(self, key, percent=None, muted=None):
        with self._lock:
            volume = self.volumes.setdefault(key, [100, False])
            if percent is not None:
                volume[0] = max(0, min(100, int(percent)))
            if muted is not None:
                volume[1] = bool(muted)
        self._on_change()

    def boost(self, key, percent):
        with self._lock:
            if percent == 100:
                self.apps.pop(key, None)
            else:
                self.apps[key] = {"Enabled": True, "Percent": percent}
        self._on_change()

    def configure(self, sink=None, reset=False):
        with self._lock:
            self.sink = sink
            if reset:
                self.apps.clear()
        self._on_change()

    def gains(self):
        """key -> gain for every app that is not at plain 100%."""
        with self._lock:
            found = {}
            for key in self.volumes.keys() | self.apps.keys():
                percent, muted = self.volumes.get(key, (100, False))
                boost = self.apps.get(key, {}).get("Percent", 100)
                gain = 0.0 if muted else percent / 100 * boost / 100
                if gain != 1.0:
                    found[key] = gain
            return found

    def volume(self, key):
        with self._lock:
            return tuple(self.volumes.get(key, (100, False)))


class AudioHost:
    def __init__(self, store=None):
        self.wake = threading.Event()
        self.controls = Controls(self.wake.set, store)
        self.interval = .22
        self.targets = (None, None)
        self.mixer = False
        self.state = {}
        self.stop = threading.Event()
        self._taps = {}  # key -> (tap, pids, device uid)
        self._errors = {}
        self._seen = {}  # key -> (name, last output name): apps that played since the app began
        self.worker = threading.Thread(target=self._run, name="Audio controls", daemon=True)
        self.worker.start()

    def set_active(self, active):
        interval = .22 if active else 2.0
        if interval != self.interval:
            self.interval = interval
            if active:
                self.wake.set()

    def _scan(self):
        devices = {d["uid"]: d for d in coreaudio.devices()}
        default = next((d for d in devices.values() if d["default_output"]), None)
        default_name = default["name"].strip() if default else ""
        found = {}  # key -> dict(name, pids, playing, output uid)
        receivers = set()
        for process in coreaudio.processes():
            if apps.own(process):
                continue
            key, name, _bundle = apps.app_of(process)
            if process["input"] and any(is_cable_source(devices[u]["name"]) for u in process["inputs"]
                                        if u in devices):
                receivers.add(name)
            if not process["output"] and key not in self._seen and key not in self._taps:
                continue
            app = found.setdefault(key, dict(name=name, pids=set(), playing=False, uid=""))
            app["pids"].add(process["pid"])
            if process["output"]:
                app["playing"] = True
                app["uid"] = next((u for u in process["outputs"] if u in devices), app["uid"])
        return devices, default, default_name, found, sorted(receivers)

    def _apply(self, found, default):
        """Open, retune or close the gain taps so each app plays at what the mixer asked."""
        wanted = self.controls.gains()
        for key in list(self._taps):
            tap, pids, uid = self._taps[key]
            app = found.get(key)
            target = (app["uid"] if app and app["uid"] else uid)
            if key not in wanted or app is None or app["pids"] != pids or target != uid or not tap.alive():
                tap.close()
                del self._taps[key]
        for key, gain in wanted.items():
            app = found.get(key)
            if app is None or not app["pids"]:
                continue
            if key not in self._taps:
                uid = app["uid"] or (default["uid"] if default else "")
                if not uid:
                    continue
                try:
                    tap = coreaudio.Tap.of_processes(sorted(app["pids"]), mute=True, play=uid)
                except OSError as exc:
                    self._errors[key] = str(exc)
                    continue
                self._errors.pop(key, None)
                self._taps[key] = (tap, set(app["pids"]), uid)
            self._taps[key][0].set_gain(gain)
        coreaudio.METERS.leave_out(pid for _tap, pids, _uid in self._taps.values() for pid in pids)

    def _state(self):
        devices, default, default_name, found, receivers = self._scan()
        self._apply(found, default)
        sessions, engine, chrome = [], [], []
        for key, app in found.items():
            output = devices[app["uid"]]["name"].strip() if app["uid"] in devices else ""
            name, last = self._seen.get(key, (app["name"], default_name))
            output = output or last
            self._seen[key] = (app["name"], output)
            percent, muted = self.controls.volume(key)
            boost = self.controls.apps.get(key, {}).get("Percent", 100)
            boosting = boost != 100 and key in self._taps
            sessions.append(dict(Key=key, Name=app["name"], Percent=percent, Muted=muted,
                                 Playing=app["playing"], Output=output))
            engine.append(dict(Key=key, DisplayName=app["name"], IsPlaying=app["playing"],
                               EffectivePercent=boost if boosting else None, IsBoosting=boosting,
                               Error=self._errors.get(key)))
            if key == "chrome" and app["playing"]:
                tap = self._taps.get(key)
                # Core Audio says Chrome is playing, not how loud: the meter of its device
                # stands in (the gain tap's own peak while one runs).
                peak = tap[0].peak() if tap else coreaudio.METERS.peak(app["uid"]) if app["uid"] else 0.0
                chrome.append(dict(Output=output, Peak=peak, Muted=muted or percent == 0))
        sessions.sort(key=lambda s: s["Name"])
        local, cable = self.targets
        boosted = next((s for s, e in zip(sessions, engine, strict=True) if e["IsBoosting"]), None)
        sink = dict(Id=default["uid"], Name=default_name) if default else None
        return dict(
            Local=coreaudio.METERS.db(uid_of(local)) if local else None,
            Cable=coreaudio.METERS.db(uid_of(cable)) if cable else None,
            Error=None, Apps=engine, Sink=sink,
            # Where a boost is (or would be) heard: the app's own device, else the default.
            Output=dict(Id="", Name=boosted["Output"] if boosted else default_name) if default else None,
            SinkCandidates=[], Sessions=sessions, Chrome=chrome, Receivers=receivers,
            Direct=True, targets=(local, cable))

    def _run(self):
        try:
            coreaudio.lib()
        except OSError:
            self.state = {"Error": "오디오 연결 실패: 앱을 다시 설치하세요."}
            return
        while not self.stop.is_set():
            self.wake.clear()
            try:
                self.state = self._state()
                self.controls.save()
            except Exception as exc:  # noqa: BLE001 - a device or process gone mid-scan: next pass
                self.state = dict(self.state, Error=None, _fault=str(exc))
            self.wake.wait(self.interval)
        for tap, _pids, _uid in self._taps.values():
            tap.close()  # the apps play at their own volume again
        self._taps.clear()

    def request_stop(self):
        self.stop.set()
        self.wake.set()

    def close(self):
        self.request_stop()
        self.worker.join(6)
