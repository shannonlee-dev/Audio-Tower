# Audio Tower

PC 소리가 어디서 나서 어디로 가는지 한 화면에 보여 주고, 연결선을 눌러 바로 켜고 끄는 Windows 오디오 앱입니다.
음정을 보정(튠)한 목소리를 음성 채팅으로 보내고, PC에서 튼 MR과 함께 녹음할 수 있습니다.

![소리 길에서 내 목소리를 켜면 마이크에서 튠을 거쳐 듣는 장치와 가상 마이크까지 연결선이 그려지고, 다시 끄면 선이 빠지는 화면](docs/images/demo.gif)

## 주요 기능

- **소리 길**: 내 목소리, Chrome, 다른 앱의 소리가 튠과 Windows 기본 출력을 거쳐 가상 마이크와 듣는 장치로 가는 경로를 Windows가 알려 주는 실제 상태로 그립니다. 연결선을 누르면 그 길이 켜지거나 꺼집니다.
- **앱 마이크**: Chrome, Edge 등 앱마다 쓸 마이크를 소리 길에서 고릅니다(Windows).
- **튠한 목소리 송출**: 보정한 목소리를 VB-CABLE 가상 마이크로 보내면서 같은 소리를 이어폰으로 듣습니다.
- **Chrome 소리 공유**: Chrome에서 재생하는 소리만 골라 가상 마이크로 보냅니다.
- **앱별 믹서**: 앱마다 Windows 음량과 음소거를 바꾸고, 최대 400%까지 추가로 증폭합니다.
- **녹화 소리**: Windows에서 `Win+Alt+R`로 화면을 녹화할 때 영상에 어떤 소리가 들어갈지 미리 보여 줍니다.
- **녹음실**: 일곱 가지 실시간 튠 버전이나 원음으로 녹음하고, MR을 함께 녹음해 믹스 창에서 싱크를 맞춰 WAV로 내보냅니다.
- **키 찾기**와 **장면**: Chrome 반주의 키를 찾아 녹음실에 넣고, 자주 쓰는 장치·송출 설정을 저장해 단축키로 불러옵니다.

| 앱별 믹서 | 녹화 소리 | 녹음실 |
|---|---|---|
| ![앱별 믹서](docs/images/app-mixer.png) | ![녹화 소리](docs/images/recording-sound.png) | ![녹음실](docs/images/studio.png) |

## 요구 사항

