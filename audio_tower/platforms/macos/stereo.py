"""Forward Chrome's tap to the virtual cable, and play the cable back for 최종 입력 듣기."""

from ...core.levels import PcmLevel
from ...core.pcm import audioop
from ...core.routes import is_cable, is_cable_source


def cable_output(audio):
    return next((i for i, d in enumerate(audio.query_devices())
                 if d.get("max_output_channels", 0) >= 2 and is_cable(d["name"].strip())), None)


class StereoSend:
    """Core Audio sums this stream and the voice stream on the cable."""

    def __init__(self, audio, capture):
        self.audio = audio
        self.capture = capture
        self.stream = None
        self.level = PcmLevel()
        self.gain = 0.35
        self.peak = 0.0
        self.failed = False
        self.tap = None  # 키 찾기's listener: each block as captured, before the gain

    @property
    def active(self):
        return self.stream is not None

    def healthy(self):
        return (not self.failed and self.capture.alive() and self.stream.active
                and not self.capture.dropped())

    def start(self, device):
        if self.active:
            return
        self.failed = False
        self.level = PcmLevel()
        self.capture.start()
        try:
            self.stream = self.audio.RawOutputStream(
                device=device, samplerate=48000, channels=2, dtype="int16",
                blocksize=960, latency="low", callback=self._render)
            self.stream.start()
        except Exception:
            self._release()
            raise

    def _render(self, out, frames, _time, _status):
        try:
            data = self.capture.read(frames)
            tap = self.tap
            if tap is not None and data:
                tap(data)
            data = audioop.mul(data, 2, self.gain)
            self.peak = audioop.max(data, 2) / 32768
            out[:] = data.ljust(frames * 4, b"\0")
            self.level.push(out, frames, 48000)
        except Exception:
            out[:] = bytes(frames * 4)
            self.failed = True

    def _release(self):
        stream, self.stream = self.stream, None
        try:
            if stream is not None:
                stream.close()
        finally:
            self.capture.stop()
            self.peak = 0.0

    def stop(self):
        if self.active:
            self._release()


class CablePreview:
    """Unity-gain copy of the virtual mic's capture side to one physical output."""

    def __init__(self, audio):
        self.audio = audio
        self.stream = None
        self.target = ""

    @property
    def active(self):
        return self.stream is not None

    @staticmethod
    def _copy(indata, outdata, frames, time_info, status):
        outdata[:] = indata

    def start(self, target):
        if self.active:
            return
        source = output = None
        for index, device in enumerate(self.audio.query_devices()):
            name = device["name"].strip()
            if is_cable_source(name) and device.get("max_input_channels", 0) >= 2:
                source = index
            if name == target and not is_cable(name) and device.get("max_output_channels", 0) >= 2:
                output = index
        if source is None or output is None:
            raise ValueError("가상 케이블과 실제 스테레오 출력 장치를 확인하세요.")
        stream = self.audio.RawStream(device=(source, output), channels=2, samplerate=48000,
                                      dtype="float32", latency=(0.005, 0.005), blocksize=128,
                                      callback=self._copy)
        try:
            stream.start()
        except Exception:
            stream.close()
            raise
        self.stream, self.target = stream, target

    def stop(self):
        stream, self.stream = self.stream, None
        self.target = ""
        if stream is not None:
            stream.close()
