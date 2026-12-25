# 아키텍처

Audio Tower의 코드 구성과 바꾸기 전에 알아야 할 설계 결정을 정리한다. 화면 사용법은 [사용 안내](usage.md), 튠 버전의 DSP 설계와 측정은 [튠 설계](tune-roadmap.md)에 있다.

녹음 코어(`core/`)에 튠 엔진(`tune/`), 상태 관리(`ui/`), Qt 화면(`qtui/`)을 붙인 구조다. 코어는 화면도 Windows API도 모르고, 오디오 장치는 밖에서 넘겨받는다(앱에서는 `sounddevice`, 테스트에서는 가짜 객체).

## 구조

```text
audio_tower/
├── __main__.py        진입점(python -m audio_tower, EXE): DPI, QApplication과 테마, sounddevice 조립
├── config.py          앱 이름, 녹음 폴더·설정 파일 이름, 설정 읽기와 원자적 저장
├── bootstrap.py       실행 환경별 플랫폼 구현 선택
├── ports.py           컨트롤러와 플랫폼 구현 사이의 계약
├── platforms/
│   ├── windows/       desktop, devices, console, native, endpoints, chrome, stereo, booster, apps
│   └── macos/         desktop, devices, console (coreaudio, endpoints, host, native, stereo, apps, words)
├── core/              GUI·Windows·드라이버 import 금지 (tests/test_architecture.py)
│   ├── recorder.py    작업 스레드 하나가 스트림과 WAV(+MR)를 소유, 이벤트 큐로 보고
│   ├── wav.py         파일명 예약(배타적 생성), PCM 기록, 실패 시 성공한 블록까지 보존
│   ├── takes.py       테이크 목록, 숨김 .raw(원본·처리 기록)와 .mr(MR·믹스 설정) 위치
│   ├── pcm.py         16비트 PCM 공통 처리(audioop)
│   ├── levels.py      최근 3초 RMS
│   ├── meter_text.py  레벨 표시 문구, 최종 입력 목표
│   ├── routes.py      활성 출력·세션 판정, 장치 이름, 듣는 장치 줄 선택
│   ├── screen_capture.py     사용자가 고른 조건에 따른 녹화 예상
│   ├── scenes.py      장면에 담는 설정(Setup), 번호, 이름 규칙, 저장 형식. 튠은 담지 않음
│   ├── keyfind.py     키 찾기: 크로마와 장·단조 프로필 상관, 멈춤 규칙, 작업 스레드
│   ├── chime.py       분석 완료 띠링 합성과 재생
│   ├── mix.py         목소리와 MR 믹스: 재생, 파형, 내보내기
│   └── monitor.py     라이브 듣기: DLL 엔진 우선, 실패하면 PortAudio duplex
├── tune/
│   ├── native.py      ta_tune.dll 바인딩(C ABI v21), 엔진 번호와 프리셋 상수
│   ├── presets.py     공개 튠 버전 표(이름, 엔진, 믹스 규칙)
│   ├── render.py      테이크 오프라인 튠, 잔향 꼬리
│   ├── notes.py       음 이름, 비트 키 스케일
│   └── ta_tune.dll
├── ui/
│   ├── controller.py  RecorderApp: 녹음·듣기·튠 상태
│   ├── routing.py     엔진과 Windows 상태를 한 번 읽어 모든 화면이 쓰는 경로로 조립
│   ├── scenes.py      장면 읽기와 불러오기(클릭과 같은 핸들러를 순서대로 호출), 되돌리기
│   └── dialogs.py     알림·질문·파일 선택(Qt 앱이면 Qt 시트, 아니면 tkinter)
└── qtui/              PySide6 화면 (디자인: DESIGN.md)
    ├── theme.py       팔레트(역할 색 고정), Pretendard, 스타일시트
    ├── kit.py         컨트롤러가 쓰는 Tk 호환 래퍼(Root, Var, Action, Combo)와 공용 위젯
    ├── shell.py       창 틀: 사이드바(보기, 상태)와 툴바
    ├── console.py     앱 조립: 화면 전환, 툴바 동작, 소리 길 페이지와 출력 관리
    ├── paths.py       소리 길: 카드, 연결선, 소리 요약
    ├── stations.py    Windows 장치 목록
    ├── app_mixer.py   앱별 믹서(Windows 세션 음량, Volume Booster)
    ├── screen_capture.py     녹화 소리
    ├── song.py        녹음실(SongView)
    ├── song_takes.py  테이크 목록
    ├── mixer.py       믹스 창(MixerWindow)
    ├── keyfind.py     키 찾기(KeyFinder)
    └── dialogs.py     알림·질문 시트
tests/                 모듈별 test_<모듈>.py, tests/legacy는 옛 Tk 화면(컨트롤러 회귀 테스트용)
scripts/               배포 ZIP 검증, 바로가기·폴더 아이콘 설치, DLL 빌드
native/                vocal-tune-engine에 덧붙이는 패치와 그립 엔진 헤더
```

