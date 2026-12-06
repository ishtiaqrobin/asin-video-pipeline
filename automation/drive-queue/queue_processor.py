"""Drive queue processor for the ASIN video pipeline (stdlib only).

Intake: list the Drive intake folder (config drive_folder_name,
default "Video Inputs"), download new zips, parse products.json /
info.txt, validate ASIN/product relevance + media completeness,
prepare countdown-builder assets and a narration script draft, and
track per-zip state so nothing is processed twice.

States: new -> downloaded -> validated | rejected | review
        validated -> assets_ready -> rendered -> uploaded_private
        uploaded_private -> awaiting_asin_check -> scheduled -> done

Rendering, thumbnail generation and upload are driven by the agent/cron
run using the prepared assets + script draft (see docs/CRONS.md).

Channel-specific values (audit sheet, folder name, channel name,
timezones, paths) come from automation/config.json via
automation/config.py; see docs/SETUP-AUTOMATION.md.
"""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone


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
    raise ImportError("automation/config.py not found next to queue_processor.py")


pipeline_config = _load_pipeline_config()

BASE = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(BASE, "queue_state.json")
WORK_DIR = os.path.join(BASE, "work")
GWS = "/opt/hatch/bin/hatch_gws_cli"


def _folder_name():
    return pipeline_config.get("drive_folder_name") or "Video Inputs"


def _builder_dir():
    return pipeline_config.resolve_builder_dir()


def _uploader_dir():
    return pipeline_config.resolve_uploader_dir(BASE)


def _catalog_path():
    return os.path.join(_uploader_dir(), "catalog.json")


def _audit_columns():
    pl = pipeline_config.get("primary_tz_label") or "BD"
    sl = pipeline_config.get("secondary_tz_label") or "ET"
    return [f"Build Date ({pl})", "Keyword", "Drive Zip", "Drive File ID",
            "Video Title", "YouTube Link", "Video ID",
            f"Scheduled Publish ({pl})", f"Scheduled Publish ({sl})",
            "Playlist", "ASIN Gate", "Status", "Drive Zip Cleaned",
            "Notes"]


AUDIT_COLUMNS = _audit_columns()

sys.path.insert(0, BASE)
import description_builder  # noqa: E402
import schedule_planner  # noqa: E402

STOP = {"the", "a", "an", "and", "for", "with", "set", "kit", "pcs", "pack",
        "on", "of", "to", "in", "new", "best", "top"}
ACCESSORY_WORDS = {"bags", "tips", "stand", "holder", "replacement", "refill",
                   "liners", "sheets", "covers", "case", "rack", "organizer"}
# Consumables that borrow the keyword (spice blends, sauces, fire starters)
# are never the product itself.
CONSUMABLE_WORDS = {"seasoning", "sauce", "spice", "blend", "cubes", "starters",
                    "paraffin", "wax", "powder", "rub", "marinade", "mix"}
CATEGORY_SIGNALS = {
    "maker": {"maker", "machine", "press", "cooker", "kit", "gun"},
    "bowl": {"bowl"},
    "pan": {"pan", "skillet"},
    "grill": {"grill", "griddle"},
    "mill": {"mill", "grinder"},
    "pitcher": {"pitcher", "jug"},
    "turntable": {"turntable", "stand"},
    "fryer": {"fryer"},
    "tagine": {"pot", "cooker", "cookware", "dutch", "cast", "enameled", "clay"},
}


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {"zips": {}}


def save_state(state):
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)


def gws(*args):
    out = subprocess.run([GWS, "drive", *args], capture_output=True, text=True, timeout=300)
    if out.returncode != 0:
        raise RuntimeError(f"gws failed: {out.stderr[:400]}")
    return json.loads(out.stdout)


def resolve_folder_id():
    """Find the live intake folder by name (the scraper recreates it if
    the cached folder was deleted), falling back to the configured
    drive_folder_id_fallback when the name lookup finds nothing."""
    folder_name = _folder_name()
    out = gws("files", "list", "--params", json.dumps({
        "q": f"name = '{folder_name}' and "
             "mimeType = 'application/vnd.google-apps.folder' "
             "and trashed = false",
        "fields": "files(id,name,modifiedTime)", "pageSize": 20}))
    files = out.get("files") or []
    if files:
        files.sort(key=lambda f: f.get("modifiedTime", ""), reverse=True)
        return files[0]["id"]
    fallback = (pipeline_config.get("drive_folder_id_fallback") or "").strip()
    if fallback:
        return fallback
    raise pipeline_config.ConfigError(
        f"Drive intake folder '{folder_name}' not found. Create a folder "
        f"with that name in Google Drive (see docs/SETUP-AUTOMATION.md) "
        f"or set \"drive_folder_id_fallback\" in automation/config.json.")


def list_folder_zips(folder_id=None):
    if folder_id is None:
        folder_id = resolve_folder_id()
    data = gws("files", "list", "--params", json.dumps({
        "q": f"'{folder_id}' in parents and trashed = false",
        "pageSize": 100,
        "fields": "files(id,name,size,modifiedTime,mimeType)"}))
    return [f for f in data.get("files", []) if f["name"].endswith(".zip")]


