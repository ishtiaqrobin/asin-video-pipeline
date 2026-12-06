# Scheduled queue runs (cron templates)

The automation is driven by three daily agent runs. Create them as
scheduled tasks in your agent (Muse crons or equivalent) with the
bodies below, in your channel timezone. Replace `<repo>` with your
clone path and `<venv-python>` with the repo venv python
(`<repo>/.venv/bin/python` after setup).

| Run | Time (primary tz) | Report rule |
|-----|-------------------|-------------|
| Morning | 07:00 | report only when something changed |
| Midday | 13:00 | report only when something changed |
| Evening | 19:00 | always report, append `daily-summary` output |

An optional fourth job can generate daily keywords (a keyword list
for the scraper to collect); its content rules are channel-specific
and intentionally not templated here.

## Shared run body

> Run the Drive video queue — full automation. The channel owner
> collects/verifies ASINs and uploads gate-verified zips to Drive;
> the agent builds, uploads and schedules.
>
> 1. **Intake:** `cd <repo>/automation/drive-queue && python3 queue_processor.py intake`.
>    Lists the Drive intake folder, downloads new zips, validates
>    relevance + media, prepares countdown assets + script draft for
>    validated zips. State: `queue_state.json` beside the processor —
>    never reprocess a zip already past intake; used zips are never
>    reused.
> 2. **Report new verdicts:** any NEW `rejected` or `review` zip with
>    per-product reasons. Do not build rejected/review zips; they
>    need the owner's decision (replacement ASINs or drop keyword).
> 3. **Build up to FOUR `assets_ready` zips.** Priority: seasonal
>    keywords first (only when the channel runs seasonal content),
>    then oldest `seen_at`. Skip any zip whose products are mostly
>    non-niche crafts/toys and report it as held instead of building
>    a misleading video. Per build:
>    - Rewrite the `script.json` draft narration properly: reference
>      formula "Number N. [short name]. Tired of ...?" + 3–4 benefit
>      lines from supplied specs only; no prices/ratings, no
>      first-person use claims, materials described as images show;
>      feature-based ranking; short clean product name bars.
>    - Media discipline: ffprobe every product "video" (some are
>      still images of wrong products — exclude them, go
>      images-only); contact-sheet clip windows and exclude
>      packshots, brand cards, QR codes, comparison charts,
>      claim-badge images and variant-conflict moments. Frame kits,
>      duplicate listings and piece-count conflicts honestly (see
>      SKILL.md "Full automation").
>    - Thumbnail 1280×720 via the image tool, modelled on the #1
>      product's supplied hero image (AI representative visual,
>      never presented as an official photo), English text, no
>      solid-colour background (dark behind light products, light
>      behind dark), no people/hands. View-verify readability.
>    - Render: `<venv-python> <repo>/pipeline/countdown_builder.py --script <project>/script.json --work <project>/work --out <out>/top-5-<slug>-2026.mp4`.
>      If Chrome/home-permission errors appear, run
>      `chmod go-w $HOME` and retry once.
>    - Verify: ffprobe 1280×720 + chapters, loudness mean about
>      −16.5 dB, frames at intro junction, each product start, badge
>      times, outro. If verification fails, fix and re-render once;
>      if it still fails, skip the video, leave state `assets_ready`
>      with a failure note, and report.
>    - Package: `python3 queue_processor.py make-package --slug <slug> --chapters <chapters.json> --video <mp4> --thumbnail <jpg>`.
>      Watch the generated SEO paragraph/tags: rewrite any broken
>      auto text from real specs before upload.
>    - Upload PRIVATE with playlist:
>      `cd <repo>/automation/youtube-uploader && python3 youtube_uploader.py upload --package <youtube.json> --video <mp4> --thumbnail <jpg> --playlist "<cluster playlist>"`.
>      Read back status. Then
>      `python3 queue_processor.py record-upload --slug <slug> --video-id <id>`
>      (updates state + audit sheet row).
> 4. **Schedule:** if `catalog.json` is older than 3 days, refresh it
>    first (`python3 youtube_uploader.py catalog`). Then
>    `cd <repo>/automation/drive-queue && python3 queue_processor.py schedule`.
>    Only validated + `asin_gate_verified` videos schedule.
>    **Pre-gate exemption list: empty by default** — add
>    `--force-keyword <slug>` only for slugs the channel owner has
>    explicitly exempted (e.g. zips collected before the dp gate
>    existed); never force anything else. Scheduling places
>    private + `publishAt` into the configured slots with jitter and
>    conflict avoidance, adds the cluster playlist, confirms by
>    read-back, writes the audit row, and only then trashes the used
>    Drive zip (30-day recoverable). A gate-collected zip with any
>    non-ok ASIN stays private in `awaiting_asin_check` — list its
>    ASINs in the report for the owner's verify pass.
> 5. **Report:** new zips + verdicts, built/uploaded videos with
>    private links, scheduled videos with publish times in both
>    configured timezones, quota status if ≥80%, failures with
>    reasons, and exactly what needs the owner's action (ASIN
>    verifies, replacement decisions, Studio end screens + pinned
>    comments). Evening run: append `daily-summary` output. If
>    nothing changed, daytime runs stay silent.
> 6. **Stop conditions:** YouTube token `invalid_grant` → report
>    that fresh consent is needed and stop upload/schedule steps
>    (intake/builds may continue). Quota exhausted → stop
>    scheduling, report. Never publish a video whose render
>    verification failed.

## Notes

- Build-ahead buffer: builds render ahead of their publish slots, so
  a slow render day never empties the schedule. Scheduling starts on
  `schedule_start_date` (config); earlier dates open only via
  `--open-date` at the owner's explicit request.
- One run builds at most four videos; with three runs a day the
  pipeline sustains the 10/day publish cap with headroom.
- Keep the owner's language for reports in the job body (the
  reference channel reports in Bengali with English product terms).
