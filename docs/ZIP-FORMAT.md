# Video-input zip format

The queue consumes one zip per keyword/video. The ASIN Scraper
software writes this format; any producer matching this spec works.

## Layout

```
<slug>.zip
└── <slug>/
    ├── info.txt                 human-readable product data (template below)
    ├── products.json            machine-readable twin (preferred by the queue)
    ├── youtube-draft.json       metadata skeleton (optional, advisory)
    ├── notes.txt                per-ASIN failures/notes (optional)
    └── <ASIN>/                  one folder per product
        ├── <ASIN>_img_0.jpg     product images, largest size first
        ├── <ASIN>_img_1.jpg     (3–8 images: hero, angles, lifestyle,
        │                         dimension diagram, infographic)
        └── <ASIN>_video.mp4     seller product video (optional)
```

The queue extracts the zip and locates the folder containing
`info.txt` (the scraper nests `<slug>/<slug>/`; a flat layout with
`info.txt` at the zip root also works). Media files are discovered by
extension inside each `<ASIN>/` folder: every `.jpg` is an image,
the `.mp4` is the product video. Validation wants ≥3 images per
product; a missing video simply makes that segment images-only.

## products.json (preferred)

Written by the scraper's `build_products_json`. The queue reads
`keyword` and `products[].{asin,title,about,specs,verify}`; the rest
is carried for producers and resume tooling.

```json
{
  "keyword": "Electric Cheese Grater",
  "channel": "Smart Picks",
  "amazon_tag": "smartpicks36-20",
  "complete": true,
  "outcome": "complete",
  "expected_asins": ["B0...", "B0..."],
  "included_asins": ["B0...", "B0..."],
  "skipped": [],
  "products": [
    {
      "asin": "B0DMLDZG17",
      "title": "Electric Cheese Grater Salad Shooter, 5-In-1 ...",
      "about": ["About-this-item bullet", "..."],
      "specs": {"Capacity": "22 Fluid Ounces", "Material": "Ceramic"},
      "info_sections": [
        {"title": "Product information",
         "rows": [["Capacity", "22 Fluid Ounces"]]}
      ],
      "images": ["B0DMLDZG17_img_0.jpg"],
      "video": true,
      "verify": {"status": "ok", "price": ""}
    }
  ]
}
```

Field notes:

- `specs` is the flattened key/value view of `info_sections` (all
  Product-information tables merged). The queue's narration and SEO
  paragraph read `specs`; keep the original sections too so
  `info.txt` can be rebuilt exactly.
- `complete` / `outcome` (`complete` | `partial` | `stopped` |
  `blocked`) plus `expected_asins` vs `included_asins` mark whether
  the zip is finished. An incomplete zip must never be mistaken for
  a complete one — producers should only auto-upload `complete` zips.
- `channel` / `amazon_tag` are producer metadata. The queue ignores
  them; descriptions always use the pipeline config's tag.

## Gate verdicts (`verify.status`)

Each product carries the dp-Verify verdict from collection time:

| status | meaning | gate behavior |
|--------|---------|---------------|
| `ok` | live dp title matches the keyword; purchasable | included |
| `mismatch` | dp title is a different product | excluded unless override |
| `unavailable` | no featured offer / out of stock | excluded unless override |
| `not_found` | dp page missing (dead ASIN) | excluded unless override |
| `blocked` | Amazon block page during verify | whole run stops; never bypassed |

Gate semantics in the queue: `asin_gate_verified` is true only when
**every** product's `verify.status` is `ok`. The scraper's override
("include ASINs that fail the gate") keeps the product in the zip but
its status stays non-ok, so the video builds and uploads private yet
never auto-schedules. Zips without `products.json` (older collects)
have no verdicts and are treated as unverified.

## info.txt (fallback)

When `products.json` is absent, the queue parses `info.txt`:

```
Keyword: Electric Cheese Grater

=== Product 1 ===
ASIN: B0DMLDZG17
Amazon title: Electric Cheese Grater Salad Shooter, 5-In-1 ...
Price:
Rating:

About this item:
- First bullet
- Second bullet

Product information:
Capacity	22 Fluid Ounces
Material	Ceramic
```

Rules the parser relies on: a `Keyword:` line, `=== Product N ===`
blocks, `ASIN:` and `Amazon title:` lines, `- ` bullets under
`About this item:`, and tab-separated `Key<TAB>Value` rows under
`Product information`. `Price:` / `Rating:` stay empty by design —
prices and ratings are never mentioned in videos. A worked template
ships in `examples/input-template/info.txt`.

## youtube-draft.json (advisory)

A metadata skeleton written at collection time (`keyword`,
`title_suggestions`, `tags`, product list, `chapters: null`). The
queue does not consume it; the real `youtube.json` package is built
after rendering by `queue_processor.py make-package` (final title,
description, chapters from the render timeline, related picks,
pinned-comment draft).

## Validation summary (what intake checks)

- Exactly 5 products expected; each title scored for keyword
  relevance (exact phrase / distinctive tokens + category signal;
  accessories and consumables borrowing the keyword score weak).
- Duplicate titles across slots are flagged and do not count as
  strong.
- Verdict: ≥4 strong → `validated`; 3 → `review`; fewer →
  `rejected`. Only `validated` zips get assets prepared.
- Media: images counted per ASIN folder; product videos are
  ffprobe-checked at build time (a "video" that is really a still
  image of the wrong product is excluded, segment goes images-only).
