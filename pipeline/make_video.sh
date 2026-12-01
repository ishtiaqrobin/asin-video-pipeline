#!/usr/bin/env bash
# End-to-end: script.json -> narrated MP4.
# Usage: make_video.sh <script.json> <work-dir> [out.mp4]
# Product images referenced by the script (assets/<file>) must be placed in
# <work-dir>/assets/ before running (or use make_placeholders.py for a demo).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT="${1:?script.json}"; WORK="${2:?work dir}"; OUT="${3:-$WORK/video.mp4}"
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || { echo "Run ./setup.sh first"; exit 1; }
mkdir -p "$WORK/assets"

echo "==> 1/4 voiceover (Kokoro)"
"$PY" "$ROOT/pipeline/synth.py" --script "$SCRIPT" --out "$WORK"

echo "==> 2/4 word timestamps (Whisper)"
"$PY" "$ROOT/pipeline/word_times.py" --wav "$WORK/voice.wav" --out "$WORK/words.json"

echo "==> 3/4 composition (HyperFrames HTML)"
"$PY" "$ROOT/pipeline/build_composition.py" --script "$SCRIPT" --work "$WORK" --project "$WORK/project"

echo "==> 4/4 render + chapters + verify"
bash "$ROOT/pipeline/render.sh" "$WORK/project" "$SCRIPT" "$WORK" "$OUT"
