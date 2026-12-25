"""앱 마이크: picking a microphone per app. A fake Windows stands in for the policy API."""
import threading
import unittest

from audio_tower.core.app_mics import DEFAULT_MIC, GONE_MIC, AppMic, MicRow, fitted, mic_rows
from audio_tower.platforms.windows.microphones import AppMics, endpoint_id, policy_id

CABLE, MIC = "{0.0.1.00000000}.{cable}", "{0.0.1.00000000}.{mic}"


class FakeWindows:
    """Takes a choice only through the processes in audio, one choice per exe name."""

    def __init__(self, processes, audio=(), opened=None):
        self.list, self.audio, self.opened = list(processes), set(audio), dict(opened or {})
        self.chosen, self.puts, self.refuse = {}, [], False
        self.closed = threading.Event()

    def processes(self):
        return self.list

    def _exe(self, pid):
        return dict(self.list)[pid]

    def get(self, pid):
        return self.chosen.get(self._exe(pid), "") if pid in self.audio else None

    def put(self, pid, device):
        self.puts.append((pid, device))
        if self.refuse:
            return False
        self.chosen[self._exe(pid)] = device
        return True

    def open_mics(self):
        return self.opened

    def close(self):
        self.closed.set()


def quiet(mics):
    mics._start = lambda: None  # step() by hand, no thread
    return mics


class AppMicsTests(unittest.TestCase):
    def test_a_pick_goes_through_the_process_that_uses_audio(self):
        windows = FakeWindows([(1, "chrome.exe"), (2, "chrome.exe"), (3, "msedge.exe")], audio={2})
        mics = quiet(AppMics())
        mics.poll(("chrome", "msedge", "gone"))
        mics.step(windows)
        self.assertEqual(mics.state, {"chrome": AppMic(), "msedge": AppMic()})  # running ones only
        mics.assign("chrome", CABLE)
        self.assertEqual(mics.state["chrome"], AppMic(CABLE, (), True))  # shown at once
        mics.step(windows)
        self.assertEqual(windows.puts, [(2, CABLE)])
        self.assertEqual(mics.state["chrome"], AppMic(CABLE))
        self.assertEqual(mics.state["msedge"], AppMic())  # nobody else's changes
        mics.assign("chrome", "")
        mics.step(windows)
        self.assertEqual(windows.chosen, {"chrome.exe": ""})
        self.assertEqual(mics.state["chrome"], AppMic())

    def test_a_pick_waits_until_the_app_uses_audio(self):
        windows = FakeWindows([(1, "msedge.exe")])
        mics = quiet(AppMics())
        mics.poll(("msedge",))
        mics.assign("msedge", CABLE)
        mics.step(windows)
        self.assertEqual(windows.puts, [])
        self.assertEqual(mics.state["msedge"], AppMic(CABLE, (), True))
        windows.list.append((9, "msedge.exe"))
        windows.audio.add(9)
        mics.step(windows)
        self.assertEqual(windows.puts, [(9, CABLE)])
        self.assertEqual(mics.state["msedge"], AppMic(CABLE))
        mics.step(windows)
        self.assertEqual(len(windows.puts), 1)  # sent once: reading changes nothing

    def test_open_microphones_are_read_from_windows_not_from_the_pick(self):
        windows = FakeWindows([(1, "chrome.exe"), (2, "Zoom.exe"), (3, "AudioTower.exe")],
                              audio={1, 2, 3}, opened={2: {MIC}, 3: {CABLE}})
        mics = quiet(AppMics())
        mics.poll(("chrome",))
        mics.assign("chrome", CABLE)
        mics.step(windows)
        self.assertEqual(mics.state["chrome"].open, ())
        self.assertEqual(mics.state["zoom"], AppMic("", (MIC,)))  # not asked about, but listening
        self.assertNotIn("audiotower", mics.state)

    def test_a_refused_pick_is_reported_once_and_shows_what_windows_has(self):
        windows = FakeWindows([(1, "chrome.exe")], audio={1})
        windows.refuse = True
        mics = quiet(AppMics())
        mics.assign("chrome", CABLE)
        mics.step(windows)
        self.assertEqual(mics.take_failed(), ["chrome"])
        self.assertEqual(mics.take_failed(), [])
        self.assertEqual(mics.state["chrome"], AppMic())

    def test_the_worker_reads_and_lets_go_when_closed(self):
        windows = FakeWindows([(1, "chrome.exe")], audio={1})
        read = threading.Event()
        opened = windows.open_mics
        windows.open_mics = lambda: (read.set(), opened())[1]
        mics = AppMics(lambda: windows)
        mics.poll(("chrome",))
        self.assertTrue(read.wait(2))
        mics.close()
        self.assertTrue(windows.closed.is_set())
        self.assertFalse(mics._worker.is_alive())

    def test_a_windows_without_the_policy_says_so(self):
        def missing():
            raise OSError("Windows Audio 0x80004002")
        mics = AppMics(missing)
        mics.poll(())
        mics._worker.join(2)
        self.assertIn("0x80004002", mics.error)

    def test_policy_ids_round_trip(self):
        self.assertEqual(endpoint_id(policy_id(CABLE)), CABLE)
        self.assertEqual((policy_id(""), endpoint_id("")), ("", ""))


class MicRowTests(unittest.TestCase):
    DEVICES = {CABLE: "CABLE Output(VB-Audio Virtual Cable)", MIC: "Mic(MiniFuse 1)"}

    def test_rows_name_devices_and_keep_their_order(self):
        state = {"zoom": AppMic(MIC, (MIC,)), "discord": AppMic("{gone}"),
                 "msedge": AppMic(CABLE), "chrome": AppMic("", (CABLE,))}
        rows = mic_rows(state, self.DEVICES, str.title)
        self.assertEqual([r.key for r in rows], ["chrome", "msedge", "discord", "zoom"])
        chrome, edge, discord, zoom = rows
        self.assertEqual((chrome.mic, chrome.virtual), (DEFAULT_MIC, True))  # it chose it itself
        self.assertEqual((edge.virtual, edge.waiting), (False, True))  # picked is not open
        self.assertEqual(discord.mic, GONE_MIC)
        self.assertEqual((zoom.mic, zoom.virtual, zoom.waiting), ("Mic(MiniFuse 1)", False, False))

    def test_a_full_card_keeps_the_apps_in_use(self):
        rows = [MicRow(k, k) for k in "abcd"] + [MicRow("e", "e", open=("Mic",)),
                                                  MicRow("f", "f", mic="Mic")]
        self.assertEqual([r.key for r in fitted(rows, 3)], ["a", "e", "f"])
        self.assertEqual(fitted(rows[:2], 3), tuple(rows[:2]))


if __name__ == "__main__":
    unittest.main()
