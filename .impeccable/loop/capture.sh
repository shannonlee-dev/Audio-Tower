#!/bin/sh
# impeccable-loop capture contract: capture.sh <out-dir> [WxH ...] -> PNG paths on stdout.
# Audio Tower's shell (map, mixer) needs Windows, so render with the Windows venv from WSL.
set -e
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
out=$1; shift
mkdir -p "$out"
py=$(wslpath -w "$root/.venv-win/Scripts/python.exe")
script=$(wslpath -w "$here/capture.py")
dest=$(wslpath -w "$(cd "$out" && pwd)")
args="'$script' '$dest'"
for s in "$@"; do args="$args '$s'"; done
powershell.exe -NoProfile -Command "& '$py' $args" | tr -d '\r' | while read -r p; do wslpath -u "$p"; done
