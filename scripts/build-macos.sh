#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $(uname -s) != Darwin ]]; then
    echo "macOS and Xcode Command Line Tools are required." >&2
    exit 1
fi
src=$(bash scripts/prepare-grip.sh)
xcrun clang++ -std=c++20 -O3 -dynamiclib -I"$src" "$src/api/ta_tune.cpp" \
    -install_name @rpath/libta_tune.dylib -o audio_tower/tune/libta_tune.dylib
# Core Audio devices, processes and process taps (소리 길, the app mixer, MR, sharing).
xcrun clang++ -std=c++20 -O2 -fobjc-arc -dynamiclib -framework Foundation -framework CoreAudio \
    native/macos/at_audio.mm -install_name @rpath/libat_audio.dylib \
    -o audio_tower/platforms/macos/libat_audio.dylib
QT_QPA_PLATFORM=offscreen uv run --locked python -m unittest discover -s tests
# The app's icon: the PNG at Finder's sizes, packed by iconutil.
iconset=build/AudioTower.iconset
rm -rf "$iconset" && mkdir -p "$iconset"
for size in 16 32 128 256 512; do
    sips -z $size $size assets/audio-tower.png --out "$iconset/icon_${size}x${size}.png" >/dev/null
    sips -z $((size * 2)) $((size * 2)) assets/audio-tower.png --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$iconset" -o build/AudioTower.icns
uv run --locked python -m PyInstaller --clean --noconfirm AudioTower-mac.spec
app="dist/Audio Tower.app"
codesign --verify --deep --strict "$app"
plutil -extract NSMicrophoneUsageDescription raw "$app/Contents/Info.plist"
ditto -c -k --keepParent "$app" dist/AudioTower-mac.zip
