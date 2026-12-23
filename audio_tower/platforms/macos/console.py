"""macOS services for 소리 길, the app mixer, sharing and 키 찾기: Core Audio in place of the
Windows endpoint, session and loopback APIs, and BlackHole in place of VB-CABLE."""

import subprocess

from ...core import routes

# BlackHole (free, existential.audio) is one device that is both ends of the cable.
routes.add_cable("blackhole")


def endpoints():
    from .endpoints import Endpoints
    return Endpoints()


def set_default(key):
    from .endpoints import set_default as change
    change(key)


def stereo(audio, enabled):
    from .native import ChromeCapture, ChromeShare
    from .stereo import StereoSend
    return StereoSend(ChromeShare() if enabled else None, ChromeCapture)


def preview(audio):
    from .stereo import CablePreview
    return CablePreview(audio)


def audio_host():
    from . import desktop
    from .host import AudioHost
    return AudioHost(desktop.settings_file("mixer.json"))


def app_identity(key):
    from .apps import identify
    return identify(key)


def cable_output(audio):
    from .stereo import cable_output as find
    return find(audio)


def reload_audio(audio):
    """Read the device list again (PortAudio reads it once): BlackHole installed while the
    app runs. Only while none of audio's streams is open (the caller checks)."""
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
    return next((i for i, d in enumerate(audio.query_devices())
                 if d.get("max_output_channels", 0) >= 2 and d["name"].strip() == name.strip()),
                None)


def chrome_capture():
    from .native import ChromeCapture
    return ChromeCapture()


def open_settings(page):
    """Windows' settings page names, as the console asks for them, in System Settings."""
    if page == "gaming-gamedvr":
        # 녹화 소리: macOS records the screen from the Screenshot toolbar (⇧⌘5), whose
        # 옵션 menu picks the microphone.
        subprocess.Popen(["/usr/bin/open", "-a", "Screenshot"])
        return
    pane = {"sound": "com.apple.Sound-Settings.extension",
            "privacy-microphone": "com.apple.settings.PrivacySecurity.extension?Privacy_Microphone",
            }.get(page, "com.apple.Sound-Settings.extension")
    subprocess.Popen(["/usr/bin/open", "x-apple.systempreferences:" + pane])


def saved_settings():
    """Windows stores Game Bar's capture switches. macOS' screen recording has none to read: it
    takes the microphone picked in its 옵션 menu and no app's sound (routing.MIC_ONLY)."""
    return "마이크만", "미확인"


record_shortcuts = ((("⇧", "⌘", "5"), "화면 기록 열기"), (("⌃", "⌘", "esc"), "녹화 종료"))


def capture(base, monitor):
    return None  # the PortAudio monitor never owns the microphone exclusively


def taskbar():
    """The Dock icon's badge (the 상태 ring seen from another app)."""
    from .dock import Dock
    return Dock()
