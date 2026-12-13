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
QT_QPA_PLATFORM=offscreen uv run --locked python -m unittest discover -s tests
uv run --locked python -m PyInstaller --clean --noconfirm AudioTower-mac.spec
app="dist/Audio Tower.app"
codesign --verify --deep --strict "$app"
plutil -extract NSMicrophoneUsageDescription raw "$app/Contents/Info.plist"
ditto -c -k --keepParent "$app" dist/AudioTower-mac.zip
