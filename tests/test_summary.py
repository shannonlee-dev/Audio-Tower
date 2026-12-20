"""The 소리 길 summary band: what the virtual mic's listeners, my output device and a Game
Bar recording each get, worked out from the routing state (no Qt)."""

import unittest

from audio_tower.core.gamebar import preview as record_preview
from audio_tower.ui.routing import (
    CAPTURE_AUDIO_OFF,
    CAPTURE_MIC_OFF,
    RECORD_ROWS,
    Heard,
    brief_list,
    capture_off,
    listen_part,
    listeners_name,
    obj,
    record_part,
    record_rows,
    send_part,
    subject,
    toward,
)


class JosaTests(unittest.TestCase):
    def test_subject_and_direction_follow_how_the_word_is_read(self):
        for word, josa in (("Discord", "가"), ("Steam", "이"), ("OBS Studio", "가"),
                           ("헤드폰", "이"), ("스피커", "가"), ("Pro 3", "이"), ("Buds 2", "가"),
                           ("", "가")):
            self.assertEqual(subject(word), josa, word)
        for word, josa in (("헤드폰", "으로"), ("스피커", "로"), ("마이크 출력", "으로"), ("마이크 케이블", "로"),
                           ("MiniFuse 1 Start", "로"), ("JBL Tour Pro 3", "으로"),
                           ("Buds 2", "로"), ("Speaker 7", "로"), ("Speaker 6", "으로"),
                           ("Realtek(R) Audio", "로"), ("LG ULTRAGEAR", "로"), ("Steam", "으로")):
            self.assertEqual(toward(word), josa, word)

    def test_object_particle_follows_how_the_word_is_read(self):
        for word, josa in (("목소리", "를"), ("목소리와 Chrome", "을"), ("Chrome", "을"),
                           ("Discord", "를"), ("Steam", "을"), ("Game", "을"), ("헤드폰", "을"),
                           ("Pro 3", "을"), ("Buds 2", "를"), ("Spotify", "를"), ("", "를")):
            self.assertEqual(obj(word), josa, word)

    def test_listeners_are_one_name(self):
        self.assertEqual(listeners_name(None), "")
        self.assertEqual(listeners_name([]), "")
        self.assertEqual(listeners_name(["Discord"]), "Discord")
        self.assertEqual(listeners_name(["Discord", "OBS"]), "Discord 외 1개 앱")


class SendPartTests(unittest.TestCase):
    def test_names_the_listener_and_what_it_gets(self):
        part = send_part(["Discord"], True, False, True, False, tune="스냅")
        self.assertEqual(part.title, "Discord가 듣는 소리")
        self.assertEqual(part.main, "내 목소리, 튠 스냅")
        self.assertEqual((part.voice, part.chrome), (True, False))
        part = send_part(["Discord"], True, False, True, True)
        self.assertEqual(part.main, "내 목소리와 Chrome")
        self.assertTrue(part.voice and part.chrome)
        part = send_part(None, True, False, False, False)
        self.assertEqual(part.title, "가상 마이크로 가는 소리")
        self.assertEqual(part.main, "보내는 소리 없음")

    def test_nothing_is_heard_without_the_cable_or_while_it_is_muted(self):
        part = send_part(["Discord"], False, False, True, True)
        self.assertEqual(part.main, "보내는 소리 없음")
        self.assertEqual(part.detail, "")  # the 가상 마이크 card says why, once
        self.assertFalse(part.voice or part.chrome)
        part = send_part(["Discord"], True, True, True, False)
        self.assertEqual(part.main, "들리는 소리 없음")
        self.assertIn("음소거", part.detail)

    def test_direct_playback_and_no_listener_are_said(self):
        part = send_part(["Discord"], True, False, False, False, direct=True)
        self.assertEqual(part.main, "Chrome")
        self.assertIn("직접 재생", part.detail)
        part = send_part([], True, False, True, False)
        self.assertIn("아무도 듣지 않습니다", part.detail)


