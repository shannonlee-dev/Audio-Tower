#!/usr/bin/env bash
# Run vocal-tune-engine's DSP tests (WSL g++) on the patched source copy that the DLL is
# built from: prepare-grip.sh's src plus the engine's tests with native/engine-tests.patch.
# The adjacent vocal-tune-engine checkout is never edited.
set -euo pipefail
cd "$(dirname "$0")/.."
root="${VOCAL_TUNE_ROOT:-../vocal-tune-engine}"
src=$(bash scripts/prepare-grip.sh)
stage=$(dirname "$src")
cp -R "$root/tests" "$root/scripts" "$stage/"
(cd "$stage" && git apply --no-index -) < native/engine-tests.patch
bash "$stage/scripts/test-dsp-wsl.sh"
