"""Give each app its own microphone, as Settings > Sound > Volume mixer > Input device does.

Windows keeps the choice per program (its exe) and remembers it after Audio Tower closes. It
takes the choice only through a process of that program that has used audio (a browser's audio
service, not its window), so a pick made before that waits here and is sent when one appears.
A microphone already open stays as it is: the app gets the new one the next time it opens one.

One worker thread owns every COM object here; the UI reads state and never waits for it.
"""

import threading
from dataclasses import replace
from pathlib import PureWindowsPath

from ...core.app_mics import NOT_APPS, AppMic
from . import apps

POLICY_CLASS = "Windows.Media.Internal.AudioPolicyConfig"
# The same undocumented factory EarTrumpet and Volume Booster use: Windows 11, Windows 10.
POLICY_IIDS = ("ab3d4648-e242-459f-b02f-541c70306324", "2a59116d-6c4f-45e0-a74f-707e3fef9258")
PREFIX, SUFFIX = "\\\\?\\SWD#MMDEVAPI#", "#{2eef81be-33fa-4800-9670-1cd474972c3f}"
CAPTURE, ACTIVE = 1, 1
ROLES = (0, 1, 2)  # console, multimedia, communications: whichever default the app asks for
SET, GET = 25, 26  # IUnknown and IInspectable (6 slots), then 19 methods not used here


def policy_id(device):
    return PREFIX + device + SUFFIX if device else ""


def endpoint_id(policy):
    """An endpoint ID out of the policy's own form ("" for the default)."""
    return policy.removeprefix(PREFIX).split("#{")[0] if policy else ""