class ListenPartTests(unittest.TestCase):
    def test_names_the_device_and_what_plays_there(self):
        part = listen_part("헤드폰", True, ["Chrome"])
        self.assertEqual(part.title, "헤드폰으로 듣는 소리")
        self.assertEqual(part.main, "내 목소리, Chrome")
        self.assertTrue(part.voice and part.chrome)
        part = listen_part("MiniFuse 1 Start", False, [])
        self.assertEqual(part.title, "MiniFuse 1 Start로 듣는 소리")
        self.assertEqual(part.main, "들리는 소리 없음")
        self.assertEqual(part.detail, "내 목소리는 듣지 않습니다.")

    def test_names_every_device_my_voice_is_heard_on(self):
        part = listen_part(["JBL Tour Pro 3", "MiniFuse 1 Start"], True, ["Spotify"])
        self.assertEqual(part.title, "JBL Tour Pro 3과 MiniFuse 1 Start로 듣는 소리")
        self.assertEqual(part.main, "내 목소리, Spotify")
        part = listen_part([Heard("JBL Tour Pro 3", True, ("Chrome", "Spotify")),
                            Heard("MiniFuse 1 Start", True, ("Chrome", "Spotify"))])
        self.assertEqual(part.title, "JBL Tour Pro 3과 MiniFuse 1 Start로 듣는 소리")
        part = listen_part(["MiniFuse 1 Start", "JBL Tour Pro 3"], True, [])
        self.assertEqual(part.title, "MiniFuse 1 Start와 JBL Tour Pro 3으로 듣는 소리")
        self.assertEqual(listen_part([], True, []).main, "들리는 소리 없음")

    def test_devices_that_hear_different_sounds_are_named_apart(self):
        # The apps play on JBL only: the part is JBL's, and MiniFuse's own line says it
        # hears my voice alone (never "both devices play Chrome").
        part = listen_part([Heard("JBL Tour Pro 3", True, ("Chrome", "Spotify", "Discord")),
                            Heard("MiniFuse 1 Start", True)])
        self.assertEqual(part.title, "JBL Tour Pro 3으로 듣는 소리")
        self.assertEqual(part.main, "내 목소리, Chrome, Spotify, Discord")
        self.assertEqual(part.detail, "MiniFuse 1 Start에서는 내 목소리만 듣습니다.")
        self.assertEqual(part.listener, "JBL Tour Pro 3")  # the band's label: who listens
        self.assertTrue(part.voice and part.chrome)
        part = listen_part([Heard("헤드폰", True, ("Spotify",)),
                            Heard("스피커", False, ("Discord",), preview=True)])
        self.assertEqual(part.detail, "스피커에서는 Discord, 가상 마이크로 가는 소리를 듣습니다.")
        self.assertFalse(part.chrome)

    def test_final_listen_mute_and_no_device(self):
        part = listen_part("헤드폰", False, [], preview=True, receivers=["Discord"])
        self.assertEqual(part.main, "가상 마이크로 가는 소리")
        self.assertIn("Discord에 가는 소리", part.detail)
        part = listen_part("헤드폰", True, ["Chrome"], muted=True)
        self.assertEqual(part.main, "들리는 소리 없음")
        self.assertFalse(part.voice)
        part = listen_part("", True, [])
        self.assertEqual((part.title, part.main, part.detail), ("듣는 소리", "들리는 소리 없음", ""))
        self.assertFalse(part.voice)


class BriefTests(unittest.TestCase):
    """A list too long for the one-line band is summed up, never cut mid-word."""

    def test_apps_are_counted_and_other_lists_say_how_many_more(self):
        self.assertEqual(brief_list(["내 목소리", "Chrome", "Spotify", "Discord"],
                                    ("Chrome", "Spotify", "Discord")), "내 목소리와 앱 3개")
        self.assertEqual(brief_list(["Chrome", "Spotify", "가상 마이크로 가는 소리"],
                                    ("Chrome", "Spotify")), "앱 2개와 가상 마이크로 가는 소리")
        self.assertEqual(brief_list(["게임 소리", "팀원 목소리", "내 목소리", "Chrome"]),
                         "게임 소리 외 3개")
        self.assertEqual(brief_list(["내 목소리", "Chrome"], ("Chrome",)), "")  # short already

    def test_the_parts_carry_their_brief(self):
        part = listen_part([Heard("JBL Tour Pro 3", True, ("Chrome", "Spotify", "Discord")),
                            Heard("MiniFuse 1 Start", True)])
        self.assertEqual(part.main, "내 목소리, Chrome, Spotify, Discord")  # whole, for the tooltip
        self.assertEqual(part.brief, "내 목소리와 앱 3개")
        rows = record_preview(True, "cable", True, True, "same", True, False)
        part = record_part(rows, "모두", "가상 마이크")
        sure = part.main.split(", ")
        self.assertEqual(part.brief, f"{sure[0]} 외 {len(sure) - 1}개" if len(sure) > 2 else "")


