"""YouTube description generator for the ASIN video pipeline (stdlib only).

Builds a description in the channel's sample structure (title line, hook,
ranked product list with affiliate links, website line, chapters, SEO
paragraph from real product specs, related videos, keywords, hashtags,
affiliate disclosure, AI disclaimer) plus the pinned-comment draft.

Channel-specific values (affiliate tag, website line, channel name,
keyword/hashtag tails) come from automation/config.json via
automation/config.py; see config.example.json.

Hard rules: no prices, no ratings, no first-person use claims, no
invented specs — the SEO paragraph only restates facts present in the
product titles / About bullets / spec tables it is given.
"""
import importlib.util
import os
import re


def _load_pipeline_config():
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (os.path.join(here, "config.py"),
                      os.path.join(os.path.dirname(here), "config.py")):
        if os.path.exists(candidate):
            spec = importlib.util.spec_from_file_location(
                "asin_pipeline_config", candidate)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise ImportError("automation/config.py not found next to description_builder.py")


pipeline_config = _load_pipeline_config()

MAX_CHARS = 5000

AFFILIATE_DISCLOSURE = (
    "This video description contains Amazon affiliate links. As an Amazon "
    "Associate, I earn from qualifying purchases. I did not personally test "
    "or use these products. These product types, and others mentioned, are "
    "shared for informational purposes only."
)
AI_DISCLAIMER = (
    "Disclaimer: This video and description are for informational purposes "
    "only. Product listings are AI-generated and automatically collected. "
    "Always verify details directly with the manufacturer or seller before "
    "purchasing."
)

MATERIALS = ("stainless steel", "cast iron", "ceramic", "porcelain", "glass",
             "silicone", "bamboo", "wheat straw", "melamine", "stoneware",
             "granite", "nonstick", "carbon steel", "wooden", "plastic",
             "copper", "enameled", "hard anodized", "titanium")
SPEC_KEYS = ("Capacity", "Item Capacity", "Product Dimensions",
             "Item Dimensions L x W x H", "Material", "Number of Items",
             "Item Weight", "Special Feature", "Power Source", "Wattage",
             "Voltage", "Brand", "Color")


def dp_link(asin):
    tag = (pipeline_config.get("amazon_tag") or "").strip()
    link = f"https://www.amazon.com/dp/{asin}"
    return f"{link}?tag={tag}" if tag else link


def watch_link(video_id):
    return f"https://www.youtube.com/watch?v={video_id}"