class Backend:
    """Windows' side: created, used and closed on the worker thread."""

    def __init__(self):
        import ctypes as c

        from . import endpoints as core
        self.c, self.core = c, core
        self.combase = c.WinDLL("combase")
        self.combase.WindowsCreateString.argtypes = [c.c_wchar_p, c.c_uint, c.c_void_p]
        self.combase.WindowsDeleteString.argtypes = [c.c_void_p]
        self.combase.WindowsGetStringRawBuffer.argtypes = [c.c_void_p, c.c_void_p]
        self.combase.WindowsGetStringRawBuffer.restype = c.c_void_p
        self.combase.RoGetActivationFactory.argtypes = [c.c_void_p] * 3
        self.enum = self.policy = None
        self.initialized = core.ole.CoInitializeEx(None, 0) >= 0
        try:
            self.enum = c.c_void_p()
            self._check(core.ole.CoCreateInstance(
                core.guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 1,
                core.guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), c.byref(self.enum)))
            self.policy = self._factory()
        except OSError:
            self.close()
            raise

    @staticmethod
    def _check(result):
        if result < 0:
            raise OSError(f"Windows Audio 0x{result & 0xffffffff:08X}")

    def _string(self, text):
        handle = self.c.c_void_p()
        if text:
            self._check(self.combase.WindowsCreateString(text, len(text), self.c.byref(handle)))
        return handle

    def _factory(self):
        name, result = self._string(POLICY_CLASS), -1
        try:
            for iid in POLICY_IIDS:
                factory = self.c.c_void_p()
                result = self.combase.RoGetActivationFactory(name, self.core.guid(iid),
                                                             self.c.byref(factory))
                if result >= 0:
                    return factory
        finally:
            self.combase.WindowsDeleteString(name)
        self._check(result)

    def _call(self, slot, *args):
        c = self.c
        table = c.cast(self.policy, c.POINTER(c.POINTER(c.c_void_p))).contents
        types = [c.c_uint, c.c_int, c.c_int, c.c_void_p]
        return c.WINFUNCTYPE(c.c_long, c.c_void_p, *types)(table[slot])(self.policy, *args)

    def processes(self):
        return apps.processes()

    def get(self, pid):
        """The process's microphone ("" for the default), or None when Windows does not take
        a choice through this process."""
        handle = self.c.c_void_p()
        if self._call(GET, pid, CAPTURE, ROLES[1], self.c.byref(handle)) < 0:
            return None
        if not handle.value:
            return ""
        try:
            return endpoint_id(self.c.wstring_at(
                self.combase.WindowsGetStringRawBuffer(handle, None)))
        finally:
            self.combase.WindowsDeleteString(handle)

    def put(self, pid, device):
        handle = self._string(policy_id(device))
        try:
            return all([self._call(SET, pid, CAPTURE, role, handle) >= 0 for role in ROLES])
        finally:
            if handle.value:
                self.combase.WindowsDeleteString(handle)

    def open_mics(self):
        """pid -> the endpoint IDs of the microphones it holds open now."""
        c, core, found = self.c, self.core, {}
        with core.interface(self.enum, 3, c.c_int(CAPTURE), c.c_int(ACTIVE)) as devices:
            count = c.c_uint()
            core.call(devices, 3, c.byref(count))
            for index in range(count.value):
                try:
                    with core.interface(devices, 4, c.c_int(index)) as device:
                        for pid in self._sessions(device):
                            found.setdefault(pid, set()).add(core.device_id(device))
                except OSError:
                    continue  # unplugged while it was read
        return found

    def _sessions(self, device):
        c, core = self.c, self.core
        manager = core.activate(device, "77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
        if manager is None:
            return []
        pids = []
        try:
            with core.interface(manager, 5) as sessions:
                count = c.c_int()
                core.call(sessions, 3, c.byref(count))
                for index in range(count.value):
                    with core.interface(sessions, 4, c.c_int(index)) as session:
                        state, pid = c.c_int(), c.c_uint()
                        core.call(session, 3, c.byref(state))
                        if state.value != 1:  # AudioSessionStateActive
                            continue
                        iid = core.guid("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d")
                        with core.interface(session, 0, iid) as control:
                            core.call(control, 14, c.byref(pid))
                        if pid.value:
                            pids.append(pid.value)
        finally:
            core.release(manager)
        return pids

    def close(self):
        for item in (self.policy, self.enum):
            self.core.release(item)
        self.policy = self.enum = None
        if self.initialized:
            self.core.ole.CoUninitialize()
            self.initialized = False


class AppMics:
    """state: app key ("msedge") -> AppMic, for each app asked about that runs and each app
    with a microphone open. failed: apps Windows refused a pick for, until the UI takes them.
    error: why nothing can be read or picked ("" while it works)."""

    def __init__(self, backend=Backend):
        self._backend = backend
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = False
        self._worker = None
        self._keys = ()
        self._changes = {}  # picks the worker has not seen
        self._waiting = {}  # picks no process has taken yet (the worker's own)
        self.state = {}
        self.failed = []
        self.error = ""

    def poll(self, keys):
        """Read again, for these apps. Returns at once."""
        with self._lock:
            self._keys = tuple(keys)
        self._start()

    def assign(self, key, device):
        """Pick a microphone (an endpoint ID, "" for the default). Shown at once."""
        with self._lock:
            self._changes[key] = device
            self.state = {**self.state,
                          key: replace(self.state.get(key, AppMic()), mic=device, pending=True)}
        self._start()

    def take_failed(self):
        with self._lock:
            failed, self.failed = self.failed, []
        return failed

    def _start(self):
        if self._stop:
            return
        self._wake.set()
        if self._worker is None:
            self._worker = threading.Thread(target=self._run, name="App microphones", daemon=True)
            self._worker.start()

    def _run(self):
        try:
            backend = self._backend()
        except (OSError, AttributeError) as exc:
            self.error = str(exc) or "Windows Audio"
            return
        try:
            while True:
                self._wake.wait()
                self._wake.clear()
                if self._stop:
                    return
                try:
                    self.step(backend)
                except OSError:
                    pass  # the audio service restarts: the next poll reads again
        finally:
            backend.close()

    def step(self, backend):
        """One pass: send the picks, then read what each app has."""
        with self._lock:
            keys = self._keys
            self._waiting.update(self._changes)
            self._changes = {}
        pids = {}
        for pid, exe in backend.processes():
            pids.setdefault(PureWindowsPath(exe).stem.lower(), []).append(pid)
        opened = {}
        for pid, devices in backend.open_mics().items():
            key = next((k for k, own in pids.items() if pid in own), None)
            if key:
                opened.setdefault(key, set()).update(devices)
        state, failed = {}, []
        for key in dict.fromkeys((*keys, *self._waiting, *opened)):
            if key in NOT_APPS or key not in pids:
                continue
            taking = [(pid, mic) for pid in pids[key] if (mic := backend.get(pid)) is not None]
            if key in self._waiting and taking:
                device = self._waiting.pop(key)
                # Every one: a second install of the program (another exe) has its own choice.
                if not all([backend.put(pid, device) for pid, _ in taking]):
                    failed.append(key)
                taking = [(taking[0][0], backend.get(taking[0][0]) or "")]
            pending = key in self._waiting
            mic = self._waiting[key] if pending else taking[0][1] if taking else ""
            state[key] = AppMic(mic, tuple(sorted(opened.get(key, ()))), pending)
        with self._lock:
            for key, device in self._changes.items():  # picked while this pass ran
                state[key] = replace(state.get(key, AppMic()), mic=device, pending=True)
            self.state = state
            self.failed += failed

    def close(self):
        self._stop = True
        self._wake.set()
        if self._worker is not None:
            self._worker.join(2)
