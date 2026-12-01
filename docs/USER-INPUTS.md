# Supplying your own product images + info (recommended)

The pipeline can research specs and generate AI representative images from
ASINs alone. But the best videos come when **you** supply the original Amazon
listing material: the product photos and the listing text. Specs then come
straight from Amazon instead of third-party sources, and the visuals show the
exact product.

## How to package the inputs

One zip per video (one keyword), with this structure:

```
<keyword>/
  info.txt            <- filled-in template (see examples/input-template/)
  B0XXXXXXXX/         <- one folder per product, named by its ASIN
    01.jpg
    02.jpg
  B0YYYYYYYY/
    01.jpg
    ...
```

Send the zip as a chat attachment, or share a Drive link.

## Images — 3 to 8 per product is plenty

- **Main photo** (white-background hero shot) — always include it.
- Other angles and close-up detail shots.
- Lifestyle / in-use photos when available.
- **Dimension diagrams** — very useful for the specs scene.
- Feature infographics when available.
- Download the largest size: on Amazon, click the image and save the zoomed
  version. Long side ≥ 1000 px is good, ≥ 1500 px is best (video is 720p).
- Use the exact colour/variant you want shown in the video.
- Name the folder with the ASIN; image names like `01.jpg`, `02.jpg` are fine.

## info.txt — what to paste

Copy from the Amazon product page (plain text beats screenshots):

- **About this item** bullets.
- The full **Product information** table (Features & Specs, Measurements,
  Additional details) — messy paste is fine, the agent tidies it.
- The exact Amazon title, and optionally price + rating with the date you
  saw them.
- Any special instructions (which product should rank #1, tone, things to
  avoid).

A ready-to-fill template lives in `examples/input-template/info.txt`.

## What the agent does with your inputs

1. **Specs from your info first.** Model numbers, dimensions, wattage,
   capacity and warranty come from the Amazon table you supplied — no
   third-party hunting needed.
2. **Sanity-check, don't blindly trust.** Listing text is seller-written
   marketing; capacity and "best" claims can be inflated. When a number
   looks off, the agent cross-checks the manual or a reputable review and
   flags the conflict instead of repeating it.
3. **Image selection + sequencing.** The agent views every photo, picks the
   best hero and supporting shots per product, and sequences 2–3 of them
   per scene in sync with the narration (hero at the introduction,
   close-up at the feature mention, dimension diagram while measurements
   are spoken), with crossfade / Ken Burns / slide transitions.
4. **Regeneration only when needed.** If a photo is unusable (too small,
   watermarked, heavy banner text, wrong colour), the agent regenerates it
   with AI **modelled on your reference photo** — same design, same colour,
   product appearance unchanged — and reports which images were regenerated.
   Dimension diagrams are never regenerated; their numbers are used as-is.
5. **Stock and price still change.** Your download is a snapshot; do a quick
   live click on each dp link before publishing.

## Without supplied inputs

Everything still works: the agent researches specs from manuals, retailer
listings and reputable reviews, and generates AI representative images
modelled on each ASIN's brand/model/colour. Supplied inputs simply make the
result faster, more exact, and more realistic.
