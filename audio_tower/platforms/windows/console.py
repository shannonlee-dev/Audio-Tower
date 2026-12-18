"""Windows-only services for the sound map and Game Bar page."""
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


def cable_output(audio):
    from .stereo import cable_output as find
    return find(audio)


def native_monitor():
    from .native import NativeMonitor
    return NativeMonitor()


def loopback():
    from .native import LoopbackCapture
    return LoopbackCapture()


def open_settings(page):
    os.startfile("ms-settings:" + page)


def saved_settings():
    """What Windows has stored for Game Bar audio and microphone capture."""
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


def capture(base, monitor):
    from .native import NativeCaptureAudio
    return NativeCaptureAudio(base, monitor)
