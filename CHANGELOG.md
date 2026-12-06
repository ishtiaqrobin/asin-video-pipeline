# Changelog

All notable changes to this project are recorded here. Versions follow
[Semantic Versioning](https://semver.org); releases are tagged in git.

## [0.4.0] — 2026-12-06

- Full-automation pipeline packaged into the repo under `automation/`:
  Drive queue processor (intake, relevance/media validation, dp-gate
  awareness, packaging, scheduling, audit-sheet sync, Drive zip
  trash), description builder, schedule planner, and the YouTube
  uploader (OAuth PKCE connect, resumable upload, thumbnails,
  playlists, catalog + related picker, quota ledger), with all test
  suites.
- New `automation/config.py` + `config.example.json`: every
  channel-specific value (channel name, affiliate tag, website line,
  audit sheet, Drive folder, timezones, publish slots, playlists,
  clusters, category) is config-driven, so another channel can run
  the pipeline by filling in `config.json`. Defaults reproduce the
  reference channel; `audit_sheet_id` has no default and fails with a
  setup message until configured.
- New docs: `docs/SETUP-AUTOMATION.md` (Cloud project, YouTube Data
  API v3, OAuth consent + Desktop client, connect flow, audit sheet
  schema, quota model, first-run checklist), `docs/ZIP-FORMAT.md`
  (products.json schema + gate verdicts + info.txt fallback), and
  `docs/CRONS.md` (three daily queue-run templates).
- SKILL.md gains a "Full automation" section: gate policy, media
  discipline (ffprobe videos, exclusion rules), honest framing of
  kits/duplicates/piece-count conflicts, thumbnail/package rules,
  and stop conditions.
- `.gitignore` now covers `automation/config.json`, credentials,
  queue/uploader state, catalog, and build outputs.

## [0.3.7] — 2026-12-03

- Countdown builder: removed the fade into the channel intro — hard
  cuts on both sides of the intro now (title card -> logo -> first
  product), matching the existing cut after the intro.
- Docs: clip usable ranges should exclude packshots/brand cards so
  the intro background window stays cooking/lifestyle footage.

## [0.3.6] — 2026-12-03

- Countdown builder: intro/outro black gradient overlay darkened to
  ~88% overall (94% centre, 78% edges) at the user's request after
  reviewing demos at 60% and 78%.

## [0.3.5] — 2026-12-03

- Countdown builder: the intro title card now plays over the #1
  product's clip (centred window) or image with slow zoom, under a
  60% black gradient overlay (darker at the centre) with white title
  text, instead of a solid dark background.
- Countdown builder: the outro overlay is the same 60% black
  gradient instead of translucent teal.

## [0.3.4] — 2026-12-02

- Countdown builder: badge, bar and strip text is now ink-centred
  vertically as well as horizontally.
- Countdown builder: the first product now starts with a hard cut
  immediately after the channel intro (previously an xfade tail made
  the intro clip loop its first frames for a fraction of a second).

## [0.3.3] — 2026-12-02

- Countdown builder: fixed channel-intro audio drift — all narration
  parts are now 48kHz mono trimmed/padded to their exact segment
  length, and the build fails loudly if the voice track length differs
  from the video timeline (a stereo intro part previously doubled its
  duration in the concat and shifted all later narration).
- Countdown builder: badge/bar/strip text is ink-centred; the name
  bar is taller (58px) and grows automatically for two-line names
  (98px); check strip font SemiBold -> Medium; channel/subscribe
  badges use 12px side padding (were ~33px).

## [0.3.2] — 2026-12-02

- Countdown builder: the channel-intro clip now keeps its own audio
  track (previously replaced with silence).

## [0.3.1] — 2026-12-02

- Countdown builder: the SUBSCRIBE badge now starts 0.5s after the
  channel-name badge finishes (20–26s, then 26.5–32.5s of each 100s
  cycle) instead of appearing in a separate later window.
- Countdown builder: media slots are exactly 5s and the final slot
  takes the narration remainder (may be shorter than 5s; sub-1s
  remainders merge into the previous slot).

## [0.3.0] — 2026-12-02

- Countdown builder (`pipeline/countdown_builder.py`): Tube Pro-style
  Top-5 countdown videos — title intro card, channel intro, countdown
  #5..#1, outro over the last product's footage. Per product: square
  "#N" badge top-left, product-name bar bottom-left, orange "Check the
  Links in Description for Best Prices" strip under the bar in the
  final seconds; SMART PICKS badge then SUBSCRIBE badge top-right
  (channel name first). Media runs in 5-second slots alternating
  seller video clip / product image; clip windows and images are used
  sequentially without repeats (repeats only when a product lacks
  enough distinct media). Images are shown in full on white with a
  slow, smooth, centred zoom-in (4x canvas + zoompan, no jitter).
  Transitions are random ffmpeg xfade effects. Script format and
  layout: `docs/COUNTDOWN.md`.
- HyperFrames builder: per-image `"fit": "contain"` (show dimension
  diagrams and infographics uncropped).
- setup.sh / setup.bat fetch Noto Sans TTFs into `pipeline/fonts/`
  for the countdown builder's overlays.

## [0.2.0] — 2026-12-01

- Multi-image scenes: a scene's `images` list rotates product photos in
  sync with the narration (same anchor system as spec cards). Effects:
  crossfade, kenburns (slow zoom drift), slide, zoom; optional caption
  label per image. Works for product/specs/bullets/text cards and for
  intro/recap/outro backgrounds. Single `image`/`bg_image` scenes keep
  their previous behaviour.
- Recap rows accept an optional `thumb` image shown beside the row.
- Examples updated: burr roundup (Fellow 3-image sequence, KitchenAid
  detail shot, recap thumbnails) and single-product (dimension diagram +
  control close-up anchored to the narration).
- `make_placeholders.py` now generates placeholders for every image in
  `images` lists and recap thumbs, labelled per image.

## [0.1.1] — 2026-12-01

- User-supplied input workflow: `docs/USER-INPUTS.md` (how to package
  original Amazon photos + "About this item" / Product information as one
  zip per video), fill-in template at `examples/input-template/info.txt`.
  SKILL.md, README and WORKFLOW updated: supplied material is the primary
  spec/visual source, AI regeneration only for unusable photos (modelled
  on the user's reference), seller claims still sanity-checked.

## [0.1.0] — 2026-12-01

Initial public release.

- `setup.sh` / `setup.bat`: one-command install of HyperFrames 0.10.4
  (+ Chrome Headless Shell), Kokoro TTS (kokoro-onnx), Whisper small, GSAP,
  Roboto; smoke test. Windows launchers included (`make_video.bat`,
  `render.bat`); ffmpeg via winget on Windows.
- Pipeline: `synth.py` (Kokoro voiceover, -16 LUFS), `word_times.py`
  (Whisper word timestamps), `build_composition.py` (script.json →
  narration-synced HyperFrames composition), `render.sh` (check, render,
  chapters, verify), `make_video.sh` (end-to-end).
- Layouts: intro, product (rank badge + spec cards), specs grid, bullets,
  text, recap, outro; dark/cream themes; progress bar; embedded chapters.
- Examples: Top-5 burr coffee grinder roundup; single-product honest-review
  template. Placeholder image generator for runnable demos.
- Docs: workflow (ASIN → video, honesty rules), architecture,
  troubleshooting (home permissions, silent-audio id, digit-leading IDs,
  theme colors, anchor fallbacks).
- `SKILL.md`: Muse agent playbook for the full workflow.