def download_zip(file_id, dest):
    gws("files", "get", "--params", json.dumps({"fileId": file_id, "alt": "media"}), "-o", dest)
    return dest


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_zip(zip_path, dest):
    os.makedirs(dest, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(dest)
    for root, dirs, files in os.walk(dest):
        if "info.txt" in files:
            return root
    raise ValueError("info.txt not found in zip")


def parse_info(info_path):
    with open(info_path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    keyword = ""
    m = re.search(r"^Keyword:\s*(.+)$", text, re.M)
    if m:
        keyword = m.group(1).strip()
    products = []
    blocks = re.split(r"=== Product \d+ ===", text)[1:]
    for block in blocks:
        asin = re.search(r"^ASIN:\s*(\S+)", block, re.M)
        title = re.search(r"^Amazon title\s*:\s*(.+)$", block, re.M)
        about = []
        am = re.search(r"About this item:\n(.*?)(?:\nProduct information|\Z)", block, re.S)
        if am:
            about = [ln.strip()[2:].strip() for ln in am.group(1).splitlines()
                     if ln.strip().startswith("- ")]
        specs = {}
        sm = re.search(r"Product information.*?\n(.*?)(?:\n=+|\Z)", block, re.S)
        if sm:
            for ln in sm.group(1).splitlines():
                if "\t" in ln:
                    k, v = ln.split("\t", 1)
                    specs[k.strip()] = v.strip()
        products.append({
            "asin": asin.group(1) if asin else "",
            "title": title.group(1).strip() if title else "",
            "about": about,
            "specs": specs,
        })
    return keyword, products


def load_products(root):
    """Prefer products.json (machine-readable, written by newer scraper
    builds); fall back to parsing info.txt for older zips."""
    pj = os.path.join(root, "products.json")
    if os.path.exists(pj):
        with open(pj, encoding="utf-8") as f:
            data = json.load(f)
        products = []
        for p in data.get("products") or []:
            products.append({
                "asin": p.get("asin", ""),
                "title": p.get("title", ""),
                "about": p.get("about") or [],
                "specs": p.get("specs") or {},
                "verify": p.get("verify") or {},
            })
        return data.get("keyword", ""), products
    return parse_info(os.path.join(root, "info.txt"))


def tokens(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w for w in words if w not in STOP and len(w) > 2]


def stem(w):
    w = w.lower()
    if len(w) > 3 and w.endswith("s"):
        w = w[:-1]
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


def relevance(keyword, title):
    """Return (score 0..3, note). 3=exact phrase, 2=strong, 1=weak, 0=mismatch.

    Strong requires every distinctive keyword token (all but the head noun)
    plus a category signal, so "egg cooker" never passes for "egg bite maker".
    Accessory titles (bags/tips/stand...) without a real maker signal are weak.
    """
    kw_tokens = [stem(w) for w in tokens(keyword)]
    t_tokens = {stem(w) for w in tokens(title)}
    t_text = " ".join(stem(w) for w in re.findall(r"[a-z0-9]+", title.lower()))
    if not kw_tokens:
        return 0, "empty keyword"
    head = kw_tokens[-1]
    distinctive = kw_tokens[:-1] or kw_tokens
    signals = {stem(s) for s in CATEGORY_SIGNALS.get(head, {head})}
    strong_signals = signals - {"kit"}
    accessory = {stem(a) for a in ACCESSORY_WORDS}
    has_accessory = bool(t_tokens & accessory)
    has_signal = bool(t_tokens & signals)
    has_strong_signal = bool(t_tokens & strong_signals)
    consumable = {stem(c) for c in CONSUMABLE_WORDS}
    if t_tokens & consumable:
        return 1, "consumable borrowing the keyword, not the product"
    phrase = " ".join(kw_tokens)
    if phrase in t_text and not (has_accessory and not has_strong_signal):
        if len(kw_tokens) == 1 and not has_signal:
            return 1, "keyword mentioned but no category signal"
        return 3, "exact keyword phrase in title"
    if all(w in t_tokens for w in distinctive) and has_signal:
        if has_accessory and not has_strong_signal:
            return 1, "accessory for keyword, not the product itself"
        return 2, "distinctive tokens + category match"
    if any(w in t_tokens for w in distinctive) or has_signal:
        return 1, "partial match only"
    return 0, "no keyword tokens in title"


def validate(keyword, products, root):
    notes = []
    per_product = []
    if len(products) != 5:
        notes.append(f"expected 5 products, found {len(products)}")
    strong = 0
    seen_signatures = set()
    for p in products:
        asin_dir = os.path.join(root, p["asin"])
        images = []
        video = None
        if os.path.isdir(asin_dir):
            for fn in sorted(os.listdir(asin_dir)):
                if fn.endswith(".jpg"):
                    images.append(fn)
                elif fn.endswith(".mp4"):
                    video = fn
        score, note = relevance(keyword, p["title"])
        signature = " ".join(tokens(p["title"])[:5])
        if signature in seen_signatures and score >= 2:
            note += "; duplicate of another slot"
            notes.append(f"{p['asin']}: duplicate title of another product")
        elif score >= 2:
            strong += 1
        seen_signatures.add(signature)
        per_product.append({**p, "images": images, "video": video,
                            "relevance": score, "relevance_note": note})
        if len(images) < 3:
            notes.append(f"{p['asin']}: only {len(images)} images")
        if not p["about"]:
            notes.append(f"{p['asin']}: no About bullets")
    if strong >= 4:
        verdict = "validated"
    elif strong == 3:
        verdict = "review"
    else:
        verdict = "rejected"
    return verdict, strong, per_product, notes


NUM_WORDS = {0: "zero", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five",
             6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten", 12: "twelve",
             20: "twenty", 24: "twenty-four", 48: "forty-eight", 50: "fifty",
             100: "one hundred", 304: "three oh four", 316: "three sixteen"}


def speak_numbers(text):
    def repl(m):
        n = int(m.group(0))
        return NUM_WORDS.get(n, m.group(0))
    return re.sub(r"\b\d+\b", repl, text)


def clean_bullet(b):
    b = re.sub(r"^[A-Z0-9 ,&'/-]{4,}:\s*", "", b)
    b = re.sub(r"【[^】]*】", "", b)
    b = re.sub(r"\s+", " ", b).strip()
    b = re.sub(r"\b(we|our|us)\b", "you", b, flags=re.I)
    if b and not b.endswith("."):
        b += "."
    return b


def feature_score(p):
    text = (p["title"] + " " + " ".join(p["about"])).lower()
    score = p["relevance"] * 10 + len(p["about"])
    for kw in ("stainless steel", "304", "set", "kit", "complete", "xl",
               "extra-large", "dishwasher", "warranty", "adjustable"):
        if kw in text:
            score += 2
    if p["video"]:
        score += 1
    return score


def short_title(title, limit=70):
    t = re.sub(r"\s+", " ", title).strip()
    if len(t) <= limit:
        return t
    cut = t[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",|-")


def draft_narration(rank, p, keyword):
    name = short_title(p["title"], 60)
    lines = [f"Number {NUM_WORDS.get(rank, rank)}. {name}."]
    bullets = [clean_bullet(b) for b in p["about"][:3]]
    bullets = [speak_numbers(b) for b in bullets if len(b) > 25]
    lines.extend(bullets[:3])
    dims = p["specs"].get("Product Dimensions") or p["specs"].get("Item Dimensions L x W x H")
    if dims:
        lines.append(f"It measures {speak_numbers(dims.lower())}, sized for everyday home use.")
    lines.append("Check the product page for full details before you buy.")
    return " ".join(lines)


def probe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True, timeout=60)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def clip_windows(duration):
    """Default usable windows: skip first 1.5s and last 2s (packshots)."""
    start, end = 1.5, max(2.5, duration - 2.0)
    if end - start <= 12:
        return [{"start": round(start, 1), "end": round(end, 1)}]
    mid = (start + end) / 2
    return [{"start": round(start, 1), "end": round(mid, 1)},
            {"start": round(mid, 1), "end": round(end, 1)}]


def prepare_assets(per_product_ranked, root, slug):
    builder_dir = _builder_dir()
    proj = os.path.join(builder_dir, slug)
    assets = os.path.join(proj, "assets")
    os.makedirs(assets, exist_ok=True)
    intro_src = (pipeline_config.get("channel_intro_path") or "").strip() or \
        os.path.join(builder_dir, "full", "assets", "channel-intro-original.mp4")
    intro_src = os.path.expanduser(intro_src)
    if not os.path.exists(intro_src):
        raise pipeline_config.ConfigError(
            f"channel intro video not found: {intro_src}. Put your channel "
            f"intro MP4 there or set \"channel_intro_path\" in "
            f"automation/config.json (see docs/SETUP-AUTOMATION.md).")
    subprocess.run(["cp", intro_src, os.path.join(assets, "channel-intro-original.mp4")], check=True)
    segments = []
    for rank, p in per_product_ranked:
        tag = f"p{rank}"
        images = []
        for i, fn in enumerate(p["images"][:7]):
            dst = f"{tag}-img{i}.jpg"
            subprocess.run(["cp", os.path.join(root, p["asin"], fn), os.path.join(assets, dst)], check=True)
            images.append(f"assets/{dst}")
        seg = {"id": f"{rank + 1:02d}_p{rank}", "type": "product", "rank": rank,
               "chapter": f"#{rank} {short_title(p['title'], 34)}",
               "name": short_title(p["title"], 90),
               "text": draft_narration(rank, p, ""), "images": images}
        if p["video"]:
            src = os.path.join(root, p["asin"], p["video"])
            dst = f"{tag}-clip.mp4"
            subprocess.run(["cp", src, os.path.join(assets, dst)], check=True)
            seg["clips"] = [{**w, "src": f"assets/{dst}"} for w in clip_windows(probe_duration(src))]
        segments.append(seg)
    return proj, segments


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def build_script(keyword, segments):
    title_lines = [keyword.upper(), "5 BEST PICKS FOR 2026"]
    intro = {"id": "01_intro", "type": "intro", "chapter": "Intro",
             "text": f"{keyword}, five best picks for 2026. Discover the best products "
                     "for your lifestyle. We've curated the top selections just for you."}
    channel = (pipeline_config.get("channel_name") or "").strip()
    niche = pipeline_config.get("niche_label") or "kitchen"
    subscribe = (f"subscribe to {channel} for more {niche} finds every week."
                 if channel else f"subscribe for more {niche} finds every week.")
    outro = {"id": "07_outro", "type": "outro", "chapter": "Final Thoughts",
             "text": f"That wraps up our top five {keyword.lower()} picks for 2026. "
                     "Check the links in the description for the latest details on each pick. "
                     f"If you enjoyed this countdown, {subscribe} Thanks for watching."}
    ordered = sorted(segments, key=lambda s: -s["rank"])
    return {"intro_title_lines": title_lines,
            "intro_subtitle": "Discover the best products for your lifestyle.",
            "channel_intro": "assets/channel-intro-original.mp4",
            "voice": "af_heart",
            "segments": [intro] + ordered + [outro]}


def intake(download=True, log=print):
    state = load_state()
    zips = list_folder_zips()
    log(f"folder zips: {len(zips)}")
    seen_name_size = {(r.get("name"), str(r.get("size")))
                      for r in state["zips"].values()
                      if r.get("state") not in (None, "new", "duplicate")}
    for z in zips:
        rec = state["zips"].get(z["id"])
        if rec and rec.get("state") not in (None, "new"):
            log(f"skip {z['name']} (state={rec['state']})")
            continue
        if (z["name"], str(z.get("size"))) in seen_name_size:
            state["zips"][z["id"]] = {
                "name": z["name"], "drive_id": z["id"], "size": z.get("size"),
                "slug": slugify(z["name"].replace(".zip", "")),
                "state": "duplicate", "seen_at": now_iso()}
            log(f"duplicate {z['name']} (same name+size already tracked)")
            continue
        seen_name_size.add((z["name"], str(z.get("size"))))
        slug = slugify(z["name"].replace(".zip", ""))
        rec = {"name": z["name"], "drive_id": z["id"], "size": z.get("size"),
               "slug": slug, "state": "new", "seen_at": now_iso()}
        state["zips"][z["id"]] = rec
        if not download:
            continue
        work = os.path.join(WORK_DIR, slug)
        os.makedirs(work, exist_ok=True)
        zip_path = os.path.join(work, z["name"])
        if not os.path.exists(zip_path):
            log(f"download {z['name']} ...")
            download_zip(z["id"], zip_path)
        rec["sha256"] = sha256_of(zip_path)
        rec["state"] = "downloaded"
        root = extract_zip(zip_path, os.path.join(work, "extracted"))
        keyword, products = load_products(root)
        verdict, strong, per_product, notes = validate(keyword, products, root)
        gate_ok = bool(products) and all(
            (p.get("verify") or {}).get("status") == "ok" for p in products)
        rec.update({"keyword": keyword, "verdict": verdict, "strong": strong,
                    "notes": notes, "asin_gate_verified": gate_ok,
                    "products": [{k: p[k] for k in ("asin", "title", "relevance", "relevance_note")}
                                 | {"images": len(p["images"]), "video": bool(p["video"])}
                                 for p in per_product]})
        rec["state"] = verdict
        log(f"{z['name']}: keyword='{keyword}' verdict={verdict} strong={strong}/5")
        for p in per_product:
            log(f"  {p['asin']} rel={p['relevance']} imgs={len(p['images'])} "
                f"video={'y' if p['video'] else 'n'} :: {p['title'][:60]}")
        if verdict == "validated":
            ranked = sorted(per_product, key=feature_score, reverse=True)
            ranked_pairs = [(i + 1, p) for i, p in enumerate(ranked)]
            proj, segments = prepare_assets(ranked_pairs, root, slug)
            script = build_script(keyword, segments)
            with open(os.path.join(proj, "script.json"), "w", encoding="utf-8") as f:
                json.dump(script, f, indent=1)
            rec["ranking"] = [{"rank": r, "asin": p["asin"]} for r, p in ranked_pairs]
            rec["project_dir"] = proj
            rec["state"] = "assets_ready"
            log(f"  assets + script draft ready: {proj}")
        save_state(state)
    save_state(state)
    return state


def revalidate(log=print):
    """Re-run validation on downloaded zips after validator changes.
    Preserves states past validation (uploaded/awaiting/scheduled)."""
    state = load_state()
    for rec in state["zips"].values():
        if rec.get("state") not in ("validated", "review", "rejected", "assets_ready"):
            continue
        slug = rec["slug"]
        zip_path = os.path.join(WORK_DIR, slug, rec["name"])
        root = extract_zip(zip_path, os.path.join(WORK_DIR, slug, "extracted"))
        keyword, products = load_products(root)
        verdict, strong, per_product, notes = validate(keyword, products, root)
        rec.update({"keyword": keyword, "verdict": verdict, "strong": strong,
                    "notes": notes,
                    "products": [{k: p[k] for k in ("asin", "title", "relevance", "relevance_note")}
                                 | {"images": len(p["images"]), "video": bool(p["video"])}
                                 for p in per_product]})
        rec["state"] = verdict
        log(f"{rec['name']}: verdict={verdict} strong={strong}/5")
        if verdict == "validated":
            ranked = sorted(per_product, key=feature_score, reverse=True)
            ranked_pairs = [(i + 1, p) for i, p in enumerate(ranked)]
            proj, segments = prepare_assets(ranked_pairs, root, slug)
            script = build_script(keyword, segments)
            with open(os.path.join(proj, "script.json"), "w", encoding="utf-8") as f:
                json.dump(script, f, indent=1)
            rec["ranking"] = [{"rank": r, "asin": p["asin"]} for r, p in ranked_pairs]
            rec["project_dir"] = proj
            rec["state"] = "assets_ready"
        save_state(state)
    return state


def summary(state):
    rows = []
    for rec in state["zips"].values():
        rows.append({"zip": rec["name"], "keyword": rec.get("keyword"),
                     "state": rec.get("state"), "strong": rec.get("strong")})
    return rows


# ---------------------------------------------------------------- audit sheet

def bd_today():
    from zoneinfo import ZoneInfo
    tz = pipeline_config.get("primary_timezone") or "Asia/Dhaka"
    return datetime.now(ZoneInfo(tz)).strftime("%Y-%m-%d")


def gws_raw(args):
    out = subprocess.run([GWS, *args], capture_output=True, text=True, timeout=300)
    if out.returncode != 0:
        raise RuntimeError(f"gws failed: {out.stderr[:400]}")
    return json.loads(out.stdout) if out.stdout.strip() else {}


def audit_row(rec):
    """Pure: build one Audit Log row (14 cells) from a queue record."""
    video_id = rec.get("video_id") or ""
    gate = "verified" if rec.get("asin_gate_verified") else (
        "forced" if rec.get("gate_forced") else "pending")
    status = rec.get("state") or ""
    notes = rec.get("audit_notes") or ""
    return [
        rec.get("build_date") or "",
        rec.get("keyword") or "",
        rec.get("name") or "",
        rec.get("drive_id") or "",
        rec.get("video_title") or "",
        f"https://www.youtube.com/watch?v={video_id}" if video_id else "",
        video_id,
        rec.get("publish_bd") or "",
        rec.get("publish_et") or "",
        rec.get("playlist") or "",
        gate,
        status,
        rec.get("drive_cleaned_at") or "",
        notes,
    ]


def audit_find_row(rows, drive_id, keyword, video_id):
    """Return 1-based sheet row for an existing audit entry, or None.

    Match by Drive File ID (col D); fall back to Keyword (B) + Video ID (G).
    """
    for i, row in enumerate(rows):
        cells = list(row) + [""] * (len(AUDIT_COLUMNS) - len(row))
        if drive_id and cells[3] == drive_id:
            return i + 1
        if keyword and video_id and cells[1] == keyword and cells[6] == video_id:
            return i + 1
    return None


def _audit_tab():
    return pipeline_config.get("audit_tab") or "Audit Log"


def audit_read_rows(runner=gws_raw):
    data = runner(["sheets", "spreadsheets", "values", "get", "--params",
                   json.dumps({"spreadsheetId": pipeline_config.require_audit_sheet_id(),
                               "range": f"{_audit_tab()}!A:N"})])
    return data.get("values") or []


def audit_upsert(rec, runner=gws_raw):
    """Insert or update the audit row for one queue record. Returns action."""
    sheet_id = pipeline_config.require_audit_sheet_id()
    tab = _audit_tab()
    rows = audit_read_rows(runner)
    if not rows:
        runner(["sheets", "spreadsheets", "values", "append", "--params",
                json.dumps({"spreadsheetId": sheet_id,
                            "range": f"{tab}!A1", "valueInputOption": "RAW",
                            "insertDataOption": "INSERT_ROWS"}),
                "--json", json.dumps({"values": [AUDIT_COLUMNS]})])
        rows = [AUDIT_COLUMNS]
    row = audit_row(rec)
    found = audit_find_row(rows, rec.get("drive_id"), rec.get("keyword"),
                           rec.get("video_id"))
    if found:
        runner(["sheets", "spreadsheets", "values", "update", "--params",
                json.dumps({"spreadsheetId": sheet_id,
                            "range": f"{tab}!A{found}:N{found}",
                            "valueInputOption": "RAW"}),
                "--json", json.dumps({"values": [row]})])
        rec["audit_row"] = found
        return f"updated row {found}"
    runner(["sheets", "spreadsheets", "values", "append", "--params",
            json.dumps({"spreadsheetId": sheet_id,
                        "range": f"{tab}!A1", "valueInputOption": "RAW",
                        "insertDataOption": "INSERT_ROWS"}),
            "--json", json.dumps({"values": [row]})])
    rec["audit_row"] = len(rows) + 1
    return f"appended row {len(rows) + 1}"


def trash_drive_zip(drive_id, runner=gws_raw):
    runner(["drive", "files", "update", "--params",
            json.dumps({"fileId": drive_id}),
            "--json", json.dumps({"trashed": True})])


# ------------------------------------------------------------- package builder

def load_uploader():
    uploader_dir = _uploader_dir()
    if uploader_dir not in sys.path:
        sys.path.insert(0, uploader_dir)
    import youtube_uploader
    return youtube_uploader


def find_rec(state, slug=None, drive_id=None):
    for rec in state["zips"].values():
        if drive_id and rec.get("drive_id") == drive_id:
            return rec
        if slug and rec.get("slug") == slug:
            return rec
    return None


def make_package(state, slug, chapters, title=None, video_file=None,
                 thumbnail_file=None, log=print):
    """Build youtube.json (description + related + pinned draft) for a zip."""
    rec = find_rec(state, slug=slug)
    if rec is None:
        raise ValueError(f"no queue entry for slug {slug}")
    root = extract_zip(os.path.join(WORK_DIR, slug, rec["name"]),
                       os.path.join(WORK_DIR, slug, "extracted"))
    keyword, products = load_products(root)
    by_asin = {p["asin"]: p for p in products}
    ranked = []
    for entry in rec.get("ranking") or []:
        p = dict(by_asin.get(entry["asin"], {}))
        p["rank"] = entry["rank"]
        p.setdefault("asin", entry["asin"])
        ranked.append(p)
    if not ranked:
        ranked = [{**p, "rank": i + 1} for i, p in enumerate(products)]
    yu = load_uploader()
    related = []
    catalog_path = _catalog_path()
    if os.path.exists(catalog_path):
        with open(catalog_path, encoding="utf-8") as f:
            catalog = json.load(f)
        related = yu.suggest_related(catalog, {
            "keyword": keyword, "title": title or keyword,
            "products": [{"name": p.get("title", "")} for p in ranked]})
    built = description_builder.build_description(
        keyword, ranked, chapters, related, title=title)
    pkg = {
        "title": built["title"],
        "description": built["description"],
        "tags": built["keywords"],
        "chapters": [{"time": description_builder.format_time(s), "title": label}
                     for s, label in chapters],
        "products": [{"rank": p["rank"], "asin": p["asin"],
                      "name": p.get("title", ""),
                      "link": description_builder.dp_link(p["asin"])}
                     for p in ranked],
        "pinned_comment_draft": built["pinned_comment"],
        "related_videos": related,
        "keyword": keyword,
        "category_id": int(pipeline_config.get("category_id") or 26),
        "language": pipeline_config.get("language") or "en",
        "made_for_kids": False,
        "privacy": "private", "publish_at": None,
        "playlist": yu.playlist_for(keyword),
        "source_zip_name": rec["name"],
        "source_zip_drive_file_id": rec.get("drive_id"),
        "video_file": video_file, "thumbnail_file": thumbnail_file,
        "asin_gate_verified": bool(rec.get("asin_gate_verified")),
    }
    proj = rec.get("project_dir") or os.path.join(_builder_dir(), slug)
    os.makedirs(proj, exist_ok=True)
    pkg_path = os.path.join(proj, "youtube.json")
    with open(pkg_path, "w", encoding="utf-8") as f:
        json.dump(pkg, f, indent=1)
    rec["package_path"] = pkg_path
    rec["video_title"] = built["title"]
    rec["playlist"] = pkg["playlist"]
    if video_file:
        rec["video_path"] = video_file
    if thumbnail_file:
        rec["thumbnail_path"] = thumbnail_file
    log(f"package written: {pkg_path} (related: {len(related)})")
    return pkg_path


def record_upload(state, slug, video_id, title=None, package_path=None,
                  video_path=None, thumbnail_path=None, runner=gws_raw,
                  log=print):
    rec = find_rec(state, slug=slug)
    if rec is None:
        raise ValueError(f"no queue entry for slug {slug}")
    rec["video_id"] = video_id
    if title:
        rec["video_title"] = title
    if package_path:
        rec["package_path"] = package_path
    if video_path:
        rec["video_path"] = video_path
    if thumbnail_path:
        rec["thumbnail_path"] = thumbnail_path
    rec["built_at"] = now_iso()
    rec["build_date"] = bd_today()
    rec["state"] = "awaiting_asin_check"
    action = audit_upsert(rec, runner=runner)
    log(f"{slug}: recorded {video_id}, audit {action}")
    return rec


# ------------------------------------------------------------------ scheduling

def schedule_ready(state, force_keywords=(), open_dates=(), start_date=None,
                   dry_run=False, uploader=None, runner=gws_raw,
                   project=None, log=print):
    """Schedule gate-verified awaiting videos; trash zips after read-back.

    Returns {"scheduled": [...], "skipped": [...], "cleaned": [...]}.
    """
    if project is None:
        project = pipeline_config.get("youtube_project") or "amazon-tube-pro"
    yu = uploader or load_uploader()
    force = {k.lower() for k in force_keywords}
    ready, skipped = [], []
    for rec in state["zips"].values():
        if rec.get("state") not in ("awaiting_asin_check", "uploaded_private",
                                    "rendered"):
            continue
        forced = (rec.get("keyword") or "").lower() in force or \
            (rec.get("slug") or "").lower() in force
        if rec.get("asin_gate_verified") or forced:
            if forced and not rec.get("asin_gate_verified"):
                rec["gate_forced"] = True
            ready.append(rec)
        else:
            skipped.append(rec)
    for rec in skipped:
        log(f"skip {rec.get('slug')}: ASIN gate not verified (stays private)")
        if not dry_run:
            audit_upsert(rec, runner=runner)
    existing = schedule_planner.existing_from_state(state)
    catalog_path = _catalog_path()
    if os.path.exists(catalog_path):
        with open(catalog_path, encoding="utf-8") as f:
            existing += schedule_planner.existing_from_catalog(json.load(f))
    videos = [{"video_id": r.get("video_id"), "keyword": r.get("keyword"),
               "slug": r.get("slug")} for r in ready]
    assignments = schedule_planner.plan(videos, existing, start_date=start_date,
                                        open_dates=open_dates)
    result = {"scheduled": [], "skipped": [r.get("slug") for r in skipped],
              "cleaned": []}
    if dry_run:
        for a in assignments:
            log(f"DRY-RUN {a['keyword']}: {a['publish_bd']} / {a['publish_et']} "
                f"({a['publish_at']})")
        result["planned"] = assignments
        return result
    by_slug = {r.get("slug"): r for r in ready}
    for a in assignments:
        rec = by_slug[a["slug"]]
        playlist = yu.playlist_for(rec.get("keyword") or "")
        if rec.get("video_id"):
            yu.schedule_existing_video(project, rec["video_id"], a["publish_at"])
            ustate = yu.load_state()
            yu.ledger_add(ustate, "videos.update")
            # Read-back with retries: videos.update propagation can
            # lag the immediate videos.list read by a few seconds.
            confirmed = None
            for _attempt in range(4):
                item = yu.video_status(project, rec["video_id"])
                yu.ledger_add(ustate, "videos.list")
                confirmed = item["status"].get("publishAt")
                if confirmed == a["publish_at"]:
                    break
                time.sleep(2)
            yu.save_state(ustate)
            if confirmed != a["publish_at"]:
                raise RuntimeError(
                    f"{rec['slug']}: publishAt read-back mismatch "
                    f"({confirmed} != {a['publish_at']})")
            if not rec.get("playlist_added"):
                pid, created = yu.get_or_create_playlist(project, playlist)
                yu.add_to_playlist(project, pid, rec["video_id"])
                ustate = yu.load_state()
                yu.ledger_add(ustate, "playlists.insert" if created else "playlists.list")
                yu.ledger_add(ustate, "playlistItems.insert")
                yu.save_state(ustate)
                rec["playlist_added"] = True
        else:
            upload_rec = yu.upload_package(
                project, rec["package_path"], rec["video_path"],
                rec.get("thumbnail_path"), schedule=a["publish_at"],
                playlist_title=playlist, wait=True, log=log)
            rec["video_id"] = upload_rec["videoId"]
            rec["playlist_added"] = True
            rec["built_at"] = rec.get("built_at") or now_iso()
            rec["build_date"] = rec.get("build_date") or bd_today()
        rec.update({"state": "scheduled", "publish_at": a["publish_at"],
                    "publish_bd": a["publish_bd"], "publish_et": a["publish_et"],
                    "playlist": playlist, "scheduled_at": now_iso()})
        audit_upsert(rec, runner=runner)
        result["scheduled"].append({"slug": rec["slug"], **a})
        log(f"scheduled {rec['slug']}: {a['publish_bd']} ({a['publish_at']})")
        # Trash the Drive zip only after the schedule read-back succeeded.
        try:
            trash_drive_zip(rec["drive_id"], runner=runner)
            rec["drive_cleaned_at"] = bd_today()
            result["cleaned"].append(rec["slug"])
            audit_upsert(rec, runner=runner)
            log(f"drive zip trashed: {rec['name']}")
        except Exception as e:  # keep scheduled; cleanup retried next run
            rec["audit_notes"] = f"drive cleanup failed: {e}"[:200]
            audit_upsert(rec, runner=runner)
            log(f"WARNING drive cleanup failed for {rec['slug']}: {e}")
    # Retry cleanup for previously scheduled entries.
    for rec in state["zips"].values():
        if rec.get("state") == "scheduled" and not rec.get("drive_cleaned_at") \
                and rec.get("drive_id"):
            try:
                trash_drive_zip(rec["drive_id"], runner=runner)
                rec["drive_cleaned_at"] = bd_today()
                rec["audit_notes"] = ""
                result["cleaned"].append(rec["slug"])
                audit_upsert(rec, runner=runner)
            except Exception as e:
                log(f"WARNING drive cleanup retry failed for {rec['slug']}: {e}")
    save_state(state)
    return result


def daily_summary(state, today=None):
    today = today or bd_today()
    built, scheduled_today, awaiting, failures = [], [], [], []
    upcoming = 0
    for rec in state["zips"].values():
        if rec.get("build_date") == today:
            built.append(rec.get("keyword") or rec.get("slug"))
        if (rec.get("scheduled_at") or "").startswith(today) or \
                (rec.get("publish_bd") or "").startswith(today):
            scheduled_today.append(
                f"{rec.get('keyword')}: {rec.get('publish_bd')} "
                f"({rec.get('publish_et')})")
        if rec.get("state") == "scheduled":
            upcoming += 1
        if rec.get("state") in ("awaiting_asin_check", "uploaded_private"):
            awaiting.append(f"{rec.get('keyword')} "
                            f"(gate: {'verified' if rec.get('asin_gate_verified') else 'pending'})")
        if rec.get("state") in ("rejected", "review"):
            failures.append(f"{rec.get('keyword') or rec.get('slug')}: {rec['state']} "
                            f"({rec.get('strong')}/5 strong)")
        if rec.get("state") == "scheduled" and not rec.get("drive_cleaned_at"):
            failures.append(f"{rec.get('keyword')}: drive zip cleanup pending")
    channel = (pipeline_config.get("channel_name") or "Channel").strip() or "Channel"
    tz_label = pipeline_config.get("primary_tz_label") or "BD"
    lines = [f"{channel} daily summary — {today} ({tz_label})",
             f"Built today: {len(built)}" + (f" ({', '.join(built)})" if built else ""),
             f"Scheduled (publish today): {len(scheduled_today)}"]
    lines += [f"  - {s}" for s in scheduled_today]
    lines.append(f"Upcoming scheduled total: {upcoming}")
    lines.append(f"Awaiting ASIN check: {len(awaiting)}")
    lines += [f"  - {s}" for s in awaiting]
    lines.append(f"Failures / attention: {len(failures)}")
    lines += [f"  - {s}" for s in failures]
    return "\n".join(lines)


def main(argv=None):
    import argparse
    from datetime import date as _date
    ap = argparse.ArgumentParser(description="Drive queue processor")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("intake")
    sub.add_parser("revalidate")
    sub.add_parser("summary")
    sub.add_parser("audit-sync")
    sub.add_parser("daily-summary")
    mp = sub.add_parser("make-package")
    mp.add_argument("--slug", required=True)
    mp.add_argument("--chapters", required=True,
                    help="JSON file: [[seconds, label], ...] countdown order")
    mp.add_argument("--title")
    mp.add_argument("--video")
    mp.add_argument("--thumbnail")
    ru = sub.add_parser("record-upload")
    ru.add_argument("--slug", required=True)
    ru.add_argument("--video-id", required=True)
    ru.add_argument("--title")
    ru.add_argument("--package")
    ru.add_argument("--video")
    ru.add_argument("--thumbnail")
    sc = sub.add_parser("schedule")
    sc.add_argument("--force-keyword", action="append", default=[],
                    help="schedule this keyword/slug even without gate (repeatable)")
    sc.add_argument("--open-date", action="append", default=[],
                    help="open a publish date before schedule_start_date (repeatable)")
    sc.add_argument("--date", help="first publish day YYYY-MM-DD")
    sc.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "intake":
        intake()
    elif args.cmd == "revalidate":
        revalidate()
    elif args.cmd == "summary":
        print(json.dumps(summary(load_state()), indent=1))
    elif args.cmd == "audit-sync":
        state = load_state()
        for rec in state["zips"].values():
            if rec.get("video_id"):
                print(rec["slug"], audit_upsert(rec))
        save_state(state)
    elif args.cmd == "daily-summary":
        print(daily_summary(load_state()))
    elif args.cmd == "make-package":
        state = load_state()
        with open(args.chapters, encoding="utf-8") as f:
            raw = json.load(f)
        chapters = [(c[0], c[1]) if isinstance(c, list) else (c["seconds"], c["label"])
                    for c in raw]
        make_package(state, args.slug, chapters, title=args.title,
                     video_file=args.video, thumbnail_file=args.thumbnail)
        save_state(state)
    elif args.cmd == "record-upload":
        state = load_state()
        record_upload(state, args.slug, args.video_id, title=args.title,
                      package_path=args.package, video_path=args.video,
                      thumbnail_path=args.thumbnail)
        save_state(state)
    elif args.cmd == "schedule":
        state = load_state()
        result = schedule_ready(
            state, force_keywords=args.force_keyword,
            open_dates=[_date.fromisoformat(d) for d in args.open_date],
            start_date=_date.fromisoformat(args.date) if args.date else None,
            dry_run=args.dry_run)
        print(json.dumps(result, indent=1))
        if not args.dry_run:
            print(daily_summary(state))
    return 0


if __name__ == "__main__":
    sys.exit(main())
