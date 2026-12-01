# Architecture

```
script.json ──► synth.py ──► voice.wav + scene_starts.json
                              │
                              ▼
                        word_times.py ──► words.json
                              │
                              ▼
                     build_composition.py ──► project/index.html
                              │
                              ▼
                         render.sh ──► video.mp4 (chapters embedded)
```

## Components

- **Kokoro TTS** (`kokoro-onnx`, ONNX runtime — no PyTorch needed).
  Synthesizes each narration segment separately so scene boundaries are
  exact. Segments are padded with 0.4s breaths, concatenated, and
  loudness-normalized (`loudnorm=I=-16:TP=-1.5:LRA=11`). Raw Kokoro output
  is quiet (~-22 dB mean); normalization is not optional.
- **Whisper** (`faster-whisper`, small model, int8). Produces word-level
  timestamps. The builder finds each element's anchor words in the scene's
  time window and schedules the element's entrance at that moment — this is
  what makes spec cards appear as the voice mentions them.
- **HyperFrames** renders HTML/CSS/GSAP to MP4 deterministically (headless
  Chrome + ffmpeg). Composition contract used here:
  - root `#root` with `data-composition-id`, `data-duration`, `data-width`,
    `data-height`;
  - every timed element: `class="clip"` + `data-start` + `data-duration`;
  - one paused GSAP timeline registered on `window.__timelines["main"]`;
  - voiceover as a separate `<audio id="voice" ...>` element;
  - no `Date.now()` / `Math.random()` / network fetches at render time —
    GSAP and fonts are local files.
- **ffmpeg** post-step embeds chapters (ffmetadata) and verifies streams,
  loudness, and silence.

## Builder design

`build_composition.py` is layout-driven. Each scene in `script.json` picks a
layout (`intro`, `product`, `specs`, `bullets`, `text`, `recap`, `outro`)
and a theme (`dark`/`cream`). The builder emits:

- a full-frame scene background div per scene (`data-hold` marks deliberate
  narration-paced stillness for the motion checker),
- product image cards with a slow pan+zoom (continuous motion),
- timed text elements positioned explicitly (wrappers carry `left/top`;
  inner classes carry typography only),
- a progress bar and the voice audio element.

Element IDs are sanitized to start with a letter, and theme colors are set
via `theme-dark`/`theme-cream` classes on the elements themselves (they are
siblings of the scene divs, so inherited scene colors would not apply).

## Timing model

- Scene start = cumulative sum of (segment duration + 0.4s pad).
- Element start = first anchor-word match inside the scene window, else
  scene start + a per-element fallback offset (reported as `FALLBACK` in the
  builder's anchor report — always review these).
- Element duration = until scene end (elements stay visible; entrances are
  GSAP `fromTo` tweens at the element's start time).