class ListenerLabelTests(unittest.TestCase):
    """Each part is labelled by who listens, whatever its state (the band's label in both
    heights); the sentence (title) stays for the tooltip and a screen reader."""

    def test_the_virtual_mic_part_names_the_app_that_listens(self):
        for args in ((True, False, True, False), (True, True, True, False),
                     (True, False, False, False), (False, False, True, True)):
            part = send_part(["Discord"], *args)
            self.assertEqual(part.listener, "Discord", args)
        self.assertEqual(send_part(["Discord", "OBS"], True, False, True, False).listener,
                         "Discord 외 1개 앱")
        # Nobody has the mic open: the label is the mic itself, never an empty slot.
        self.assertEqual(send_part([], True, False, True, False).listener, "가상 마이크")
        self.assertEqual(send_part(None, False, False, False, False).listener, "가상 마이크")

    def test_the_listen_part_names_the_device(self):
        for muted in (False, True):
            part = listen_part("JBL Tour Pro 3", True, ["Chrome"], muted=muted)
            self.assertEqual(part.listener, "JBL Tour Pro 3")
        self.assertEqual(listen_part("헤드폰", False, [], preview=True).listener, "헤드폰")
        part = listen_part(["JBL Tour Pro 3", "MiniFuse 1 Start"], True, [])
        self.assertEqual(part.listener, "JBL Tour Pro 3 외 1개")
        self.assertIn("MiniFuse 1 Start", part.title)  # every name, in the tooltip's sentence
        self.assertEqual(listen_part("", True, []).listener, "듣는 장치")

    def test_the_record_part_is_the_recording(self):
        rows = record_preview(False, "cable", True, False, "same", True, False)
        self.assertEqual(record_part(rows, "게임", "가상 마이크").listener, "녹화")
        self.assertEqual(record_part(rows, "게임", "가상 마이크", CAPTURE_AUDIO_OFF).listener, "녹화")


class RecordPartTests(unittest.TestCase):
    def test_follows_the_game_bar_preview(self):
        rows = record_preview(False, "cable", True, False, "same", True, False)
        self.assertEqual(len(rows), len(RECORD_ROWS))
        part = record_part(rows, "게임", "가상 마이크")
        self.assertEqual(part.title, "녹화에 담길 소리")
        self.assertIn("내 목소리", part.main)
        self.assertTrue(part.voice)
        self.assertIn("녹음할 오디오: 게임, 녹화 마이크: 가상 마이크", part.detail)
        part = record_part(record_preview(False, "off", False, False, "unknown", False, True),
                           "없음", "꺼짐")
        self.assertFalse(part.voice)
        for text in (part.title, part.main, part.detail):
            self.assertNotIn("·", text)

    def test_windows_capture_with_the_sound_off_records_nothing(self):
        """Windows' own switch wins over the picks: with Game Bar's sound capture off no
        source is in the video, and the band says why, in yellow."""
        saved = ("꺼짐", "켜짐")
        rows = record_rows(True, "cable", True, True, "same", True, False, saved)
        self.assertEqual(rows, (("제외", CAPTURE_AUDIO_OFF),) * len(RECORD_ROWS))
        part = record_part(rows, "모두", "가상 마이크", capture_off(saved, "cable"))
        self.assertEqual(part.main, "담길 소리 없음")
        self.assertIn(CAPTURE_AUDIO_OFF, part.detail)
        self.assertEqual(part.tone, "amber")
        self.assertFalse(part.voice or part.chrome)
        # A silent pick asks for what Windows does anyway: its own reason stays.
        silent = record_rows(False, "off", False, False, "unknown", False, True, saved)
        self.assertEqual(silent, record_preview(False, "off", False, False, "unknown", False, True))

    def test_windows_capture_with_the_mic_off_leaves_the_mic_out(self):
        saved = ("켜짐", "꺼짐")
        rows = record_rows(False, "cable", True, True, "browser", False, False, saved)
        self.assertEqual(rows[0][0], "포함")  # the game is still recorded
        self.assertEqual(rows[2], ("제외", CAPTURE_MIC_OFF))
        self.assertEqual(rows[3][0], "제외")  # Chrome reached the video only through the mic
        self.assertNotEqual(rows[1][0], "포함")  # so did the browser call
        part = record_part(rows, "게임", "가상 마이크", capture_off(saved, "cable"))
        self.assertEqual(part.main, "게임 소리")
        self.assertIn(CAPTURE_MIC_OFF, part.detail)
        self.assertEqual(part.tone, "amber")
        # No mic picked: the Windows mic switch changes nothing and says nothing.
        self.assertEqual(capture_off(saved, "off"), "")
        self.assertEqual(record_rows(False, "off", True, True, "unknown", saved=saved),
                         record_preview(False, "off", True, True, "unknown"))
        # Unread or unknown switches leave the picks' prediction as it was.
        for unknown in (("미확인", "미확인"), ("켜짐", "켜짐")):
            self.assertEqual(record_rows(False, "cable", True, True, "same", saved=unknown),
                             record_preview(False, "cable", True, True, "same"))
            self.assertEqual(record_part(record_preview(False, "cable", True, True, "same"),
                                         "게임", "가상 마이크").tone, "quiet")


if __name__ == "__main__":
    unittest.main()
