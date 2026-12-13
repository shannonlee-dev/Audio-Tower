#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
src=$(bash scripts/prepare-grip.sh)
script=$(wslpath -w "$PWD/scripts/build-grip.ps1")
win_src=$(wslpath -w "$src")
(cd /mnt/c && powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$script" -Source "$win_src")
test "$(head -c 2 "$src/ta_tune.dll")" = MZ
cp "$src/ta_tune.dll" audio_tower/tune/ta_tune.dll
