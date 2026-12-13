"""macOS desktop integration. Playback uses the default Core Audio output."""

import subprocess
import wave
from pathlib import Path

from ...core.pcm import audioop


def desktop_folder():
    from PySide6.QtCore import QStandardPaths
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation))


def settings_file(name):
    return Path.home() / "Library" / "Application Support" / "Audio Tower" / name


def microphone_access_issue():
    from PySide6.QtCore import QCoreApplication, QMicrophonePermission, Qt
    app = QCoreApplication.instance()
    if app and app.checkPermission(QMicrophonePermission()) == Qt.PermissionStatus.Denied:
        return "시스템 설정 → 개인정보 보호 및 보안 → 마이크에서 Audio Tower를 허용하세요."
    return None


def open_folder(path):
    subprocess.Popen(["/usr/bin/open", str(path)])


def recycle_file(path):
    from PySide6.QtCore import QFile
    if not QFile(str(path)).moveToTrash():
        raise OSError(f"휴지통으로 옮기지 못했습니다: {path.name}")


_volume = 1.0
_playback = None


def set_playback_volume(fraction):
    global _volume
    _volume = max(0., min(1., fraction))


def stop_playback():
    global _playback
    if _playback:
        (stream, source), _playback = _playback, None
        try:
            stream.close()
        finally:
            source.close()


def play_file(path):
    import sounddevice as sd

    global _playback
    stop_playback()
    try:
        source = wave.open(str(path), "rb")
    except (EOFError, wave.Error) as exc:
        raise OSError("WAV 파일을 열지 못했습니다.") from exc
    stream = None
    try:
        width = source.getsampwidth()

        def fill(out, frames, _time, _status):
            pcm = source.readframes(frames)
            if width == 1:
                pcm = audioop.bias(pcm, 1, -128)
            if width != 2:
                pcm = audioop.lin2lin(pcm, width, 2)
            out[:] = audioop.mul(pcm, 2, _volume).ljust(len(out), b"\0")
            if len(pcm) < len(out):
                raise sd.CallbackStop

        stream = sd.RawOutputStream(samplerate=source.getframerate(), channels=source.getnchannels(),
                                    dtype="int16", callback=fill, finished_callback=source.close)
        stream.start()
        _playback = stream, source
    except Exception as exc:
        if stream is not None:
            stream.close()
        source.close()
        raise OSError(f"재생을 시작하지 못했습니다: {exc}") from exc
