# Countdown example

Drop your own assets into `assets/` with the file names used in
`script.json` (seller clips + product images per product, plus an
optional `channel-intro.mp4`), then run:

```bash
.venv/bin/python pipeline/countdown_builder.py \
    --script examples/countdown/script.json \
    --work work/countdown-demo \
    --out work/countdown-demo/video.mp4
```

See `docs/COUNTDOWN.md` for the script format, layout and rules.