def format_time(seconds):
    seconds = int(seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


def singular(keyword):
    words = keyword.split()
    if not words:
        return keyword
    last = words[-1]
    if len(last) > 3 and last.lower().endswith("s") and not last.lower().endswith("ss"):
        words[-1] = last[:-1]
    return " ".join(words)


def short_name(title, limit=64):
    t = re.sub(r"\s+", " ", title or "").strip()
    if len(t) <= limit:
        return t
    return t[:limit].rsplit(" ", 1)[0].rstrip(",|-")


def _clean_fact(text):
    """Keep a factual fragment safe: drop price/rating/first-person claims."""
    t = re.sub(r"\s+", " ", text or "").strip()
    t = re.sub(r"^[A-Z0-9 ,&'/-]{4,}:\s*", "", t)
    t = re.sub(r"【[^】]*】", "", t)
    if "$" in t or re.search(r"\b(price|rating|stars?|reviews?)\b", t, re.I):
        return ""
    if re.search(r"\b(I|we|our|us|my)\b", t):
        return ""
    return t.rstrip(" .")


def _product_fact(p):
    """One factual sentence from specs/About/title, or a safe fallback."""
    specs = p.get("specs") or {}
    name = short_name(p.get("title", ""), 44)
    labels = {"Product Dimensions": "measures",
              "Item Dimensions L x W x H": "measures",
              "Capacity": "has a capacity of",
              "Item Capacity": "has a capacity of",
              "Material": "is made of",
              "Color": "comes in",
              "Number of Items": "includes",
              "Item Weight": "weighs",
              "Power Source": "runs on",
              "Wattage": "is rated at",
              "Voltage": "runs on"}
    for key in SPEC_KEYS:
        val = specs.get(key)
        if val:
            frag = _clean_fact(str(val))
            if not frag:
                continue
            if key in ("Capacity", "Item Capacity") and "pound" in frag.lower():
                continue  # weight mislabeled as capacity in some listings
            if key == "Color" and len(frag.split()) > 3:
                continue
            label = labels.get(key, "features")
            suffix = " items" if key == "Number of Items" else ""
            shown = frag.lower() if key in ("Material", "Color") else frag
            return f"The {name} {label} {shown}{suffix}."
    for bullet in p.get("about") or []:
        frag = _clean_fact(bullet)
        if len(frag) >= 30:
            frag = frag[:150].rsplit(" ", 1)[0]
            return f"The {name} — {frag[0].lower() + frag[1:]}."
    title = (p.get("title") or "").lower()
    for mat in MATERIALS:
        if mat in title:
            return f"The {name} is a {mat} option in this lineup."
    m = re.search(r"(\d+)[- ]?(piece|pack|pcs|count)", title)
    if m:
        return f"The {name} is a {m.group(1)}-{m.group(2)} option in this lineup."
    return f"The {name} rounds out the five picks compared in this video."


def build_seo_paragraph(keyword, products):
    niche = pipeline_config.get("niche_label") or "kitchen"
    sentences = [f"This {keyword.lower()} roundup compares the top five "
                 f"picks side by side for everyday {niche} use."]
    for p in products:
        sentences.append(_product_fact(p))
    sentences.append("Compare sizes, materials, and included pieces above "
                     f"to find the right fit for your {niche}.")
    return sentences


def derive_keywords(keyword, products, limit=12):
    kw = keyword.strip()
    low = kw.lower()
    sing = singular(low)
    phrases = [kw, low, sing, f"best {low} 2026", f"{low} for kitchen",
               f"{sing} set" if not sing.endswith("set") else sing]
    titles = " ".join((p.get("title") or "").lower() for p in products)
    for mat in MATERIALS:
        if mat in titles:
            phrases.append(f"{mat} {sing}")
    for p in products:
        brand = re.split(r"[\s,|-]", (p.get("title") or "").strip())[0]
        if brand and len(brand) > 2 and brand.lower() not in low:
            phrases.append(brand.lower())
    phrases += list(pipeline_config.get("keywords_tail") or [])
    seen, out = set(), []
    for ph in phrases:
        ph = re.sub(r"\s+", " ", ph).strip()
        if ph and ph.lower() not in seen:
            seen.add(ph.lower())
            out.append(ph)
    return out[:limit]


def derive_hashtags(keyword):
    camel = "".join(w.capitalize() for w in re.findall(r"[a-z0-9]+", keyword.lower()))
    sing = "".join(w.capitalize() for w in re.findall(r"[a-z0-9]+", singular(keyword.lower())))
    tags = [f"#{camel}"]
    if sing and sing != camel:
        tags.append(f"#{sing}")
    else:
        tags.append(f"#{camel}s")
    tags += list(pipeline_config.get("hashtags_tail") or [])
    seen, out = set(), []
    for t in tags:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out[:5]


def _chapter_lines(keyword, chapters, year):
    lines = []
    n = len(chapters)
    for i, (seconds, label) in enumerate(chapters):
        label = re.sub(r"\s+", " ", str(label)).strip()
        low = label.lower()
        if i == 0 and low in ("intro", "introduction"):
            label = f"Intro — Best {singular(keyword)} {year}"
        elif i == n - 1 and low in ("final thoughts", "outro", "conclusion", "closing"):
            label = f"Which {singular(keyword)} Should You Buy?"
        else:
            label = re.sub(r"^#\d+\s+", "", label)
            if not label.lower().endswith("review"):
                label += " Review"
        lines.append(f"{format_time(seconds)} {label}")
    return lines


def build_description(keyword, products, chapters, related, title=None, year=2026):
    """Return {title, description, pinned_comment, keywords, hashtags}.

    products: ranked dicts with rank/asin/title (+ optional about/specs).
    chapters: [(seconds, label)] in countdown order.
    related: [{title, videoId}] (up to 5 used).
    """
    products = sorted(products, key=lambda p: p.get("rank", 99))
    if title is None:
        title = f"{keyword} — 5 Best Picks for {year}"
    hook = (f"Discover the best {singular(keyword).lower()} picks for {year}, "
            f"compared side by side so you can choose with confidence.")

    def product_block(title_limit=200):
        lines = []
        for p in products:
            lines.append(f"✅ {p.get('rank')}. {short_name(p.get('title', ''), title_limit)}")
            lines.append(f"👉 {dp_link(p.get('asin', ''))}")
        return lines

    seo_sentences = build_seo_paragraph(keyword, products)
    keywords = derive_keywords(keyword, products)
    hashtags = derive_hashtags(keyword)

    def assemble(seo, kw_phrases, title_limit=200):
        parts = [title, "", hook]
        parts += product_block(title_limit)
        website_line = (pipeline_config.get("website_line") or "").strip()
        if website_line:
            parts += ["", website_line]
        parts += ["", "Chapters:"]
        parts += _chapter_lines(keyword, chapters, year)
        parts += ["", " ".join(seo)]
        if related:
            parts += ["", "📺 Related Videos You Might Like:"]
            for r in related[:5]:
                parts.append(f"✅ {r.get('title', '')}")
                parts.append(f"🔗 {watch_link(r.get('videoId', ''))}")
        parts += ["", f"Keywords: {', '.join(kw_phrases)}",
                  "", f"Hashtags: {' '.join(hashtags)}",
                  "", AFFILIATE_DISCLOSURE, "", AI_DISCLAIMER]
        return "\n".join(parts)

    description = assemble(seo_sentences, keywords)
    while len(description) > MAX_CHARS and len(seo_sentences) > 1:
        seo_sentences = seo_sentences[:-1]
        description = assemble(seo_sentences, keywords)
    while len(description) > MAX_CHARS and len(keywords) > 3:
        keywords = keywords[:-1]
        description = assemble(seo_sentences, keywords)
    limit = 120
    while len(description) > MAX_CHARS and limit > 40:
        limit -= 20
        description = assemble(seo_sentences, keywords, title_limit=limit)
    if len(description) > MAX_CHARS:
        description = description[:MAX_CHARS]

    pinned_lines = [f"🛒 All {len(products)} {keyword.lower()} picks from the video:"]
    for p in products:
        pinned_lines.append(
            f"#{p.get('rank')} {short_name(p.get('title', ''), 60)} — {dp_link(p.get('asin', ''))}")
    channel = (pipeline_config.get("channel_name") or "").strip()
    earner = f"{channel} earns" if channel else "I earn"
    pinned_lines.append(f"As an Amazon Associate, {earner} from qualifying "
                        "purchases. I did not personally test or use these products.")
    return {"title": title, "description": description,
            "pinned_comment": "\n".join(pinned_lines),
            "keywords": keywords, "hashtags": hashtags}
