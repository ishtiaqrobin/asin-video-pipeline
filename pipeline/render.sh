#!/usr/bin/env bash
# Render a built project to MP4, embed chapters, and verify the result.
# Usage: render.sh <project-dir> <script.json> <work-dir> <out.mp4>
set -euo pipefail

PROJECT="${1:?project dir}"; SCRIPT="${2:?script.json}"; WORK="${3:?work dir}"; OUT="${4:?out.mp4}"
# Resolve to absolute paths before cd-ing into the project.
PROJECT="$(cd "$PROJECT" && pwd)"; SCRIPT="$(realpath "$SCRIPT")"; WORK="$(cd "$WORK" && pwd)"
case "$OUT" in /*) ;; *) OUT="$PWD/$OUT" ;; esac
export PATH="$HOME/.npm-global/bin:$PATH"
export TMPDIR="${TMPDIR:-$HOME/workspace/tmp}"
mkdir -p "$TMPDIR"
WORKERS="${WORKERS:-1}"

cd "$PROJECT"
echo "==> hyperframes check"
npm run check 2>&1 | grep -E "Lint|Layout|Motion|Contrast|Craft|Audio|error\(s\)" || true

echo "==> rendering (workers=$WORKERS)"
hyperframes render -o raw.mp4 -f 30 -w "$WORKERS" 2>&1 | tail -3

echo "==> embedding chapters"
"$(dirname "$0")/../.venv/bin/python" "$(dirname "$0")/chapters.py" "$SCRIPT" "$WORK" /tmp/asin-pipeline-chapters.txt
ffmpeg -y -v error -i raw.mp4 -i /tmp/asin-pipeline-chapters.txt -map_metadata 1 -codec copy "$OUT"

echo "==> verifying"
ffprobe -v error -show_entries format=duration,size -show_entries stream=codec_name,width,height -of default=noprint_wrappers=1 "$OUT"
ffmpeg -i "$OUT" -af volumedetect -f null - 2>&1 | grep -E "mean_volume|max_volume"
echo "DONE: $OUT"
