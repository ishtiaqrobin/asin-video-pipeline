# Full-automation setup (Drive zip → scheduled video)

This guide sets up the automation half of the pipeline: a gate-verified
zip lands in Google Drive, and the pipeline validates it, builds a
countdown video, uploads it private, schedules it, writes an audit
row, and trashes the used zip. Rendering itself is covered by the main
README + `docs/COUNTDOWN.md`; this page covers accounts, config, and
the first run.

## 0. Prerequisites

- This repo cloned, `./setup.sh` (or `setup.bat`) run once.
- A Muse (or compatible agent) machine with the **Google Drive** and
  **Google Sheets** connectors connected. The queue talks to Drive and
  Sheets through Muse's `hatch_gws_cli` connector CLI
  (`/opt/hatch/bin/hatch_gws_cli`) — no separate Google credentials are
  needed for Drive/Sheets.
- A YouTube channel and a Google account that owns it.
- Gate-verified zips (see `docs/ZIP-FORMAT.md`). The companion
  ASIN Scraper software produces them; any zip matching the format
  works.

## 1. Copy the config

```bash
cp automation/config.example.json automation/config.json
```

Fill in at least: `channel_name`, `amazon_tag`, `website_line`
(set `""` to omit the line), `audit_sheet_id` (step 4),
`youtube_project` (step 2), timezones and `publish_slots` for your
audience, and `channel_intro_path` (your channel intro MP4) or place
the intro at `<builder_dir>/full/assets/channel-intro-original.mp4`.
`automation/config.json` is gitignored. Every key is documented by the
defaults in `automation/config.py`; omitted keys keep the reference
defaults.

## 2. Google Cloud project + YouTube Data API

