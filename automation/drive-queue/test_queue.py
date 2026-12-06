"""Tests for queue_processor validation logic. Run: python3 test_queue.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import queue_processor as qp

FAILURES = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f" {extra}" if extra and not cond else ""))
    if not cond:
        FAILURES.append(name)


def prod(asin, title):
    return {"asin": asin, "title": title, "about": ["Some feature bullet text here."], "specs": {}}


def verdict_for(keyword, titles, tmp_root):
    products = [prod(f"B{i:09d}", t) for i, t in enumerate(titles)]
    for p in products:
        d = os.path.join(tmp_root, p["asin"])
        os.makedirs(d, exist_ok=True)
        for j in range(4):
            open(os.path.join(d, f"{p['asin']}_img_{j}.jpg"), "wb").close()
        open(os.path.join(d, f"{p['asin']}_video.mp4"), "wb").close()
    return qp.validate(keyword, products, tmp_root)


def main():
    import tempfile
    tmp = tempfile.mkdtemp()

    v, s, _, _ = verdict_for("Egg Bite Maker", [
        "Dash Rapid Egg Cooker, Hard Boiled & Poached, Black",
        "Elite Gourmet 7-Egg Rapid Egg Cooker, Poacher/Omelet Maker",
        "Hamilton Beach Breakfast Sandwich Maker with Egg Cooker Ring",
        "Presto 07061 22-Inch Electric Ceramic Griddle",
        "Dash Deluxe Egg Cooker, 12 Hard Boiled Eggs, Black"], tmp)
    check("egg bite: rejected", v == "rejected", f"v={v} s={s}")

    v, s, _, _ = verdict_for("Churro Maker", [
        "68-Piece Spritz Cookie Press, Churro Maker, Frosting Piping Kit",
        "Churro Maker Kit Stainless Steel, Piping Bag, XL Filling Needle",
        "Churro Maker Kit, Booster Handle, Piping Bag, XL Filler, Churrera",
        "3Pcs Churro Piping Bags and Tips Set, Stainless Steel 9FT Icing Tips",
        "Churro Maker Machine & Spritz Cookie Press Gun Kit"], tmp)
    check("churro: validated", v == "validated", f"v={v} s={s}")

    v, s, _, _ = verdict_for("Cake Pop Maker", [
        "Dash Fresh Pop Popcorn Maker, Electric Hot Air Popper",
        "Baketivity DIY Cake Pop Kids Baking Kit",
        "2 Pack Cake Pop Stand with Sticks Kit",
        "CucinaPro Pizzelle Maker Electric Baker",
        "Babycakes Mini Cake Pop Maker Machine & Mold"], tmp)
    check("cake pop: rejected", v == "rejected", f"v={v} s={s}")

    v, s, _, _ = verdict_for("Slushie Maker", [
        "Ninja SLUSHi Professional Drink Maker, FS301",
        "Ninja NC501 CREAMi XL Deluxe Ice Cream Maker",
        "Ninja CREAMi 7-in-1 Ice Cream Maker NC301",
        "Hawaiian Shaved Ice Machine S900A",
        "Ninja Creami Scoop & Swirl Soft Serve Maker"], tmp)
    check("slushie: not validated", v in ("review", "rejected"), f"v={v} s={s}")

    v, s, _, _ = verdict_for("Tagine", [
        "Sadaf Ras El Hanout Seasoning - Ancient Moroccan Blend of Spices for Tagine",
        "Titanium Pans for Cooking | 8 Pcs Titanium Hammered Pro Frying Pan Set",
        "Mina Tagine Golden Ginger Saffron Cooking Sauce, Moroccan Chicken Tagine Sauce",
        "Kook Moroccan Tagine, Enameled Cast Iron Cooking Pot, 3.3 Qt",
        "Kook Moroccan Tagine, Enameled Cast Iron Cooking Pot, 3.3 Qt"], tmp)
    check("tagine: rejected (spice/sauce/pans/duplicate)", v == "rejected", f"v={v} s={s}")

    v, s, _, _ = verdict_for("Kamado Grill", [
        "Weber Original Kettle Premium Charcoal Grill, 22-Inch, Black",
        "Weber Original Kettle Charcoal Grill, 22-Inch, Black",
        "Kamado Joe Pure Paraffin All-Natural Odorless Wax Cube Fire Starters for Grill",
        "Char-Griller AKORN Jr. Portable Kamado Charcoal Grill and Smoker",
        "Char-Griller AKORN 20-Inch Kamado Charcoal Grill and Smoker"], tmp)
    check("kamado: rejected (fire starter not strong)", v == "rejected", f"v={v} s={s}")

    # parse real churro info.txt
    info = os.path.expanduser("~/workspace/video-inputs/drive-pilot/churro-maker/churro-maker/info.txt")
    if os.path.exists(info):
        kw, products = qp.parse_info(info)
        check("parse: keyword", kw == "Churro Maker", kw)
        check("parse: 5 products", len(products) == 5)
        check("parse: bullets", all(len(p["about"]) >= 4 for p in products))

    # narration draft sanity
    p = {"asin": "B0DHV5QSHQ", "title": "68-Piece Spritz Cookie Press, Churro Maker, Frosting Piping Kit",
         "about": ["3-IN-1 BAKING MACHINE: Use it as a cookie press, churro maker, and icing gun.",
                   "Includes 48 piping tips and 304 stainless steel discs."],
         "specs": {"Product Dimensions": "13 x 6.5 x 2.5 inches"},
         "images": ["a.jpg"], "video": "v.mp4", "relevance": 3}
    text = qp.draft_narration(1, p, "Churro Maker")
    check("narration: starts Number one", text.startswith("Number one."))
    check("narration: numbers spoken", "forty-eight" in text and "three oh four" in text)
    check("narration: no price/rating", "$" not in text and "rating" not in text.lower())

    # clip windows
    w = qp.clip_windows(38.0)
    check("windows: skips ends", w[0]["start"] == 1.5 and w[-1]["end"] == 36.0)

    print(f"\n{len(FAILURES)} failures" if FAILURES else "\nALL TESTS PASSED")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
