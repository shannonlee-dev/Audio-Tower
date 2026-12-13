"""PortAudio already presents Core Audio device IDs in a single host namespace."""


def virtual_output(name):
    return name.casefold().startswith(("blackhole ", "vb-cable", "cable input"))


preferred_virtual_output = virtual_output


def virtual_input(name):
    return name.casefold().startswith(("blackhole ", "vb-cable", "cable output"))


def _choices(audio, kind):
    hosts = audio.query_hostapis()
    devices = [(i, d) for i, d in enumerate(audio.query_devices())
               if d.get("max_" + kind + "_channels", 0) > 0]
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