## 계층과 플랫폼 경계

- `bootstrap.select_platform()`이 실행 환경을 고르고, 컨트롤러와 화면은 `ports.Platform`으로 받은 구현만 쓴다. 공통 화면이나 코어가 플랫폼 구현을 직접 import하면 `tests/test_platforms.py`가 실패한다. 코어에는 장치 정책과 스트림을 주입한다.
- 단축키는 `qtui/kit.py`가 키보드의 네이티브 키 코드로 읽는다(한글 입력 중에도 동작). Windows는 가상 키, macOS는 키 위치 코드(kVK)라서 표가 따로 있고(`kit.NATIVE_KEYS`), macOS에서는 표기도 `⌘`·`⌥`로 바꾼다(`kit.key_text`).
- 컨트롤러는 Qt 이전부터 쓰던 Tk식 호출(`root.after`, `Var`, `configure(state=…)`)로 화면을 다룬다. `qtui/kit.py`가 이 호출을 Qt로 구현하므로 컨트롤러는 tkinter를 import하지 않는다. 화면 클래스(`SongView`)는 `qtui/song.py`에서 가져온다.
- 콘솔 서비스(소리 길, 앱별 믹서, 녹화 소리, Chrome 공유)는 두 플랫폼이 같은 모양으로 넘긴다. WASAPI 듣기, 녹음 탭, 루프백은 `platforms/windows/native.py`가 맡는다. macOS는 `native/macos/at_audio.mm`(Core Audio 장치·프로세스·프로세스 탭, C ABI)를 `platforms/macos/coreaudio.py`로 읽고, Windows 볼륨 엔진과 같은 상태 사전을 `host.py`가 만든다(`Direct`: 앱이 내던 장치에서 바로 증폭). 듣기는 PortAudio이고 동시 듣기의 두 번째 출력은 `core.monitor.Mirror`가 맡는다(`devices.software_mirror`). Chrome 공유와 최종 입력 듣기는 헬퍼가 Core Audio 안에서 재생한다: 한 프로세스가 PortAudio 스트림 여러 개를 같은 장치에 열면 서로 버퍼를 바꿔 소리가 끊긴다. 화면 문구는 Windows 빌드의 낱말로 한 번만 쓰고 `audio_tower.words.say`가 플랫폼의 낱말(`platforms/macos/words.py`)로 바꾼다. PortAudio에 넘기는 버퍼 요청(`devices.monitor_options`)은 플랫폼이 정한다: Windows는 `"low"`, macOS는 5 ms 요청에 128프레임 블록이다(`"low"`는 MacBook에서 입력만 약 120 ms를 잡는다).
- 가상 장치가 목록에 있다고 송출에 성공한 것은 아니다. 열린 경로는 `Monitor.open_outputs`로 확인한다.
- 공용 `utils.py`나 거대한 상수 파일을 만들지 않는다. 상수는 쓰는 모듈에 둔다.

## 스레드와 녹음

1. 오디오 콜백은 PCM을 크기 제한 큐에 넣기만 한다. 파일과 위젯에 손대지 않는다.
2. 녹음 작업 스레드 하나가 스트림과 WAV를 열고 끝까지 소유한다. 종료 때는 스트림을 먼저 멈추고, 남은 큐를 쓰고, 헤더를 확정한다.
3. UI 스레드는 `root.after` 폴링으로 이벤트를 받는다. 마이크 조회와 테이크 스캔도 별도 스레드에서 한다.
4. `Recorder.start`는 비동기다. `("started", …)`를 받기 전에는 마이크가 열렸다고 가정하지 않고, 파일은 `("finished", RecordingResult)` 뒤에 읽는다.
5. Windows 장치 객체(`platforms/windows/endpoints.py`)는 Qt UI 스레드에서만 보관하고 해제한다.

