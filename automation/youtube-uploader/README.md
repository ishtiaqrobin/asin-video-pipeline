# ASIN Pipeline YouTube Uploader

Stdlib-only Python uploader for the Drive → video → YouTube pipeline.
Reads a `youtube.json` package (title, description, tags, chapters,
products) and uploads with OAuth 2.0 + PKCE, resumable chunks,
thumbnail set, playlist add, scheduling (`private` + `publishAt`),
processing read-back, and a quota ledger.

## Setup

Full step-by-step (Google Cloud project, API enable, consent screen,
Desktop client, audit sheet, Drive folder): see
`docs/SETUP-AUTOMATION.md` in the repo root. Short version:

1. Put the OAuth Desktop client JSON in `credentials/<project>.json`
   (never commit it — `credentials/` is gitignored). The default
   project name comes from `youtube_project` in `../config.json`;
   override per call with `--project`.
2. Connect once:
   `python3 youtube_uploader.py connect`
   Open the printed URL, approve, copy the `code` value from the
   redirect address bar, then run `connect --code <CODE>`.
3. Upload a package:
   `python3 youtube_uploader.py upload --package youtube.json --video video.mp4 --thumbnail thumb.jpg`
   Add `--schedule 2026-12-12T03:00:00Z` (UTC) to schedule, and
   `--playlist "Kitchen Gadgets"` to file it into a playlist.
4. Schedule an already-uploaded private video:
   `python3 youtube_uploader.py schedule-existing <videoId> --at 2026-12-13T11:42:00Z`
   (sets publishAt via videos.update and reads it back).
5. Helpers: `status <videoId>`, `catalog` (cache channel uploads with
   privacy/publishAt), `related --package youtube.json [--refresh]`.

## Related picker v2

`suggest_related` scores catalog videos by distinctive-token overlap
(generic tokens like best/top/review/2026 excluded) plus subcategory
cluster tiers — same cluster first, then adjacent clusters. Default clusters (retune in `../config.json` under `clusters`,
`adjacent_clusters` and `playlists`):
cookware, bakeware, baking-tools, knives-cutlery, coffee-tea,
tableware-dining, drinkware-bar, storage-organization,
small-appliances, grilling-outdoor, kitchen-gadgets. Self and
same-keyword videos are excluded, one entry per keyword core, max 2
per sub-cluster, known private/unlisted videos excluded. Each result
carries a score and a human-readable reason. `playlist_for(keyword)`
maps a cluster to its channel playlist (Baking Essentials, Cookware &
Bakeware, Coffee & Tea, Tableware & Dining, Kitchen Storage &
Organization, Small Appliances, Kitchen Gadgets & Tools).

## Quota ledger (2026 bucket model)

`videos.insert` bills 1 unit against a 100-uploads/day bucket;
`search.list` has its own 100/day bucket; everything else shares
10,000 units/day (thumbnails.set 50, playlists.insert 50,
playlistItems.insert 50, videos.update 50, list calls 1). Buckets are
Pacific-day keyed in `uploader_state.json`; `quota_status()` warns at
80% of any bucket. Historical days keep their pre-2026 unit counts.

## Notes

- Uploads default to **private**. Scheduling keeps the video private
  until `publishAt`.
- Testing-mode OAuth refresh tokens for sensitive scopes can expire
  after 7 days; `invalid_grant` deletes the token and asks for a
  fresh Connect.
- End screens, cards and pinned comments are not available through
  the Data API — finish those in YouTube Studio.
- Tests: `python3 test_uploader.py` (mock API, no network).
