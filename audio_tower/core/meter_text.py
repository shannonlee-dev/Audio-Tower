"""Labels for signal levels and the final voice-chat send."""

from ..words import say

def db_label(value):
    if value is None:
        return "측정 대기"
    return "무음" if value <= -100 else f"{value:.1f} dBFS"


def send_level(value, voice, chrome):
    label = db_label(value)
    if value is None or value <= -100:
        return say("CABLE Output"), label
    source = "목소리와 Chrome" if voice and chrome else "목소리" if voice else "Chrome"
    return source, label


# Voice chat sounds even with other people at about -20 dBFS (3 s average) on CABLE Output.
SEND_TARGET = -20
SEND_MARGIN = 6


def send_target(value):
    """Guide text for the final input level, and "low" / "ok" / "high" ("" when silent)."""
    text = f"최종 입력 목표 약 {SEND_TARGET} dBFS"
    if value is None or value <= -100:
        return text, ""
    tone = ("low" if value < SEND_TARGET - SEND_MARGIN else
            "high" if value > SEND_TARGET + SEND_MARGIN else "ok")
    return text + ", " + {"low": "작음", "ok": "적당", "high": "큼"}[tone], tone