## 듣기와 튠

- `NativeMonitor`(DLL의 C++ WASAPI 엔진)가 우선이다. 마이크는 내 목소리를 MiniFuse로 들을 때만(출력 이름으로 판단) 가능하면 독점으로 열고, 나머지는 다른 앱도 쓰도록 공유로 연다(듣기를 켜고 끄면 엔진이 다시 열리면서 바뀐다). 헤드폰은 저지연 공유 모드(실패하면 일반 공유 모드)로 열고, 튠은 엔진의 오디오 스레드에서 돈다. 엔진은 48 kHz 고정이다.
- 엔진이 마이크를 독점하면 녹음기는 `NativeCaptureAudio`로 같은 샘플을 받는다. 녹음 중 듣기를 끄면 엔진은 음소거만 하고 녹음이 끝난 뒤 멈춘다.
- 엔진을 못 쓰면 PortAudio 경로로 바뀐다. 녹음과 별도 스트림이고 마이크를 독점하지 않는다.
- 동시 출력은 `ta_monitor_start_dual`로 한 번 보정한 소리를 로컬 출력과 CABLE Input에 보낸다. 두 번째 장치는 독립 FIFO로 클록을 맞춘다.
- 튠 버전의 이름, 엔진, 믹스 규칙은 `tune/presets.py`의 표 하나가 정하고 화면과 렌더가 함께 쓴다. 원음(`DRY`)은 튠이 아니라서 녹음실에서는 버전 버튼(`TUNES`) 위의 별도 스위치지만, 컨트롤러에서는 버전 4로 다루며 다른 버전과 동시에 켜지지 않는다. 모든 버튼이 꺼지면 처리를 우회하고, 엔진이 멈추면 모든 버튼이 꺼진다.
- 라이브에서는 그립·글라이드·플로우·무대 상태를 따로 두고 전환할 때 교차 페이드한다. 파일 렌더는 선택한 버전 하나만 초기화한다. 버전별 DSP는 [튠 설계](tune-roadmap.md#버전별-설계)를 본다.

## MR 녹음과 믹스

- 녹음을 시작하면 `platforms/windows/native.py`의 `LoopbackCapture`가 DLL의 process loopback으로 이 프로세스 트리를 뺀 PC 소리를 48 kHz 스테레오로 받는다. 그래서 듣기(같은 프로세스) 소리는 MR에 들어가지 않는다.
- 녹음 작업 스레드가 MR도 소유한다. 마이크보다 먼저 시작해 50 ms마다 `.mr/<이름>.wav`에 쓰고 마이크와 함께 멈춘다. MR 실패는 테이크를 실패시키지 않는다(`RecordingResult.backing_error`). 디지털 무음 MR은 지운다.
- **정렬**: DLL 캡처의 프레임 k는 `start_time + k/48000`(QPC, `time.perf_counter`와 같은 시계)이고 재생이 없는 구간은 무음으로 채운다. 녹음기는 목소리 시작 시각을 `.mr/<이름>.json`의 `voice_start_ms`에 남긴다. DLL로 녹음하면 장치가 찍은 첫 프레임 시각(`ta_monitor_tap_start_time`)을, PortAudio로 녹음하면 첫 콜백 시각에서 블록 길이를 뺀 값을 쓴다. DLL 탭은 끊긴 프레임을 무음으로 채우므로(채운 길이는 `voice_gaps_ms`) 입력이 끊겨도 목소리가 MR보다 앞당겨지지 않는다.
- 믹스는 `mix.LATENCY_MS`(11 ms)를 빼고 사용자의 싱크를 더해 목소리를 놓는다. 11 ms는 다른 앱이 낸 클릭을 헤드폰 누설로 마이크가 들은 측정값(MiniFuse, 두 녹음 경로, 10회: −4~26 ms, 한 테이크 안에서는 0.1 ms 이내로 일정)의 가운데다. 120초 측정에서 마이크와 MR 사이 드리프트는 없었다.
- 믹스 계산은 `audioop`(Python 3.13부터 `audioop-lts`)로 한다. 내보내기는 전체 피크를 먼저 구한 뒤 같은 배율을 적용한다. 믹스 설정(음량·음소거·싱크)은 같은 JSON에 저장하고 솔로는 저장하지 않는다. 원본 WAV는 바꾸지 않으며, 튠은 목소리 파일만 바꾸므로 MR과의 정렬이 유지된다.

## 튠한 테이크

- 녹음은 항상 원본을 저장한다. 시작할 때 튠이 켜져 있었으면 저장 뒤 별도 스레드가 `tune.apply_to_take`로 임시 파일에 렌더하고 검증한 다음, 원본을 `.raw/`로 옮기고 교체한다. 실패하면 원본이 남는다.
- 처리 기록은 `.raw/<이름>.json`(`{"tune": true}`)이다. 기록 없는 옛 원본은 튠으로, 제거된 노이즈 게이트가 남긴 `{"tune": false, "gate": true}`는 `게이트` 배지로 읽는다.
- 라이브와 파일은 같은 DSP 설정을 쓴다. mode3 체인(에코 등)을 쓰는 파일은 오토 레벨을 테이크 전체의 유성 RMS로 시작하고 잔향 꼬리를 최대 2초(무대는 4초) 더 담는다.

## 소리 길과 Windows 연동

- **장치 정보**: `endpoints.py`가 Windows Core Audio에서 활성 장치, 역할, 피크, 음량, 음소거를 읽는다. 장치는 이름을 해석하지 않고 Windows 속성으로 알아본다. 제목은 `PKEY_DeviceInterface_FriendlyName`(중복 번호 `2- ` 제거), 이어폰·스피커 구분은 `PKEY_AudioEndpoint_FormFactor`이고, 라인 출력은 뒤 연결을 모르므로 "라인 출력"으로만 쓴다. 마이크와 같은 기기의 출력은 `PKEY_Device_ContainerId`가 같은 장치다(`routes.companion`).
- **기본 출력 변경**: `endpoints.set_default`가 IPolicyConfig(문서화되지 않았지만 Windows 7부터 같은 인터페이스, EarTrumpet·SoundSwitch와 같은 방식)로 eConsole·eMultimedia 역할만 바꾼다. 통신 역할과 CABLE Input은 건드리지 않고, 사용자가 고를 때만 바꾼다.
- **앱 마이크**: `platforms/windows/microphones.py`가 Windows의 앱별 입력 장치(`Windows.Media.Internal.AudioPolicyConfig`, 문서화되지 않은 인터페이스로 EarTrumpet과 같은 방식)를 읽고 쓴다. Windows는 오디오를 쓴 적이 있는 프로세스로만 설정을 받으므로(Chrome은 창이 아니라 오디오 서비스 프로세스) 같은 이름의 프로세스 가운데 받는 것에 보내고, 없으면 나타날 때까지 들고 있는다. 설정은 exe마다 남고 이미 열린 스트림은 옮기지 않는다. COM 객체는 전용 작업 스레드 하나가 소유하며, 소리 길이 보일 때 3초마다 깨운다. 행 구성은 `core/app_mics.py`가 맡고, macOS에는 이 서비스가 없어 카드도 없다.
- **Chrome 공유**: `chrome.py`가 Chrome 창을 소유한 chrome.exe 핸들을 유지한다. `ta_loopback_start_process`는 지정 PID 트리만 담고 PID 0을 거부한다. `stereo.py`가 이 소리를 CABLE Input의 별도 공유 스트림에 쓰고, 튠한 목소리와의 합산은 Windows가 한다.
- **루프백은 프로세스당 하나**: MR 녹음, Chrome 공유, 키 찾기가 DLL 루프백 하나를 나눠 쓴다. 공유 중에는 MR 녹음을 시작할 수 없다. 키 찾기는 공유가 켜져 있으면 `StereoSend.tap`으로 공유가 읽는 블록을 받고, 아니면 자기 캡처를 연다. 녹음 시작(`controller.start`)과 공유 켜기(`console.toggle_share`: 스위치, 다시 켜기, 장면) 전에 `console.release_loopback()`이 분석을 멈춘다.
- **볼륨 엔진**: `booster.py`가 표준 입출력으로 VolumeBooster.ConsoleHost와 로컬 JSON을 주고받는다. 음성 데이터는 오가지 않는다. 유휴 상태에서는 2초, 출력·듣기·공유·믹서·증폭 사용 중에는 220 ms마다 조회하고, 조작과 종료 요청은 대기를 깨운다. Audio Tower가 끝나 입력이 닫히면 호스트가 우회와 음소거를 되돌린다.
- **상태 조립**: `ui/routing.py`가 `Monitor.open_outputs`(시작에 성공한 스트림의 출력 이름, 정지·타임아웃 뒤에는 빈 튜플), 장치 목록, 공유와 최종 듣기 상태를 한 번 읽고, `core/routes.py`가 열린 경로를 판정한다. 소리 길과 녹화 소리가 같은 결과를 쓴다. 같은 이름의 여러 장치를 구별하는 데는 한계가 있다.
- **작업 표시줄 배지**: `platforms/windows/taskbar.py`가 `ITaskbarList3::SetOverlayIcon`으로 작업 표시줄 아이콘에 상태 링을 얹는다. 링 그림은 `qtui/taskbar.py`가 창 DPI의 작은 아이콘 크기로 그리고, 링의 색이나 상태 문장이 바뀔 때만 호출한다. 작업 표시줄이 거절하면 2초 뒤에 다시 시도하며, 틱을 막지 않는다. Windows 밖에서는 아무것도 하지 않는다.
- **갱신 비용**: 소리 길은 레벨만 매 틱 바꾸고, 연결선 배치는 선이나 글자가 바뀔 때만 다시 계산한다. 장치 목록은 Windows가 같은 객체의 미터 값을 바꾸므로 표시 값과 객체 식별자를 함께 비교한다. 녹음실은 화면에 보이면서 녹음이나 음정 추적이 있을 때만 프레임 타이머를 돌리고, 믹스 창은 재생 중에만 40 ms 타이머로 재생 위치를 그린다.

<a id="소리-지도-규칙"></a>

## 소리 길 규칙

오디오를 보내거나 듣는 기능, 증폭, 장치 선택을 바꾸면 이 규칙에 맞춰 카드, 연결선, 상태 표시와 테스트를 함께 고친다.

1. **실제 경로만 그린다.** 선은 열린 모니터와 미리듣기 장치, Windows 활성 세션, 장치 목록과 기본 출력으로 정한다. 선택만 한 출력은 대기다. 신호가 잠깐 조용해져도 열린 연결을 지우지 않고, 미터만으로 다른 앱의 경로를 켜지 않는다. 입력을 연 앱이 실제로 상대에게 전달하는지는 알 수 없으므로 그렇게 표시하지 않는다. 가상 마이크 → 앱 마이크 선도 앱이 CABLE Output을 실제로 열었을 때만 켜고, 골라 두기만 했으면 대기다.
2. **소리가 나는 출력은 모두 보인다.** 장치 미터가 −60 dBFS를 넘고 음소거가 아니면 켜진 줄로 그린다. 듣는 장치 카드는 두 줄이다. 첫 줄은 내 목소리의 장치, 둘째 줄은 `routes.second_lane` 순서(Chrome이 재생 중인 다른 장치 → 소리가 나는 장치, 기본 출력 먼저 → 기본 출력 → 마이크와 같은 기기의 출력)다.
3. **선마다 자기 연결만 바꾼다.** 목소리·가상 마이크·공유 선은 각 스위치와 같고, 앱 소리 출력 → 장치 선은 그 장치를 기본 출력으로 만든다. 켜진 기본 출력 선은 끌 수 없다고 알린다(Windows는 출력 없음을 지원하지 않는다). 튠 선은 마이크를 끄지 않는다.
4. **동시 듣기**: 둘째 줄의 목소리(`voice_target`)는 내 출력으로 듣는 중이면 엔진의 두 번째 출력을 열고, 가상 마이크로 보내거나 공유 중이거나 마이크가 꺼져 있으면 듣는 장치만 옮긴다. 옮겨도 떠난 장치는 첫 줄에 남고 그쪽으로 돌아가는 선(`voice_home`)이 생긴다. 두 장치로 듣다가 송출을 켜면 추가 듣기를 멈춘다.
5. **색은 역할에 고정한다.** 내 목소리 초록, Chrome·앱 파랑, 가상 마이크 주황, 최종 입력 듣기 보라, 꺼진 길은 회색 점선이다. 음소거와 조회 실패는 글자로도 표시한다.
6. **상태를 임의로 바꾸지 않는다.** 화면 갱신은 장치 선택과 송출 상태를 바꾸지 않는다. 최종 입력 듣기는 꺼진 채 시작하고, Audio Tower 자신은 외부 수신 앱 목록에서 뺀다. VB-CABLE의 양 끝 중 하나가 사라지면 공유와 최종 듣기를 멈춘다. 장치가 빠지면 남은 선과 클릭 대상을 정리하고, 다시 연결되면 상태를 다시 읽는다.
7. **테스트**: 경로 판정은 `tests/test_routes.py`, 카드·연결선·장치 목록과 클릭 동작은 `tests/test_paths.py`, 소리 요약은 `tests/test_summary.py`, 공유와 최종 듣기의 오디오 복사는 `tests/test_console.py`에서 확인한다. 장치 교체, 실패, 무음, 음소거, 창 최소 크기를 포함하고 실제 장치에서 확인한 범위를 보고한다.

## 네이티브 DLL

`tune/ta_tune.dll`은 같은 저자의 [vocal-tune-engine](https://github.com/shannonlee-dev/vocal-tune-engine)(MIT)에 이 저장소의 패치를 더해 빌드한다. 엔진 번호는 0(스냅, 하드튠), 1(자연, Classic), 2(에코·원음·믹스, mode3 보컬 체인), 3(그립), 4(글라이드), 5(플로우), 6(무대)이다.

- `scripts/prepare-grip.sh`가 `VOCAL_TUNE_ROOT`(기본 `../vocal-tune-engine`)의 소스를 `build/` 아래로 복사하고, 그 복사본에만 `native/engine.patch`와 `native/grip_tune.h`를 적용한다. 원래 체크아웃은 수정하지 않는다. 기준 소스는 `.github/workflows/desktop.yml`에 고정한 커밋이다.
- 기준 커밋 이후의 C API 변경(v14~v21)은 모두 `native/engine.patch`에 있다. `tune/native.py`는 로드할 때 `ta_version()`이 21인지 확인한다. v21은 키 없이(비트 키 크로매틱) 모든 엔진을 하드 크로매틱 튠으로 두고(부르는 음에서 키를 찾지 않음), 플로우 엔진(5)에도 믹스를 붙인다.
- 믹스 스위치(`ta_set_mix`, `ta_monitor_set_mix`)는 튠 단계를 뺀 mode3 체인을 스냅·자연의 튠 뒤나 원음 뒤에 붙인다. 설정은 `song-settings.json`의 `mix`에 저장한다.

Windows에서 네이티브 코드를 바꾸면 WSL에서 DLL을 다시 빌드한 뒤 앱을 빌드한다. Visual Studio x64 C++ 도구와 Windows SDK가 필요하다. 교체한 DLL을 옛 DLL을 연 Windows 프로세스(테스트 실행 등)가 아직 쥐고 있으면, 새로 뜬 프로세스도 같은 경로의 옛 이미지를 받는다. 그 프로세스가 끝난 뒤 검증한다(`ta_version()`이나 바뀐 동작으로 확인). 일반 앱 빌드는 저장소의 DLL을 그대로 쓴다. macOS 빌드(`scripts/build-macos.sh`)도 같은 준비 단계를 거친다.

```bash
bash scripts/build-grip-windows.sh   # DLL 빌드 후 audio_tower/tune/ta_tune.dll 교체
bash scripts/test-grip-dsp.sh        # 같은 복사본에 native/engine-tests.patch를 적용해 엔진 DSP 테스트
```

`tests/test_tune.py`의 옛 DLL 비교 테스트는 `.superpowers/testdata/`(Git 제외)에 기준 DLL이 있을 때만 실행된다.

## 검증

- **녹음·저장**: 실제 WAV를 다시 읽는 테스트로 샘플, 종료 직전 데이터, 오류 시 보존을 확인한다.
- **화면**: Qt offscreen 테스트(`QT_QPA_PLATFORM=offscreen`)로 단축키, 상태 전환, 종료 선택을 확인하고, 화면은 offscreen 캡처로 눈으로 확인한다.
- **배포**: `build.bat`가 폴더형 EXE를 만들고 `scripts/package_release.py`가 고지 원문, DLL 포함, ASIO DLL 제외와 ZIP 무결성을 검증한다. `install-shortcut.ps1`은 새 파일을 모두 복사한 다음 기존 실행 파일과 의존성을 함께 백업하고 교체한다.
- 아이콘과 DLL 경로는 소스 실행과 PyInstaller 추출 경로(`sys._MEIPASS`)를 모두 처리한다.
