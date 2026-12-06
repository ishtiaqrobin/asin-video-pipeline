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

## Full automation (Drive zip → scheduled video)

The `automation/` folder runs the whole chain hands-off: Drive intake
→ validation → countdown build → private upload → scheduling → audit
row → Drive zip trash. Setup: `docs/SETUP-AUTOMATION.md`; zip
contract: `docs/ZIP-FORMAT.md`; scheduled runs: `docs/CRONS.md`.
Channel-specific values live in `automation/config.json` (copy
`config.example.json`) — never hardcode a channel name, affiliate
tag, sheet ID, or slot list into code or scripts.

### Gate policy

- A zip is gate-verified only when every product's dp-Verify verdict
  is `ok`. Auto-schedule only validated + gate-verified videos.
- A gate-collected zip with any non-ok ASIN stays private in
  `awaiting_asin_check`; list its ASINs for the owner's verify pass.
  The scraper's override keeps a failed ASIN in the zip but its
  status stays non-ok — it never auto-schedules.
- Pre-gate zips (collected before the gate existed) schedule only
  when the owner explicitly exempts the slug (`--force-keyword`).
  The exemption list is empty by default.
- Audit row first, Drive trash second: trash the used zip only after
  the schedule read-back confirms `publishAt` and the audit row is
  written. Used zips are never reprocessed.

### Media discipline (supplied inputs are primary)

- Read each zip's own structure; do not assume it matches a template.
  Supplied images + About/Product information are the primary spec
  source — still sanity-check suspicious numbers and flag conflicts.
- ffprobe every product "video": some are still JPEGs of wrong
  products. Exclude wrong-product/wrong-variant stills and clips;
  the segment goes images-only instead.
- Exclude claim-badge images ("#1 brand", star badges), brand
  cards/logo frames, presenter talking-head windows, packshot end
  cards, and images showing contents the listing does not include.
  Slice clips only from usable ranges; name every exclusion in the
  delivery report.
- Regenerate an image only when it is too small, watermarked,
  covered in heavy banner text, or the wrong colour/variant; model
  the replacement closely on the supplied reference and report which
  images were regenerated. AI visuals are representative, never
  official product photos — say so plainly.
- Show dimension diagrams contain-fit so measurements stay readable.

### Honest framing

- Verify every piece count against the contents list (vessels + lids
  + utensils exactly as listed). When a title count conflicts with
  contents, rank and frame by the contents and flag the conflict —
  never repeat a count the contents do not support.
- Kits that include a leveler (or similar) are framed as kits, not
  standalone tools; never claim a kit's other contents as features
  of the headline tool.
- Duplicate-title listings: state plainly they are the same listing
  family and differentiate only on real spec differences present in
  the supplied info — never invent differences. Flag the ASIN the
  owner must dp-check first.
- Listing conflicts (bullet copy vs title, size labels, oven limits)
  are stated in narration/description where they matter, with the
  safer reading used for claims.

### Script, thumbnail, package

- Narration: "Number N. [short name]. Tired of ...?" + 3–4 benefit
  lines from supplied specs only; feature-based ranking; no prices,
  no ratings, no first-person use claims; materials described as the
  images show.
- Thumbnail: AI-generated representative visual modelled on the #1
  product, English text, 16:9, no solid-colour background (dark
  behind light products, light behind dark), no people/hands;
  view-verify readability at thumbnail size.
- Package: `make-package` builds the description (hook, ranked ✅
  list with tagged dp links, chapters from the render timeline, SEO
  paragraph from real specs, related picks, keywords, hashtags,
  affiliate + AI disclosures) and a pinned-comment draft. Watch for
  broken auto SEO text or junk tags — rewrite from real specs before
  upload.
- Verify the render before upload: ffprobe 1280×720 + chapters,
  loudness ≈ −16.5 dB mean, frames at intro junctions, each product
  start/middle, badge times, outro. Fix and re-render once on
  failure; never upload a failed render.

### Stop conditions

- YouTube `invalid_grant` → stop upload/schedule, report that fresh
  consent (`connect`) is needed; intake/builds may continue.
- Quota exhausted (≥100% of any bucket) → stop scheduling, report;
  warn at 80%.
- Render verification failure after one re-render → skip the video,
  leave it `assets_ready` with a failure note, report.
- End screens, cards and pinned comments are not API-settable —
  remind the owner per scheduled video (draft in `youtube.json`).