- Windows 10 2004 이상, x64. MR 녹음과 Chrome 공유가 이 버전의 프로세스 단위 소리 캡처를 씁니다.
- [.NET 10 x64 런타임](https://dotnet.microsoft.com/download/dotnet/10.0). 앱별 믹서와 증폭을 맡는 볼륨 엔진이 씁니다.
- [VB-CABLE](https://vb-audio.com/Cable/). 가상 마이크로 보낼 때 필요합니다.
- 48 kHz를 지원하는 마이크와 이어폰. 튠 듣기 엔진은 48 kHz로만 동작합니다.

## 설치

### 소스에서 빌드해 이 PC에 설치

빌드에는 다음이 더 필요합니다.

- Windows용 [uv](https://docs.astral.sh/uv/), 또는 Python Launcher가 있는 Windows Python 3.12 이상(uv를 자동으로 설치합니다)
- .NET 10 SDK
- Volume Booster 소스. 기본 위치는 `%USERPROFILE%\__dev\volume-booster`이고, 다른 곳이면 `VOLUME_BOOSTER_ROOT`로 지정합니다.

프로젝트 폴더의 `build.bat`를 실행합니다. WSL에서는 다음과 같습니다.

```bash
WIN=$(wslpath -w "$PWD"); cd /mnt/c && cmd.exe /c "$WIN\\build.bat --no-pause"
```

`build.bat`는 `uv.lock`대로 `.venv-win`을 맞추고 테스트를 실행한 뒤, 볼륨 엔진과 EXE를 빌드하고 `dist\AudioTower-windows.zip`을 만들어 검증합니다. 마지막으로 `%LOCALAPPDATA%\Programs\AudioTower\`에 설치하고 바탕화면에 **Audio Tower** 바로가기를 만듭니다. `Build succeeded`가 출력되면 성공입니다.

- 업데이트 전에는 앱을 닫으세요. 실행 중이면 설치가 중단됩니다.
- 이전 실행 파일은 설치 폴더의 `previous-…` 폴더에 보관됩니다.

### 다른 PC에 설치

1. .NET 10 x64 런타임을 설치합니다.
2. `AudioTower-windows.zip`을 한 폴더에 모두 풉니다(`AudioTower.exe`와 `_internal`이 같은 위치).
3. 그 폴더에서 다음을 실행하면 `%LOCALAPPDATA%\Programs\AudioTower\`에 설치하고 바탕화면 바로가기를 만듭니다.

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install-shortcut.ps1
   ```

### macOS

Mac에서도 소리 길, 앱별 믹서, 녹화 소리, 녹음실, 키 찾기가 같은 화면으로 열립니다. Windows 기술은 macOS의 무료 대응 기술로 바꿨습니다(macOS 14.2 이상).

| 기능 | Windows | macOS |
| --- | --- | --- |
| 장치 목록·기본 출력·음량 | WASAPI 엔드포인트 | Core Audio HAL |
| 가상 마이크 | VB-CABLE | BlackHole 2ch (`brew install blackhole-2ch`) |
| Chrome 공유·키 찾기·MR 녹음 | 프로세스 루프백 | Core Audio 프로세스 탭 |
| 앱별 음량·음소거·추가 증폭 | Windows 세션 + Volume Booster | 앱을 음소거 탭으로 받아 같은 장치에서 다시 재생(여분 장치 불필요) |
| 녹화 소리 | Windows 화면 녹화(`Win+Alt+R`) | macOS 화면 기록(⇧⌘5). 옵션에서 고른 마이크만 담으므로 앱 소리는 가상 마이크로 보냅니다 |

처음 MR 녹음·공유·앱별 음량을 쓸 때 macOS가 "시스템 오디오 녹음" 허용을 묻습니다. 허용하지 않으면 탭이 무음만 내놓습니다. 앱별 음량과 음소거는 Audio Tower가 기억하고 열려 있는 동안 적용합니다.

Windows와 다른 점: 듣기는 전용 엔진 대신 PortAudio를 써서 지연이 더 깁니다(내장 마이크와 스피커, 튠 포함 약 71 ms로 추정). 화면 기록은 앱 소리를 담지 않으므로 녹화 소리의 "녹음할 오디오"에서 선택한 앱만이나 모두를 골라도 앱 소리는 제외로 표시됩니다. 작업 표시줄 배지는 독 아이콘에 나타납니다.

Apple 실리콘 MacBook Pro(macOS 26, 내장 마이크와 스피커, BlackHole 2ch)에서 엔진·헬퍼 빌드, 테스트, 앱 패키징, 녹음과 튠한 테이크 저장, MR 동시 녹음(알려진 재생 시각과 22 ms 이내), 앱별 음량·음소거·증폭의 출력 레벨과 원음 차단, 목소리·Chrome 공유·최종 입력 듣기를 함께 켠 송출(끊김 없음), 동시 듣기, 실제 Chrome 재생의 공유와 키 찾기를 확인했습니다. 외장 오디오 인터페이스와 블루투스 이어폰, 받는 앱(Discord 등), 권한 거절, 장치 분리는 아직 확인하지 않았습니다.

[uv](https://docs.astral.sh/uv/), Xcode Command Line Tools, [vocal-tune-engine](https://github.com/shannonlee-dev/vocal-tune-engine)(이 저장소와 같은 상위 폴더, 또는 `VOCAL_TUNE_ROOT`로 지정)이 필요합니다. BlackHole 같은 가상 장치는 따로 설치합니다.

```bash
uv sync
bash scripts/build-macos.sh
```

결과물은 `dist/Audio Tower.app`과 `dist/AudioTower-mac.zip`입니다(Apple 공증 없음). 처음 녹음할 때 마이크 접근을 허용하고, 설정은 `~/Library/Application Support/Audio Tower/`에 저장됩니다.

- 단축키는 `Ctrl` 대신 `⌘`, `Alt` 대신 `⌥`입니다(녹음 `⌘R`, 저장 `⌘S`, 튠 버전 `⌥1`~`7`). 화면에도 그렇게 표시됩니다.
- 듣기 지연은 내장 마이크와 스피커에서 약 65 ms입니다(튠 제외). 이 가운데 약 30 ms는 내장 마이크 자체의 지연이라, 오디오 인터페이스를 쓰면 줄어듭니다.
- 스피커로 들으면 마이크가 그 소리를 다시 받아 울립니다. 출력이 스피커이면 녹음실이 이어폰을 연결하라고 알립니다.

## 빠른 시작

튠한 목소리를 통화 앱으로 보내는 방법입니다.

1. **Audio Tower**를 엽니다. 첫 화면은 **소리 길**이고, 마이크와 Chrome 공유는 꺼져 있습니다.
2. **내 목소리** 카드에서 마이크를 고릅니다.
3. **가상 마이크** 카드의 **보내기**를 켭니다. 내 목소리를 함께 들으려면 **듣는 장치** 카드에서 그 장치 줄의 **목소리**를 켭니다.
4. **앱 마이크** 카드에서 음성 채팅 앱의 마이크를 **가상 마이크**로 고릅니다. 앱 설정에서 입력 장치를 **CABLE Output**으로 바꿔도 됩니다.
5. 툴바의 **최종 입력 듣기**로 채팅 앱이 받는 소리를 직접 들어 봅니다.

처음에는 스냅 VER1 튠이 적용됩니다. 다른 [튠 버전](docs/usage.md#튠-버전)은 녹음실이나 튠 카드에서 고릅니다. 모두 끄려면 **모두 중지**나 `Ctrl+Shift+X`를 누르고, 다른 단축키는 `F1`로 봅니다.

화면별 사용법은 [사용 안내](docs/usage.md)에 있습니다.

## 파일과 데이터

- **녹음**: `바탕화면\Song_Recordings\<날짜>\`에 WAV로 저장합니다. 형식과 폴더 구성은 [사용 안내](docs/usage.md#파일)에 있습니다.
- **설정**: `%LOCALAPPDATA%\SpeakingRecorder\`에 저장합니다. 이전 버전의 녹음 폴더와 설정을 그대로 씁니다.
- **네트워크**: Audio Tower는 인터넷으로 아무것도 보내지 않습니다. 소리는 사용자가 켠 경로로만 나갑니다.
- **Windows 설정**: 기본 출력 장치나 앱 음량은 사용자가 직접 고를 때만 바꿉니다.

## 알려진 한계

- 소리 길, 앱별 믹서, 녹화 소리, Chrome 공유, 키 찾기는 Windows에서만 동작합니다.
- Chrome 공유는 Chrome 프로세스 전체의 소리라 다른 탭, 통화, 알림도 들어갑니다. MR 녹음과 같은 캡처 엔진을 써서 동시에 켤 수 없습니다.
- 추가 증폭에는 쓰지 않는 물리 출력 장치가 하나 필요하고, 그 장치는 증폭 중에 음소거됩니다. 지연이 생기며, 독점 모드나 보호된 소리는 증폭되지 않을 수 있습니다.
- Windows는 기본 출력을 늘 장치 하나로 보내므로 그 연결선은 끌 수 없습니다.
- 레벨(dBFS)은 디지털 신호 크기입니다. 방 안 소음이나 상대방이 실제로 듣는 음량은 알 수 없습니다.
- 장치 종류는 Windows가 알려 주는 대로 표시합니다. 예를 들어 Realtek이 단자를 스피커로만 보고하면 이어폰과 스피커를 구분하지 못합니다.

## 개발

- 코드 구조와 설계 규칙: [docs/architecture.md](docs/architecture.md)
- 튠 버전 설계와 측정: [docs/tune-roadmap.md](docs/tune-roadmap.md)
- 화면 디자인: [DESIGN.md](DESIGN.md), 제품 방향: [PRODUCT.md](PRODUCT.md)

의존성은 `pyproject.toml`과 `uv.lock`으로 관리합니다. 바꿀 때는 `uv add`나 `uv remove`를 쓰고 바뀐 `uv.lock`을 함께 커밋합니다.

```bash
# WSL·macOS에서 테스트 (Windows 전용 검증은 build.bat에 포함)
QT_QPA_PLATFORM=offscreen uv run python -m unittest discover -s tests

# Windows에서 소스로 실행 (build.bat가 만든 환경)
.venv-win\Scripts\python.exe -m audio_tower
```

```powershell
# 녹음 폴더에 전용 아이콘 붙이기
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\install-recordings-icon.ps1 -FolderPath "$([Environment]::GetFolderPath('DesktopDirectory'))\Song_Recordings"
```

코드를 바꾼 뒤 설치된 앱을 갱신하려면 `build.bat`를 다시 실행합니다.

## 상표와 라이선스

Auto-Tune·AutoTune은 Antares Audio Technologies의 상표입니다. 이 앱의 "튠"·"하드튠"은 직접 구현한 음정 보정 기능이며 해당 제품이나 회사와 관련이 없습니다. 내부 Classic 엔진은 특허 US5973252에 공개된 고전 음정 보정 원리를 직접 구현했습니다.

자체 코드는 [MIT 라이선스](LICENSE)로 제공합니다. 포함된 외부 구성 요소의 고지는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 있습니다.
