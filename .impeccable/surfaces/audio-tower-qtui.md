---
version: 1
slug: "audio-tower-qtui"
primary_target: "audio_tower/qtui"
related_targets: []
---

# Audio Tower app shell (all four views)

Mode: operate. Audience: the owner alone (see PRODUCT.md), a Korean gamer and streamer glancing over from a full-screen game in a dark room. Job: see and switch where every sound goes, tune and send the voice, record and mix covers. Must keep: the sound-path drawing (owner's pick, 2026-12-18) with its truth rules (real paths only, every sounding output lit, each connection switchable where it is drawn), product behaviour, and the keyboard shortcuts. Owner standing preference: modern and refined is non-negotiable; macOS/Apple feel pinned by the owner.

## Direction contract

THESIS: A macOS-native dark app where every sound is a rounded card with an Activity-style level ring, and the sound path is drawn as smooth connectors between cards around one centre axis: where it starts on the left, what it passes through in the middle, where it is heard on the right. It refuses the category default: vertical channel strips with a neon accent.

OWN-WORLD: macOS dark appearance. Window #1c1c1e, sidebar #252527 with a rounded grey selection, cards #2c2c2e radius 14 with a 1px #3a3a3c edge, secondary text #98989d, separators #38383a. Apple system colours carry fixed roles: voice green #30d158, apps blue #0a84ff, virtual mic orange #ff9f0a, final listen purple #bf5af2, red #ff453a for recording, clipping and errors. Off paths are thin grey dashed connectors. Standard Mac controls only: green switches, popup buttons with up-down chevrons, segmented controls, bordered push buttons. Pretendard with tabular figures; 20px semibold titles, 13px body, 11px secondary.

STORY: The owner glances at the 소리 길 view and reads, card by card, what makes sound, what it passes through and where it is heard, with live rings; flips a switch or a connector to change a path; reads the three-line summary of what Discord hears, what the headphones hear and what a recording will hold; then returns to the game. 앱별 믹서 and 녹화 소리 read as Settings-style grouped lists; 녹음실 centres a large ring as the record control.

FIRST VIEWPORT: Mac window: left sidebar 220px with 보기 (소리 길, 앱별 믹서, 녹화 소리, 녹음실) and a 상태 footer with a 14px ring and one status sentence. Unified toolbar: page title 20px semibold left; 최종 입력 듣기 switch and 모두 중지 button right. Content: three columns (소리 나는 곳, 거치는 곳, 들리는 곳) around a centre axis; cards 내 목소리 (V), Chrome (C) and 다른 앱 (real app icons) left, 튠 and 앱 소리 출력 (the Windows default output, device only) centre, 가상 마이크 (M) and 듣는 장치 (a device list, one equal row per output with its own 목소리 switch) right, joined by role-coloured curves that land on the device rows; below, a three-part summary band and a colour key. Primary action: each card's switch and popup.

FORM: macOS Activity-ring cards (owner-pinned macOS/Apple look; the roll's assigned direction, 7th on my list), seed:04fec142e05376fd. Raises: centre-axis symmetry (labanotation); one ring glyph at three exact sizes 14, 44, 220 (Emigre specimen); V/C/M codes shared across views (doujin catalog); state changes never move or resize a card (split-flap); one dB scale for every ring (botanical folio). Signature motion: rings sweep to the live level with Apple-style easing; a connector draws along its curve when a path turns on.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Unresolved
- Studio 녹음실 composition below the record ring: pitch and takes as grouped cards in the same world.
- Whether Windows 11 Mica backdrop can be enabled for the sidebar on the target machine.
