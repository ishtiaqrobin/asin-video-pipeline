# Troubleshooting

## "HyperFrames will not install or run code from /home/…"

HyperFrames refuses a group/other-writable home directory:

```bash
chmod go-w $HOME
```

Some VM images reset home permissions on restart — re-run after a restart.
`setup.sh` applies this automatically when needed.

## Render is slow / runs out of memory

Each render worker launches its own Chrome (~256 MB). Default is
`WORKERS=1`; raise it only with RAM to spare:

```bash
WORKERS=2 ./pipeline/make_video.sh ...
```

Expect ≈2 seconds of render per second of 720p30 video with 1 worker
(a 3:30 video ≈ 7 minutes). If `/tmp` is small, point `TMPDIR` at a roomy
disk (render.sh defaults to `~/workspace/tmp`).

## Rendered video is silent

The `<audio>` element needs an `id` attribute or the renderer will not
discover it. The builder emits `<audio id="voice" ...>`; if you hand-edit
the composition, keep the id. `hyperframes check` flags this as
`media_missing_id`.

## GSAP throws a SyntaxError / animations don't run

Element IDs must not start with a digit (`#02_fellow` is an invalid CSS
selector). The builder sanitizes IDs (`s02_fellow`); keep that in mind when
hand-editing.

## Text is black-on-dark (invisible on dark scenes)

Timed elements are siblings of the scene background divs, so colors set on
scene divs don't inherit into them. Use the `theme-dark` / `theme-cream`
classes on the elements (the builder does this). If you add custom elements,
give them explicit colors.

## Text overlaps / layout errors in `hyperframes check`

Position the **wrapper** element (`left/top/width` inline style), not the
inner content. Inner classes should carry typography only. The checker's
`content_overlap` errors almost always mean a wrapper has no position.

## A card/chip appears at the wrong time (FALLBACK in the anchor report)

Whisper sometimes transcribes differently than the script: `coarse` →
`course`, `KitchenAid` → `kitchen aid`, `41-plus` → `41`. Add the variant
as an extra anchor candidate: `"anchors": [["coarse"], ["course"]]`.
Re-run only the build step:

```bash
.venv/bin/python pipeline/build_composition.py --script <script.json> --work <work> --project <work>/project
```

## TTS mispronounces a model number

Spell it out in the segment text: `K C G 8433`, `E S P`, `forty-one` if
digits read badly. Verify by transcribing the final audio
(`word_times.py` output doubles as the check).

## espeak-ng install fails

Kokoro needs espeak-ng for phonemization. On Debian/Ubuntu:
`sudo apt-get install -y espeak-ng`. On macOS: `brew install espeak-ng`.
Then re-run `./setup.sh`.

## Model download is corrupt / too small

Delete the file in `models/` and re-run `./setup.sh` — it verifies minimum
sizes (Kokoro ONNX ≈325 MB, voices ≈28 MB) and re-downloads when short.

## "Check failed" but 0 errors

`npm run check` reports failure when warnings exist or snapshots are
disabled in the environment. 0 errors is the bar for rendering; review
warnings (dead stretches are normal in narration-paced videos; contrast and
layout warnings deserve a look).

## Windows

- **ffmpeg not found after setup**: `setup.bat` installs it via winget, but
  the current terminal keeps the old PATH. Close and reopen the terminal,
  then re-run `setup.bat` (it skips finished steps).
- **Kokoro phonemization / espeak error**: kokoro-onnx normally bundles its
  espeak-ng via espeakng-loader. If the smoke test still complains, install
  espeak-ng from the MSI at
  https://github.com/espeak-ng/espeak-ng/releases and re-run `setup.bat`.
- **`hyperframes` not recognized**: npm's global folder (`%APPDATA%\npm`)
  must be on PATH — the Node.js installer adds it. Reopen the terminal after
  installing Node.
- **Long paths / spaces**: clone into a short path without spaces
  (e.g. `C:\asin-video-pipeline`) to keep npm and Chrome happy.