1. In [Google Cloud Console](https://console.cloud.google.com/),
   create a project (any name; use it as `youtube_project` in config).
2. **APIs & Services → Library**: enable **YouTube Data API v3**.
3. **APIs & Services → OAuth consent screen**:
   - User type: External. App name: anything (e.g. your channel name).
   - Scopes: add `youtube.upload`, `youtube.readonly`, `youtube`,
     and `drive.file` (the last is used by the scraper's Drive upload;
     the uploader itself requests the three YouTube scopes).
   - **Test users**: add the Google account that owns your channel.
4. **APIs & Services → Credentials → Create credentials → OAuth
   client ID**: application type **Desktop app**. Download the JSON.
5. Save it as `automation/youtube-uploader/credentials/<project>.json`
   where `<project>` matches `youtube_project` in config (default
   `amazon-tube-pro`). The `credentials/` folder is gitignored — never
   commit client secrets or tokens.

### Testing vs Production

- **Testing mode** works for personal use: up to 100 test users, but
  refresh tokens for sensitive scopes can expire after ~7 days. When
  that happens the uploader reports `invalid_grant` and you simply run
  `connect` again.
- **Production publish** removes the expiry pressure but needs a
  public homepage URL and a privacy-policy URL on the consent screen
  (any simple site works — e.g. a page describing the uploader and a
  privacy section stating what Google data it uses). Google
  verification is optional for personal use; unverified production
  apps keep a 100-user cap, which does not affect a single channel.

## 3. Connect the uploader (OAuth code exchange)

```bash
cd automation/youtube-uploader
python3 youtube_uploader.py connect
```

It prints a Google login URL. Open it, approve access with the
channel's Google account, then copy the `code` value from the
redirect address bar (the browser lands on a `127.0.0.1` address that
may fail to load — the code is in the URL). Then:

```bash
python3 youtube_uploader.py connect --code <CODE>
```

The uploader exchanges the code (PKCE), saves
`credentials/<project>.token.json` (mode 600), and prints the
connected channel name. Verify any time with
`python3 youtube_uploader.py catalog` (caches your uploads for the
related-video picker and schedule conflict checks).

## 4. Create the audit Google Sheet

Create a Google Sheet, rename its first tab to `Audit Log` (or set
`audit_tab` in config), and put these 14 headers in row 1 (the queue
also writes the header itself if the sheet is empty):

| # | Column |
|---|--------|
| A | Build Date (BD) |
| B | Keyword |
| C | Drive Zip |
| D | Drive File ID |
| E | Video Title |
| F | YouTube Link |
| G | Video ID |
| H | Scheduled Publish (BD) |
| I | Scheduled Publish (ET) |
| J | Playlist |
| K | ASIN Gate |
| L | Status |
| M | Drive Zip Cleaned |
| N | Notes |

The `(BD)` / `(ET)` labels follow `primary_tz_label` /
`secondary_tz_label` in config. Copy the sheet ID from its URL
(`docs.google.com/spreadsheets/d/<ID>/edit`) into `audit_sheet_id`.
Rows are matched by Drive File ID (falling back to Keyword + Video
ID) and updated in place — one row per video, never duplicated.

## 5. Drive intake folder

Create a folder named `Video Inputs` in Google Drive (or set
`drive_folder_name`). Upload gate-verified zips there (the scraper's
Drive upload does this automatically). The queue resolves the folder
by name on every intake, so if it is ever deleted and recreated, the
new folder is found automatically; `drive_folder_id_fallback` pins a
specific folder ID when name lookup must not guess.

## 6. Quota model (2026 buckets)

- `videos.insert`: 1 unit against a **100 uploads/day** bucket.
- `search.list`: its own **100/day** bucket.
- Everything else shares **10,000 units/day**
  (thumbnails.set 50, playlists.insert 50, playlistItems.insert 50,
  videos.update 50, list calls 1).
- Buckets reset at Pacific midnight. The uploader keeps a ledger in
  `uploader_state.json` and warns at 80% of any bucket. Ten videos a
  day uses 10 uploads + ~1,500 units — comfortably inside quota.

## 7. First-run checklist

1. `cd automation/drive-queue && python3 queue_processor.py intake`
   — lists the Drive folder, downloads new zips, validates relevance
   + media, prepares countdown assets + script draft. Watch the
   verdicts: `validated` (≥4/5 strong) builds; `review`/`rejected`
   need your decision (replacement ASINs or drop the keyword).
2. Build one validated zip end-to-end (agent run: rewrite narration,
   contact-sheet clip check, thumbnail, render, verify) — see
   `docs/CRONS.md` for the exact per-build steps.
3. `python3 queue_processor.py make-package --slug <slug> --chapters <chapters.json> --video <mp4> --thumbnail <jpg>`
4. `cd ../youtube-uploader && python3 youtube_uploader.py upload --package <youtube.json> --video <mp4> --thumbnail <jpg> --playlist "<playlist>"`
   — uploads **private**, sets thumbnail + playlist, waits for
   processing, reads back status.
5. `cd ../drive-queue && python3 queue_processor.py record-upload --slug <slug> --video-id <id>`
   — writes the audit row.
6. `python3 queue_processor.py schedule --dry-run` — inspect the
   planned slots, then run without `--dry-run`. Only validated +
   gate-verified videos schedule (plus any slug you explicitly
   `--force-keyword`). Scheduling confirms `publishAt` by read-back,
   updates the audit row, and only then trashes the Drive zip
   (30-day recoverable).
7. In YouTube Studio, finish what the Data API cannot set: **end
   screen** and the **pinned comment** (a draft ships in
   `youtube.json` as `pinned_comment_draft`).

## 8. Safety rails (do not weaken)

- Auto-schedule only validated + `asin_gate_verified` videos. A
  gate-collected zip with any non-ok ASIN stays private in
  `awaiting_asin_check` with its ASINs listed for your verify pass.
- Never schedule a video whose render verification failed.
- `invalid_grant` → stop upload/schedule, run `connect` again.
- Quota exhausted → stop scheduling, report.
- Trash the Drive zip only after schedule read-back + audit row.
- Used zips are never reprocessed (file-ID + name/size dedupe).

Run the tests any time: `python3 automation/test_config.py`,
`python3 automation/drive-queue/test_automation.py`,
`python3 automation/drive-queue/test_queue.py`,
`python3 automation/youtube-uploader/test_uploader.py`.
