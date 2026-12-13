#!/usr/bin/env bash
# Extend a private source copy; never edit the adjacent vocal-tune-engine checkout.
set -euo pipefail
cd "$(dirname "$0")/.."
source_dir="${VOCAL_TUNE_ROOT:-../vocal-tune-engine}/src"
test -f "$source_dir/api/ta_tune.cpp"
mkdir -p build
stage=$(mktemp -d "$PWD/build/grip.XXXXXXXX")
cp -R "$source_dir" "$stage/src"
(cd "$stage/src" && git apply --no-index -) < native/engine.patch
cp native/grip_tune.h "$stage/src/dsp/"
printf '%s\n' "$stage/src"
