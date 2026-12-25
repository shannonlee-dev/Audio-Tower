"""Windows-only services for the sound map and screen capture page."""
import os


def endpoints():
    from .endpoints import Endpoints
    return Endpoints()


def set_default(key):
    from .endpoints import set_default as change
    change(key)


def stereo(audio, enabled):
    from .stereo import StereoSend
    if not enabled:
        return StereoSend(audio, None)
    from .chrome import ChromeCapture
    return StereoSend(audio, ChromeCapture())


def preview(audio):
    from .stereo import CablePreview
    return CablePreview(audio)


def audio_host():
    from .booster import AudioHost
    return AudioHost()


def app_identity(key):
    """The program behind an audio session key: its exe path and display name, or None."""
    from .apps import identify
    return identify(key)


def app_mics():
    """Which microphone each app gets (Windows' own per-app input device)."""
    from .microphones import AppMics
    return AppMics()


def cable_output(audio):
    from .stereo import cable_output as find
    return find(audio)


def reload_audio(audio):
    """Read the sound card list again. PortAudio reads it once, when it starts, so a device
    installed while the app runs (VB-CABLE) is in Windows but not in audio's list until it
    starts again. Only while none of audio's streams is open (the caller checks): stopping
    PortAudio closes them under their owners. True when it ran."""
    terminate = getattr(audio, "_terminate", None)
    initialize = getattr(audio, "_initialize", None)
    if terminate is None or initialize is None:
        return False
    terminate()
    initialize()
    return True


def native_monitor():
    from .native import NativeMonitor
    return NativeMonitor()


def loopback():
    from .native import LoopbackCapture
    return LoopbackCapture()


def output_device(audio, name):
    """The low-latency (WASAPI) output named name, as the console's endpoints name it, or
    None when PortAudio does not list it."""
    from .devices import LOW_LATENCY_HOST
    hosts = audio.query_hostapis()
    return next((i for i, d in enumerate(audio.query_devices())
                 if hosts[d["hostapi"]]["name"] == LOW_LATENCY_HOST
                 and d.get("max_output_channels", 0) >= 2 and d["name"].strip() == name.strip()),
                None)


def chrome_capture():
    """Chrome's own sound alone (process loopback of the visible chrome.exe), for 키 찾기."""
    from .chrome import ChromeCapture
    return ChromeCapture()


def open_settings(page):
    os.startfile("ms-settings:" + page)


def saved_settings():
    """What Windows has stored for screen capture audio and microphone capture."""
    import winreg

    def flag(key, name):
        try:
            return "켜짐" if winreg.QueryValueEx(key, name)[0] else "꺼짐"
        except OSError:
            return "미확인"

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\GameDVR") as key:
            return flag(key, "AudioCaptureEnabled"), flag(key, "MicrophoneCaptureEnabled")
    except OSError:
        return "미확인", "미확인"


def taskbar():
    """The taskbar button's overlay badge (the 상태 ring seen from another window)."""
    from .taskbar import Taskbar
    return Taskbar()


def capture(base, monitor):
    from .native import NativeCaptureAudio
    return NativeCaptureAudio(base, monitor)
