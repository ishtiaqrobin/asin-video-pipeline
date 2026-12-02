---
name: asin_video_pipeline
description: Make a complete narrated product video (YouTube 1280x720) from an ASIN or product list using a local HyperFrames + Kokoro TTS + ffmpeg pipeline. Use when the user gives an ASIN/product and wants a review or Top-5 video with voiceover, animated spec cards, chapters, and a publish-ready description.
---

# ASIN Video Pipeline

Local pipeline (repo: `asin-video-pipeline`) that turns a script into a
narrated product video: Kokoro voiceover → Whisper word timestamps →
HyperFrames composition with narration-synced spec cards/chips → render →
embedded chapters → verification. No paid APIs.

## Setup (once per machine)

```bash
cd <repo> && ./setup.sh
```

Installs HyperFrames 0.10.4 + Chrome Headless Shell, Python venv
(kokoro-onnx, faster-whisper), Kokoro + Whisper models, GSAP, Roboto.
Idempotent. If setup reports a home-permissions error, run
`chmod go-w $HOME` (VM restarts can reset this) and re-run.

## Workflow

1. **Research the product.** Identify the exact model/ASIN. Gather specs from
   the manufacturer manual and reputable reviews. Retailer product pages are
   often blocked for agents — treat specs as search/manual-verified and tell
   the user a live link click (price/stock) is still needed before publishing.
2. **Write `script.json`** (copy an example from `examples/`):
   - Roundup: `intro` + one `product` scene per item + `recap` + `outro`.
   - Single product: `intro`, `specs`, `bullets` (features), `text`
     (reality check), `bullets` (pros & cons), `text` (verdict), `outro`.
   - Honesty rules: no invented specs/ratings/prices; no fake hands-on
     claims; disclose unverified points; note basket-volume vs usable
     capacity traps when relevant.
   - Anchors: give each card/chip `anchors` — word sequences from the
     narration (e.g. `[["41"], ["forty"]]`). Include homophone fallbacks
     Whisper may produce (`coarse`→`course`, brand splits like
     `kitchenaid`→`kitchen aid`).
   - Spell model numbers for TTS (`K C G 8433`, `E S P`) and write numbers
     so they read naturally (`41-plus`, `40-millimeter`).
3. **Product images.** In `<work>/assets/`. Prefer AI-generated
   representative visuals modelled on the exact model (never present
   them as official photos); use the user's supplied photos when given
   (step 0). Sequence 2–3 images per product scene with the `images`
   list: hero first, then close-ups / dimension diagram / lifestyle
   shots anchored to the narration lines that mention them, with a
   short `label` caption where helpful. Check the anchor report for
   image FALLBACKs. Use `pipeline/make_placeholders.py` only for demos.
4. **Build:** `./pipeline/make_video.sh <script.json> <work-dir>`
   (voice ≈1× realtime; render ≈2s per video-second at 720p30, 1 worker).
5. **Verify before delivering:** `hyperframes check` = 0 errors; view
   snapshots/frames (dark-scene text readable? cards inside their boxes?);
   ffprobe streams/duration/chapters; volumedetect ≈ -16 dB mean; no
   >2s silences; transcribe the final audio and diff against the script.
6. **Deliver:** MP4 + description text (title, product links with the user's
   affiliate tag, chapter list from scene starts, disclosure). State the
   pre-publish live-link-check limit plainly.

## Countdown videos (Tube Pro-style)

For seller-clip countdown roundups, use `pipeline/countdown_builder.py`
instead of the HyperFrames flow (full guide: `docs/COUNTDOWN.md`):

- Script: `intro` + one `product` segment per item in countdown order
  (#5 first, #1 last) + `outro`; optional `channel_intro` clip.
- Narration formula: "Number N. [product title]. Tired of scrubbing...?"
  + listing benefits + closing line. Ranking is feature-based; never
  mention prices or ratings.
- Per product give `clips` (usable `start`/`end` ranges — trim logo
  cards and any frames whose claims conflict with the listing, and
  flag those conflicts) and `images` (best hero first, then dimension
  diagram / lifestyle / infographic). The builder runs 5s slots
  alternating clip/image, consuming clip windows and images in order
  without repeats unless media runs short. Images show in full on
  white with a slow centred zoom.
- Build: `.venv/bin/python pipeline/countdown_builder.py --script
  <script.json> --work <work-dir> --out <video.mp4>`. Verify frames
  (badge/bar/check positions, zoom smoothness), chapters, loudness,
  and transcribe a segment against the script before delivering.

## Limits

- Render with `WORKERS=1` on low-RAM machines (each worker ≈256 MB Chrome).
- Set `TMPDIR` to a roomy disk if `/tmp` is small.
- Specs are only as good as the research; the pipeline cannot verify live
  price/stock.
- See `docs/TROUBLESHOOTING.md` for the full pitfall list (digit-leading
  IDs, missing audio id = silent render, theme colors, anchor fallbacks).
