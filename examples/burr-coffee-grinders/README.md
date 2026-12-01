# Example: Top 5 Burr Coffee Grinders (roundup)

The script behind a real 3:28 roundup video produced with this pipeline
(Kokoro voice, narration-synced spec cards, embedded chapters).

Run it:

```bash
.venv/bin/python pipeline/make_placeholders.py --script examples/burr-coffee-grinders/script.json --work work/burr
./pipeline/make_video.sh examples/burr-coffee-grinders/script.json work/burr
```

The original video used AI-generated representative images modelled on each
grinder (Fellow Opus, KitchenAid KCG8433, OXO Brew full-size and compact,
Baratza Encore ESP). Placeholders let you verify the pipeline first; drop
your own images into `work/burr/assets/` (`hero.jpg`, `fellow.jpg`,
`kitchenaid.jpg`, `oxo-full.jpg`, `oxo-compact.jpg`, `baratza.jpg`) and
re-run `make_video.sh` for the real thing.

Note the anchor fallbacks in `script.json` (`coarse`/`course`,
`kitchenaid`/`kitchen aid`) — Whisper variants worth copying into your own
scripts.
