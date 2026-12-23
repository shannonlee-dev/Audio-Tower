"""macOS' words for what the screens name in the Windows build's (audio_tower.words): the
system, its settings, and BlackHole where Windows has VB-CABLE. Data only, so the launcher
can read it before any screen is imported."""

PAIRS = [
    # Keys as a Mac's keyboard names them (Qt's Control is ⌘ here).
    ("Ctrl+Shift+", "⇧⌘"),
    ("Ctrl+", "⌘"),
    ("Alt+", "⌥"),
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
    # The app mixer: Audio Tower itself holds each app's volume (a muted tap played again).
    ("Windows가 앱별 음량과 음소거를 기억합니다.",
     "Audio Tower가 앱별 음량과 음소거를 기억하고, 열려 있는 동안 적용합니다."),
    ("추가 증폭할 수 있는 앱은 볼륨 엔진이 정하고, Audio Tower에서 넣을 수 없습니다.",
     "소리를 내는 앱은 모두 추가 증폭할 수 있습니다."),
    ("Windows 음량", "앱 음량"),
    # 녹화 소리: macOS' own screen recording (⇧⌘5) in place of Xbox Game Bar. It records the
    # microphone picked in its 옵션 menu, so sound reaches a video through the virtual mic.
    ("Xbox Game Bar 녹화를 준비합니다. Game Bar에서 고른 것과 같게 맞추면 아래에 녹화될 소리를 보여 줍니다.",
     "macOS 화면 기록(⇧⌘5)을 준비합니다. 화면 기록은 옵션에서 고른 마이크의 소리를 담으므로, "
     "앱 소리는 가상 마이크(BlackHole)로 보내야 영상에 들어갑니다."),
    ("10초 시험 녹화 후 Win + G 갤러리에서 실제 소리를 확인하세요.",
     "10초 시험 녹화 후 저장된 영상에서 실제 소리를 확인하세요."),
    ("Windows 설정 → 게임 → 캡처를 직접 여세요.", "⇧⌘5를 눌러 화면 기록을 직접 여세요."),
    ("Windows 캡처 설정", "화면 기록 열기"),
    ("Windows 캡처", "macOS 화면 기록"),
    ("Game Bar가 담는 소리와 마이크", "화면 기록이 담는 마이크"),
    ("Game Bar 입력", "화면 기록 옵션의 마이크"),
    ("Xbox Game Bar", "macOS 화면 기록"),
    ("Game Bar", "화면 기록 옵션"),
    # The system and its settings.
    ("Windows 설정 → 시스템 → 소리를 직접 여세요.", "시스템 설정 → 사운드를 직접 여세요."),
    ("Windows 소리 설정", "macOS 사운드 설정"),
    ("Windows를 다시 시작하면", "Mac을 다시 시작하면"),
    ("Windows", "macOS"),
    # The app mixer's boost is Audio Tower's own tap here, not a separate engine.
    ("Volume Booster 연결 중", "오디오 연결 중"),
    ("Volume Booster", "증폭"),
]
