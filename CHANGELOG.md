# Changelog

All notable changes to this project are recorded here. Versions follow
[Semantic Versioning](https://semver.org); releases are tagged in git.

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
