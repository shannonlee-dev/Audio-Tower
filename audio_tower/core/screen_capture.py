"""Recording predictions for a selected app, based on user-confirmed screen capture choices."""


def preview(all_audio, mic, voice, chrome, chat, local=False, silent=False):
    """voice and chrome are active sends to the virtual microphone, local is monitoring."""
    if silent:
        return (("제외", "녹화 오디오를 끈 경우"),) * 5
    source = ("포함", "녹화 대상으로 선택한 앱의 소리")
    if chat == "same":
        team = ("포함", "앱 소리에 섞인 목소리는 따로 뺄 수 없습니다.")
    elif chat == "browser" and chrome and mic == "cable":
        team = ("포함", "공유하는 Chrome 안의 통화도 함께 들어갑니다.")
    elif all_audio:
        team = ("포함 가능", "다른 앱의 통화도 녹화될 수 있습니다.")
    elif chat in ("separate", "browser"):
        team = ("제외", "별도 앱에서만 들리고 마이크로 다시 들어오지 않는 경우")
    else:
        team = ("확인 필요", "선택한 앱에서 상대방 목소리도 나오는지 시험 녹화하세요.")

    if mic == "raw":
        me = ("포함", "실제 마이크 원본입니다. 앱에서 적용한 효과는 빠집니다.")
    elif mic == "cable" and voice:
        me = ("포함", "가상 마이크로 보내는 목소리와 현재 효과")
    else:
        me = ("제외", "녹화 마이크가 꺼져 있습니다." if mic == "off" else "목소리 송출이 꺼져 있습니다.")
    if all_audio and (local or voice):
        me = (("중복 주의", "마이크와 재생 소리에서 목소리가 겹칠 수 있습니다.")
              if me[0] == "포함" else ("포함 가능", "재생 중인 내 목소리가 담길 수 있습니다."))

    if mic == "cable" and chrome:
        browser = (("중복 주의", "Chrome 재생음과 가상 마이크 소리가 겹칠 수 있습니다.")
                   if all_audio else ("포함", "공유 중인 Chrome의 탭, 알림, 통화 소리"))
    else:
        browser = (("포함 가능", "공유를 꺼도 브라우저 재생음이 담길 수 있습니다.")
                   if all_audio else ("제외", "선택한 앱과 별도로 재생되는 Chrome 소리"))
    other = (("포함 가능", "메신저 알림과 다른 앱 소리도 확인하세요.")
             if all_audio else ("제외", "다른 앱에서 재생되는 소리와 알림"))
    return source, team, me, browser, other
