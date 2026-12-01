# Workflow: ASIN → publish-ready video

## 1. Research

- Identify the exact product: brand, model, variant, ASIN.
- Collect specs from the **manufacturer manual** first, then reputable
  reviews/roundups. Cross-check at least two sources for headline numbers
  (capacity, dimensions, power, warranty).
- Watch for marketing traps: basket volume vs usable capacity, "up to"
  claims, discontinued models, same-name variants.
- Retailer pages (Amazon dp) frequently block automated access. Treat
  everything as *search/manual-verified* and keep a pre-publish step where a
  human clicks each link live to confirm price and stock.

## 2. Script

Structure that works (see the examples):

- **Roundup:** hook intro → one scene per product (what it is, key specs,
  who it fits) → "which one" recap with a practical tip → outro.
- **Single product:** hook intro → key specs → features → reality check →
  pros & cons → verdict (who should / shouldn't buy) → outro.

Rules:

- No invented specs, star ratings, or prices. If a number isn't verified,
  don't state it.
- No first-person usage claims ("I tested", "my favourite") for products
  never handled.
- Spell model codes for the TTS (`K C G 8433`, `E S P`); write numbers in a
  speakable form (`41-plus`, `40-millimeter`, `12-ounce`).
- ~140–160 words per minute of finished video. A 3:30 video ≈ 540 words.

## 3. Images

- One image per product, portrait-ish (the card is 400×480, `object-fit:
  cover`).
- AI-generated representative visuals modelled on the exact model/colour are
  the default in this pipeline's reference workflow; they are **not**
  official product photos and must not be presented as such.
- Light product → the card still works on both themes; check contrast in
  snapshots.

## 4. Build

```bash
./pipeline/make_video.sh path/to/script.json work/my-video
```

Stages: Kokoro synth (per segment, 0.4s breaths, loudnorm -16 LUFS) →
Whisper word timestamps → composition build (anchors resolve to narration
times; check the printed anchor report for FALLBACKs) → HyperFrames check →
render → chapters → ffprobe/volumedetect verification.

## 5. Verify (do not skip)

- `hyperframes check`: 0 errors. Warnings about "dead stretches" are
  expected in narration-paced videos; layout/contrast errors are not.
- View snapshots at several timestamps: text readable on dark scenes, card
  labels inside their cards, chips present, image not cropped badly.
- Final MP4: 1280×720, AAC audio, mean volume ≈ -16 dB, no >2s silences,
  chapters present.
- Transcribe the final audio and compare with the script (catches TTS
  mispronunciations of model numbers).

## 6. Publish kit

Deliver together: the MP4, a description file (title, product links with
affiliate tag, chapter list, Associates disclosure, hashtags), and the
thumbnail. Remind the publisher to live-check every product link first.
