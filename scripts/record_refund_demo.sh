#!/usr/bin/env bash
# Regenerate docs/assets/refund-ci-fail.gif.
#
# The GIF is a real VHS terminal session of the fictional refund export:
# import, then `inspect --gate`, which exits 1 because the effect_count rule
# one-refund-per-order saw two committed refunds. The tape is
# scripts/refund-ci-fail.tape.
#
# Needs python3, ffmpeg, and VHS (https://github.com/charmbracelet/vhs) on PATH.
# Override the VHS binary with VHS=/path/to/vhs.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
VHS_BIN=${VHS:-vhs}
WORK=/tmp/runledger-refund-demo
VENV=/tmp/runledger-refund-demo-venv
GIF="$ROOT/docs/assets/refund-ci-fail.gif"

if ! command -v "$VHS_BIN" >/dev/null 2>&1; then
  echo "vhs not found. Install it from https://github.com/charmbracelet/vhs and retry." >&2
  exit 1
fi
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "ffmpeg not found. VHS needs it to encode the GIF." >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 not found." >&2
  exit 1
fi

rm -rf "$WORK"
mkdir -p "$WORK"
cp "$ROOT/examples/incidents/production-example.json" "$WORK/production-example.json"

if [[ ! -x "$VENV/bin/python" ]]; then
  python3 -m venv "$VENV"
fi
"$VENV/bin/python" -m pip install -q -U pip
"$VENV/bin/python" -m pip install -q "$ROOT"

cd "$WORK"
export PATH="$VENV/bin:$PATH"
hash -r
"$VHS_BIN" "$ROOT/scripts/refund-ci-fail.tape"

if [[ ! -f "$WORK/refund-ci-fail.gif" ]]; then
  echo "VHS did not write $WORK/refund-ci-fail.gif" >&2
  exit 1
fi
mv -f "$WORK/refund-ci-fail.gif" "$GIF"
bytes=$(wc -c < "$GIF" | tr -d ' ')
echo "Wrote $GIF ($bytes bytes)"
if (( bytes >= 3000000 )); then
  echo "GIF is ${bytes} bytes, over the 3 MB limit." >&2
  exit 1
fi
