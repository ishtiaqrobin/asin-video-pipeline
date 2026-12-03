# Countdown builder — Tube Pro-style Top-5 videos

`pipeline/countdown_builder.py` builds countdown review videos in the
style of Amazon seller-video roundups:

```
title intro card -> channel intro -> #5 -> #4 -> #3 -> #2 -> #1 -> outro
```

Each product segment runs its narration over 5-second media slots that
alternate seller video clip / product image (images only when a product
has no clip), joined by random ffmpeg `xfade` transitions. The outro
plays over the last product's footage under a translucent teal overlay.

## Run it

```bash
.venv/bin/python pipeline/countdown_builder.py \
    --script examples/countdown/script.json \
    --work work/countdown-demo \
    --out work/countdown-demo/video.mp4 [--seed 7]
```

Narration is synthesized with Kokoro (models from setup) and reused on
re-runs when the segment WAVs already exist in the work dir. Chapters
are embedded in the output MP4.

## script.json format

```json
{
  "intro_title_lines": ["AIR FRYER PAPER LINERS", "5 BEST PICKS FOR 2026"],
  "intro_subtitle": "Discover the best products for your lifestyle.",
  "channel_intro": "assets/channel-intro.mp4",
  "voice": "af_heart",
  "segments": [
    {"id": "01_intro", "type": "intro", "chapter": "Intro",
     "text": "Air Fryer paper liners, five best picks for 2026. ..."},
    {"id": "02_p5", "type": "product", "rank": 5,
     "chapter": "#5 Reynolds Kitchens Liners",
     "name": "Reynolds Kitchens Air Fryer Liners, Unbleached Parchment Sheets, 50 Ct",
     "text": "Number five. Reynolds Kitchens Air Fryer Liners, ...",
     "clips": [{"src": "assets/reynolds-clip.mp4", "start": 2.5, "end": 13.5}],
     "images": ["assets/reynolds-main.jpg", "assets/reynolds-dims.jpg"]},
    {"id": "07_outro", "type": "outro", "chapter": "Final Thoughts",
     "text": "Thanks for watching ... Check the links in description ..."}
  ]
}
```

- `clips[].start` / `clips[].end` delimit the **usable range** of a
  seller clip (trim out logo cards and any frames whose claims conflict
  with the listing). The builder slices consecutive 5s windows from the
  range: `start`, `start+5`, `start+10`, ...
- Slots alternate clip, image, clip, image... Clip windows and images
  are consumed **in order without repeats**; a window or image repeats
  only when the product does not have enough distinct media for the
  narration length. Slots fill the narration length at 5s each; the
  final slot takes the remainder and may be shorter than 5s (a
  remainder under 1s merges into the previous slot, since the 0.7s
  crossfade would swallow it).
- A legacy explicit `"media": [{"type": "clip"|"image", "src": ...,
  "start": 0}]` list is still accepted and cycled in order.
- Images are shown **in full** (contain) on a white background —
  portrait/square photos get white pillarbox sides — with a slow,
  smooth, centred zoom-in (6% over the slot; 4x canvas + zoompan so
  there is no jitter or drift). Landscape clips play fullscreen.
- Clip `start`/`end` ranges are the *usable* part of each seller
  clip: choose them to exclude packshots, brand cards and
  listing-conflicting overlays, keeping cooking/lifestyle footage.
  The intro background takes a centred window of the #1 product's
  first clip range, so a clean range keeps the winner unspoiled.
- `channel_intro` is optional; when present it plays between the
  title card and product #5, keeping its own audio track when it has
  one. Hard cuts on both sides of the intro: the title card cuts
  straight to the logo, and the first product starts right after the
  intro ends — no transition effect at either junction.

## Screen layout (1280x720)

![Countdown layout](countdown-layout.svg)

| Element | Position | Size | Animation |
|---|---|---|---|
| `#N` badge | x=48, y=48 | 104x52 | slides in from left at segment start, out at end |
| Channel badge (SMART PICKS) | right margin 48, y=48 | text width + 24 (12px/side), h=40 | slides in from right; shown **first**, 20–26s of each 100s cycle |
| SUBSCRIBE badge | right margin 48, y=48 | text width + 24 (12px/side), h=42 | slides in from right; shown **second**, starting 0.5s after the channel badge ends (26.5–32.5s of each 100s cycle) |
| Product-name bar | x=48, bottom edge H−70 (grows upward) | text width + 44, h=58 (1 line) / 98 (2 lines) | slides in from left with the badge; long names wrap to 2 lines and the bar height grows automatically |
| Check strip | x=48, y=654 (4px under the bar) | text width + 28, h=28 | slides **up** from the bottom in the segment's final 6s, back down at the end |
| Outro overlay | full frame | 1280x720 | teal translucent + thanks text over last footage |

All badges have square corners and ink-centred text (both
axes, measured on the rendered glyphs). The name bar
uses Noto Sans SemiBold 30px (wraps to two lines when needed); the
check strip uses Noto Sans Medium 17px; badges use Noto Sans Bold. Fonts are fetched into `pipeline/fonts/` by setup; DejaVu Sans
is the fallback.

## Narration formula

The reference style reads: "Number N. [product title]. Tired of
scrubbing ...?" followed by the listing's benefits and a closing line.
Ranking is editorial/feature-based (best product = #1, counted down
from #5). Prices and ratings are never mentioned. Seller clips can
contain claims that conflict with the listing (wrong pack counts,
inflated temperature ratings) — trim those ranges out via
`clips[].start`/`end` and flag them.
