#!/usr/bin/env bash
# ASIN Video Pipeline — one-time setup.
# Installs HyperFrames (HTML -> MP4), Kokoro TTS (local voiceover), Whisper
# (word timestamps + verification), GSAP and Roboto fonts, then runs a smoke test.
# Safe to re-run: every step is skipped when already done.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
HF_VERSION="0.10.4"
KOKORO_RELEASE="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"

log() { printf '\n==> %s\n' "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

log "Checking prerequisites"
command -v node >/dev/null || die "Node.js 22+ is required (https://nodejs.org)"
command -v npm >/dev/null || die "npm is required"
command -v python3 >/dev/null || die "Python 3.10+ is required"
command -v ffmpeg >/dev/null || die "ffmpeg is required (apt install ffmpeg / brew install ffmpeg)"
command -v curl >/dev/null || die "curl is required"
echo "node $(node --version) · npm $(npm --version) · $(python3 --version) · $(ffmpeg -version | head -1 | cut -d' ' -f1-3)"

# HyperFrames refuses to run from a group/other-writable home directory.
# Some VM images reset this on restart, so setup (re)applies it.
if [ -n "$(find "$HOME" -maxdepth 0 -perm /022 2>/dev/null)" ]; then
  log "Tightening home directory permissions (HyperFrames requirement)"
  chmod go-w "$HOME"
fi

log "Installing HyperFrames ${HF_VERSION}"
npm config set prefix "$HOME/.npm-global" >/dev/null
export PATH="$HOME/.npm-global/bin:$PATH"
if ! command -v hyperframes >/dev/null || [ "$(hyperframes --version 2>/dev/null | grep -o '[0-9]*\.[0-9]*\.[0-9]*' | head -1)" != "$HF_VERSION" ]; then
  npm install -g "hyperframes@${HF_VERSION}"
fi
hyperframes telemetry disable >/dev/null 2>&1 || true
hyperframes browser ensure

log "Checking espeak-ng (Kokoro phonemizer)"
if ! command -v espeak-ng >/dev/null; then
  if command -v sudo >/dev/null && command -v apt-get >/dev/null; then
    sudo apt-get update -qq && sudo apt-get install -y espeak-ng
  else
    die "espeak-ng is missing. Install it first, e.g.: sudo apt-get install -y espeak-ng (Debian/Ubuntu) or brew install espeak-ng (macOS), then re-run ./setup.sh"
  fi
fi
espeak-ng --version | head -1

log "Creating Python environment (.venv)"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q kokoro-onnx soundfile faster-whisper numpy pillow
.venv/bin/python -c "import kokoro_onnx, faster_whisper; print('python packages ok')"

log "Downloading Kokoro models (models/)"
mkdir -p models
if [ ! -s models/kokoro-v1.0.onnx ] || [ "$(stat -c%s models/kokoro-v1.0.onnx 2>/dev/null || stat -f%z models/kokoro-v1.0.onnx)" -lt 300000000 ]; then
  curl -L --fail -o models/kokoro-v1.0.onnx "${KOKORO_RELEASE}/kokoro-v1.0.onnx"
fi
if [ ! -s models/voices-v1.0.bin ] || [ "$(stat -c%s models/voices-v1.0.bin 2>/dev/null || stat -f%z models/voices-v1.0.bin)" -lt 20000000 ]; then
  curl -L --fail -o models/voices-v1.0.bin "${KOKORO_RELEASE}/voices-v1.0.bin"
fi
ls -lh models/

log "Fetching GSAP + Roboto fonts into template/assets"
mkdir -p template/assets
if [ ! -s template/assets/gsap.min.js ]; then
  tmp="$(mktemp -d)"
  (cd "$tmp" && npm pack gsap@3 >/dev/null 2>&1 && tar xzf gsap-*.tgz)
  cp "$tmp/package/dist/gsap.min.js" template/assets/gsap.min.js
  rm -rf "$tmp"
fi
[ -s template/assets/roboto-400.woff2 ] || curl -L --fail -o template/assets/roboto-400.woff2 "https://cdn.jsdelivr.net/npm/@fontsource/roboto@5/files/roboto-latin-400-normal.woff2"
[ -s template/assets/roboto-700.woff2 ] || curl -L --fail -o template/assets/roboto-700.woff2 "https://cdn.jsdelivr.net/npm/@fontsource/roboto@5/files/roboto-latin-700-normal.woff2"
ls -lh template/assets/

log "Fetching Noto Sans fonts into pipeline/fonts (countdown builder)"
mkdir -p pipeline/fonts
for w in Bold SemiBold Medium Regular; do
  [ -s "pipeline/fonts/NotoSans-$w.ttf" ] || curl -L --fail -o "pipeline/fonts/NotoSans-$w.ttf" "https://github.com/notofonts/noto-fonts/raw/main/hinted/ttf/NotoSans/NotoSans-$w.ttf"
done
ls -lh pipeline/fonts/

log "Whisper model + Kokoro smoke test"
.venv/bin/python pipeline/setup_models.py
hyperframes doctor 2>&1 | grep -E "Chrome|FFmpeg|Ready" || true

log "SETUP_OK — next: ./pipeline/make_video.sh examples/single-product/script.json work/demo"
