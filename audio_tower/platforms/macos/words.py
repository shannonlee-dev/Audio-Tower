"""macOS' words for what the screens name in the Windows build's (audio_tower.words): the
system, its settings, and BlackHole where Windows has VB-CABLE. Data only, so the launcher
can read it before any screen is imported."""

PAIRS = [
    # The virtual cable: BlackHole 2ch is one device that is both ends.
    ("VB-Audio 사이트에서 설치하세요.",
     "existential.audio에서 BlackHole 2ch를 설치하세요(무료, 터미널에서는 brew install blackhole-2ch)."),
    ("설치 프로그램이 Windows를 다시 시작하라고 하면 따르세요.",
     "설치한 뒤 Mac을 다시 시작해야 나타날 수 있습니다."),
    ("CABLE\u00a0Input과 CABLE\u00a0Output이", "BlackHole\u00a02ch가"),
    ("https://vb-audio.com/Cable/", "https://existential.audio/blackhole/"),
    ("CABLE Output으로", "BlackHole로"),
    ("CABLE Input으로", "BlackHole로"),
    ("CABLE Output", "BlackHole"),
    ("CABLE Input", "BlackHole"),
    ("VB-CABLE", "BlackHole"),
    # The system and its settings.
    ("Windows 설정 → 시스템 → 소리를 직접 여세요.", "시스템 설정 → 사운드를 직접 여세요."),
    ("Windows 소리 설정", "macOS 사운드 설정"),
    ("Windows를 다시 시작하면", "Mac을 다시 시작하면"),
    ("Windows", "macOS"),
    # The app mixer's boost is Audio Tower's own tap here, not a separate engine.
    ("Volume Booster 연결 중", "오디오 연결 중"),
    ("Volume Booster", "증폭"),
]
