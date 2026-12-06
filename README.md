# ASIN Video Pipeline

Turn a product (or a Top-5 list) into a complete, narrated YouTube video —
locally, with no paid APIs. Give it a script; it synthesizes the voiceover,
animates spec cards and chips **in sync with the narration**, renders the
video, embeds chapters, and verifies the result.

Built on three open-source pieces:

| Piece | Role | License |
|---|---|---|
| [HyperFrames](https://github.com/heygen-com/hyperframes) (HeyGen) | HTML → MP4 rendering engine | Apache-2.0 |
| [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) via [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) | Local text-to-speech voiceover | Apache-2.0 / MIT |
| [ffmpeg](https://ffmpeg.org) | Audio normalization, chapters, verification | LGPL/GPL |

Plus Whisper (faster-whisper) for word-level timestamps, GSAP for animation,
and Roboto for type. See [THIRD_PARTY.md](THIRD_PARTY.md).

## What you get

- **Roundup videos** (Top 5 / Top 10): intro, one animated scene per product
  with rank badge, spec cards and a product image card, a recap scene, outro.
- **Single-product reviews**: intro, key-specs grid, feature bullets, a
  reality-check scene, pros & cons, verdict, outro.
- **Countdown videos** (Tube Pro-style): title card, channel intro, #5..#1
  countdown over seller clips + product images in 5-second alternating
  slots, rank/name/check-description badges, outro. See
  `docs/COUNTDOWN.md`.
- Spec cards and chips appear **when the narration mentions them** (Whisper
  word timestamps drive the animation timing).
- 1280×720 H.264 + AAC, loudness-normalized voice (-16 LUFS), embedded
  chapters, alternating dark/cream scenes, progress bar.
- Fully local: no API keys, no per-render fees. A ~3:30 video takes roughly
  4 minutes of voice synthesis + 7 minutes of rendering on a modest CPU.

## Quick start

Requirements: Node.js 22+, Python 3.10+, ffmpeg, curl. On Debian/Ubuntu the
setup also installs `espeak-ng` (Kokoro's phonemizer) via apt.

**Linux / macOS:**

```bash
git clone https://github.com/ishtiaqrobin/asin-video-pipeline.git
cd asin-video-pipeline
./setup.sh
```

**Windows** (Command Prompt or PowerShell):

```bat
git clone https://github.com/ishtiaqrobin/asin-video-pipeline.git
cd asin-video-pipeline
setup.bat
```

`setup.bat` installs ffmpeg via winget if needed, then everything else the
same way. Reopen the terminal if it asks you to.

(If you get "permission denied", run `bash setup.sh` instead — some zip tools drop the executable bit.)

Setup installs everything (HyperFrames CLI + Chrome Headless Shell, a Python
venv with kokoro-onnx + faster-whisper, the Kokoro and Whisper models, GSAP,
Roboto) and runs a smoke test. It is idempotent — re-run it any time.

Then make a video:

```bash
# 1. placeholder images so the example runs end-to-end
.venv/bin/python pipeline/make_placeholders.py --script examples/single-product/script.json --work work/demo

# 2. voice -> timestamps -> composition -> render -> chapters
./pipeline/make_video.sh examples/single-product/script.json work/demo
# -> work/demo/video.mp4
```

Replace the placeholder images in `work/demo/assets/` with real product
visuals (AI-generated representative images work well) and re-run step 2.

## Making your own video

Everything is driven by one JSON file. Copy an example and edit it:

- `segments`: the narration, one entry per scene (`id` + `text`).
- `scenes`: one per segment, with a `layout` (`intro`, `product`, `specs`,
  `bullets`, `text`, `recap`, `outro`), a `theme` (`dark`/`cream`), and the
  on-screen elements. Elements take `anchors`: word sequences to listen for
  in the narration — the element appears when the voice says them.
- `chapter`: the YouTube chapter title for the scene.

See [docs/WORKFLOW.md](docs/WORKFLOW.md) for the full ASIN → video workflow
(research, honest script rules, verification) and
[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for known pitfalls.

Two worked examples are included:

- [`examples/burr-coffee-grinders/`](examples/burr-coffee-grinders/) — a
  Top-5 roundup (the script behind a real published-style video).
- [`examples/single-product/`](examples/single-product/) — a single-product
  honest-review template (replace the example specs with verified ones).

## Full pipeline (Drive zip → scheduled video)

Beyond single renders, the repo ships the complete automation chain
used to run a channel hands-off:

```
gate-verified zip in Google Drive
  -> intake + relevance/media validation (dp-gate aware)
  -> countdown build (narration, thumbnail, render, verify)
  -> private upload (thumbnail, playlist, processing read-back)
  -> scheduling (timezone slots + jitter + conflict avoidance)
  -> audit Google Sheet row
  -> used Drive zip trashed (30-day recoverable)
```

- Code: [`automation/`](automation/) — `drive-queue/` (intake,
  validation, packaging, scheduling, audit, cleanup),
  `youtube-uploader/` (OAuth PKCE connect, resumable upload,
  playlists, catalog, related picker, quota ledger), and
  `config.py` + `config.example.json` (every channel-specific value:
  channel name, affiliate tag, audit sheet, timezones, slots,
  playlists).
- Setup: [`docs/SETUP-AUTOMATION.md`](docs/SETUP-AUTOMATION.md) —
  Google Cloud project, YouTube Data API v3, OAuth consent + Desktop
  client, `connect` flow, audit sheet schema, Drive folder, quota
  model, first-run checklist.
- Zip contract: [`docs/ZIP-FORMAT.md`](docs/ZIP-FORMAT.md) —
  `products.json` schema, gate verdicts, `info.txt` fallback.
- Scheduled runs: [`docs/CRONS.md`](docs/CRONS.md) — three daily
  queue-run templates (07:00 / 13:00 / 19:00) with safety rails.
- Tests: `python3 automation/test_config.py`,
  `python3 automation/drive-queue/test_automation.py`,
  `python3 automation/drive-queue/test_queue.py`,
  `python3 automation/youtube-uploader/test_uploader.py`.

Quickstart: copy `automation/config.example.json` to
`automation/config.json`, fill in your channel values, follow
`docs/SETUP-AUTOMATION.md`, drop a gate-verified zip in the Drive
intake folder, and run
`python3 automation/drive-queue/queue_processor.py intake`.

## Using it with Muse (AI agent)

Copy [`SKILL.md`](SKILL.md) into your Muse custom skills
(`~/workspace/custom-skills/asin_video_pipeline/SKILL.md`), or just point
your agent at this repo. The skill teaches the agent the whole workflow:
research the product, write an honest script, run the pipeline, verify the
output, and deliver the MP4.

## Honesty rules baked into the workflow

- Never invent specs, ratings, or prices. Verify from the manual/manufacturer
  and reputable reviews; label anything unverified.
- No fake hands-on claims ("I tested…") for products never touched.
- AI-generated product visuals are representative images, not official
  product photos — say so when it matters.
- Before publishing, a human clicks every affiliate link live (price/stock
  change; automated checks get blocked by retailers).

## Repository layout

```
setup.sh                  one-time installer (+ smoke test)
automation/
  config.py               channel config loader (+ config.example.json)
  drive-queue/            Drive intake, validation, packaging, scheduling, audit
  youtube-uploader/       OAuth upload, playlists, catalog, related picker
pipeline/
  synth.py                Kokoro voiceover + loudness normalization
  word_times.py           Whisper word timestamps
  build_composition.py    script.json -> HyperFrames index.html
  render.sh               check -> render -> chapters -> verify
  make_video.sh           end-to-end driver
  make_placeholders.py    demo product images
  countdown_builder.py    Tube Pro-style countdown videos (ffmpeg xfade)
template/                 HyperFrames project scaffold (assets filled by setup)
examples/                 burr-coffee-grinders (roundup), single-product
docs/                     WORKFLOW.md, ARCHITECTURE.md, TROUBLESHOOTING.md, COUNTDOWN.md,
                          SETUP-AUTOMATION.md, ZIP-FORMAT.md, CRONS.md
SKILL.md                  Muse agent playbook
```

## Versioning

This project evolves. Releases are tagged (`v0.1.0`, …) and every change is
recorded in [CHANGELOG.md](CHANGELOG.md). Watch the repo to follow updates;
pin a tag if you need a stable pipeline.

## License

Pipeline code: MIT (see [LICENSE](LICENSE)). Third-party components keep
their own licenses — see [THIRD_PARTY.md](THIRD_PARTY.md). Videos you make
with this pipeline are yours.
