"""PortAudio already presents Core Audio device IDs in a single host namespace."""


def virtual_output(name):
    return name.casefold().startswith(("blackhole ", "vb-cable", "cable input"))


preferred_virtual_output = virtual_output


def virtual_input(name):
    return name.casefold().startswith(("blackhole ", "vb-cable", "cable output"))


def _choices(audio, kind):
    hosts = audio.query_hostapis()
    devices = [(i, d) for i, d in enumerate(audio.query_devices())
               if d.get("max_" + kind + "_channels", 0) > 0
               and d["name"].strip() != "Audio Tower Tap"]  # a running tap's private device
    if not devices:
        return [], -1
    host = hosts[devices[0][1]["hostapi"]]
    default = host.get("default_" + kind + "_device", -1)
    virtual = virtual_input if kind == "input" else virtual_output
    devices.sort(key=lambda pair: (virtual(pair[1]["name"]), pair[0] != default))
    choices = [(i, d["name"].strip() + (" (기본)" if i == default else "")) for i, d in devices]
    return choices, choices[0][0]


def microphone_choices(audio):
    return _choices(audio, "input")


def output_choices(audio, device):
    return _choices(audio, "output")


def monitor_input(audio, device):
    return device


def stream_settings(audio, host):
    return None


def monitor_options():
    """PortAudio's "low" asks Core Audio for the devices' default buffers, which on a MacBook
    is about 120 ms of input alone (measured, macOS 26, built-in microphone and speakers:
    119 + 21 ms). A 5 ms request in 128-frame blocks gives 44 + 21 ms with no dropped block
    while the tuner runs in the callback; 64-frame blocks did drop some."""
    return {"latency": (0.005, 0.005), "blocksize": 128}


# There is no native engine here to hear the voice on two devices: the PortAudio monitor plays
# its second output itself (core.monitor.Mirror).
software_mirror = True


def feedback_risk(output):
    """Speakers play the monitored voice back into the microphone. Core Audio names a Mac's
    own output "MacBook Pro Speakers" (스피커 in Korean)."""
    name = output.casefold()
    return "speaker" in name or "스피커" in name
