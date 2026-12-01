#!/usr/bin/env python3
"""Generate gradient placeholder product images for a script.json.

Lets the examples run end-to-end before you add real product photos.
Replace the generated files in <work>/assets/ with your own images
(AI-generated representative visuals or licensed photos).

Usage: make_placeholders.py --script script.json --work work/demo
"""
import argparse, json, os

from PIL import Image, ImageDraw, ImageFont


def gradient(w, h, top, bottom):
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", required=True)
    ap.add_argument("--work", required=True)
    args = ap.parse_args()

    script = json.load(open(args.script))
    out_dir = os.path.join(args.work, "assets")
    os.makedirs(out_dir, exist_ok=True)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 26)
    except OSError:
        font = small = ImageFont.load_default()

    palettes = [((58, 64, 72), (24, 27, 31)), ((232, 98, 44), (120, 45, 15)),
                ((46, 80, 90), (18, 34, 40)), ((90, 70, 50), (35, 26, 18)),
                ((70, 60, 90), (28, 24, 40))]
    refs = []  # (ref, label)
    for sc in script["scenes"]:
        base_label = sc.get("pill") or sc.get("name") or sc.get("title", "Product").replace("\n", " ")
        for key in ("image", "bg_image"):
            if sc.get(key):
                refs.append((sc[key], base_label))
        for im in sc.get("images", []):
            refs.append((im["src"], im.get("label") or base_label))
        for row in sc.get("rows", []):
            if row.get("thumb"):
                refs.append((row["thumb"], row.get("name", base_label)))

    made = []
    seen = set()
    for i, (ref, label) in enumerate(refs):
        name = os.path.basename(ref)
        if name in seen:
            continue
        seen.add(name)
        path = os.path.join(out_dir, name)
        if os.path.exists(path):
            continue
        img = gradient(800, 1000, *palettes[i % len(palettes)])
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([150, 300, 650, 720], radius=28, outline=(245, 241, 234), width=4)
        d.text((400, 470), "PRODUCT", fill=(245, 241, 234), font=font, anchor="mm")
        d.text((400, 530), label[:34], fill=(230, 230, 230), font=small, anchor="mm")
        d.text((400, 575), name, fill=(200, 200, 200), font=small, anchor="mm")
        img.save(path, quality=90)
        made.append(name)
    print("placeholders:", ", ".join(made) if made else "(all present)")


if __name__ == "__main__":
    main()
