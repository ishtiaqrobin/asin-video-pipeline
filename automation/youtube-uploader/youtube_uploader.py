"""YouTube uploader for the ASIN video pipeline (stdlib only).

OAuth 2.0 (PKCE) + resumable upload + thumbnail + playlist + schedule +
processing read-back, driven by a youtube.json package.

Credentials live in ./credentials/ (gitignored, never committed):
  <project>.json        OAuth Desktop client JSON from Cloud Console
  <project>.token.json  saved refresh/access token after Connect

Channel-specific values (subcategory clusters, playlist names, default
category, default Cloud project) come from automation/config.json via
automation/config.py; see docs/SETUP-AUTOMATION.md.
"""
import base64
import hashlib
import importlib.util
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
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
    raise ImportError("automation/config.py not found next to youtube_uploader.py")


pipeline_config = _load_pipeline_config()

BASE = os.path.dirname(os.path.abspath(__file__))
CRED_DIR = os.path.join(BASE, "credentials")
STATE_PATH = os.path.join(BASE, "uploader_state.json")
CATALOG_PATH = os.path.join(BASE, "catalog.json")

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube",
]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_API = "https://www.googleapis.com/upload/youtube/v3"
CHUNK = 8 * 1024 * 1024
# 2026 quota model: videos.insert bills 1 unit against its own bucket of
# 100 uploads/day; search.list has its own 100/day bucket; everything
# else shares 10,000 units/day. Buckets reset at Pacific midnight.
UPLOAD_BUCKET = 100
UNIT_BUCKET = 10000
SEARCH_BUCKET = 100
COSTS = {"thumbnails.set": 50, "videos.list": 1,
         "channels.list": 1, "playlists.list": 1, "playlists.insert": 50,
         "playlistItems.list": 1, "playlistItems.insert": 50,
         "videos.update": 50}


class UploaderError(Exception):
    pass


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pacific_day():
    # Quota resets at Pacific midnight; approximate with UTC-8 date.
    from datetime import timedelta
    return (datetime.now(timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%d")


def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {"uploads": [], "quota": {}}


def save_state(state):
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)


def ledger_add(state, op, count=1):
    day = _pacific_day()
    q = state.setdefault("quota", {}).setdefault(
        day, {"units": 0, "uploads": 0, "search": 0})
    q.setdefault("search", 0)
    if op == "videos.insert":
        q["uploads"] += count
    elif op == "search.list":
        q["search"] += count
    else:
        q["units"] += COSTS.get(op, 1) * count
    return q


def quota_status(state, day=None):
    """Bucket usage + warnings (warn at >=80% of any bucket)."""
    day = day or _pacific_day()
    q = state.get("quota", {}).get(day, {"units": 0, "uploads": 0, "search": 0})
    buckets = {"uploads": (q.get("uploads", 0), UPLOAD_BUCKET),
               "units": (q.get("units", 0), UNIT_BUCKET),
               "search": (q.get("search", 0), SEARCH_BUCKET)}
    warnings = [f"{name} bucket at {used}/{cap} ({used * 100 // cap}%)"
                for name, (used, cap) in buckets.items() if used >= cap * 0.8]
    return {"day": day, "buckets": buckets, "warnings": warnings}


def list_projects():
    if not os.path.isdir(CRED_DIR):
        return []
    return sorted(f[:-5] for f in os.listdir(CRED_DIR)
                  if f.endswith(".json") and not f.endswith(".token.json"))


def load_client(project):
    path = os.path.join(CRED_DIR, project + ".json")
    if not os.path.exists(path):
        raise UploaderError(f"client JSON not found: {path}")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    cfg = data.get("installed") or data.get("web") or data
    return cfg["client_id"], cfg["client_secret"]


def token_path(project):
    return os.path.join(CRED_DIR, project + ".token.json")


def save_token(project, tok):
    os.makedirs(CRED_DIR, exist_ok=True)
    path = token_path(project)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(tok, f)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def load_token(project):
    path = token_path(project)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _post_form(url, fields):
    body = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        raise UploaderError(f"token endpoint {e.code}: {detail[:400]}")


def make_pkce():
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return verifier, challenge


def build_auth_url(client_id, redirect_uri, challenge):
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


def exchange_code(project, code, redirect_uri, verifier):
    client_id, client_secret = load_client(project)
    tok = _post_form(TOKEN_URL, {
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": verifier,
    })
    tok["obtained_at"] = _now_iso()
    save_token(project, tok)
    return tok


def refresh_token(project):
    tok = load_token(project)
    if not tok or not tok.get("refresh_token"):
        raise UploaderError(f"{project}: not connected (no refresh token). Run connect first.")
    client_id, client_secret = load_client(project)
    try:
        new = _post_form(TOKEN_URL, {
            "refresh_token": tok["refresh_token"],
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "refresh_token",
        })
    except UploaderError as e:
        if "invalid_grant" in str(e):
            os.remove(token_path(project))
            raise UploaderError(f"{project}: refresh token expired/revoked (invalid_grant). Run connect again.")
        raise
    tok["access_token"] = new["access_token"]
    tok["expires_in"] = new.get("expires_in", 3600)
    tok["obtained_at"] = _now_iso()
    save_token(project, tok)
    return tok["access_token"]


def access_token(project):
    tok = load_token(project)
    if not tok:
        raise UploaderError(f"{project}: not connected. Run connect first.")
    obtained = tok.get("obtained_at", "")
    try:
        age = (datetime.now(timezone.utc) -
               datetime.strptime(obtained, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).total_seconds()
    except (ValueError, TypeError):
        age = 10 ** 9
    if age > tok.get("expires_in", 3600) - 120:
        return refresh_token(project)
    return tok["access_token"]


def api_request(project, method, path, params=None, body=None, content_type="application/json",
                upload=False, extra_headers=None, raw_body=False):
    token = access_token(project)
    base = UPLOAD_API if upload else API
    url = base + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = None
    headers = {"Authorization": f"Bearer {token}"}
    if body is not None:
        data = body if raw_body else json.dumps(body).encode()
        headers["Content-Type"] = content_type
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
            return r.status, dict(r.headers), (json.loads(raw.decode()) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = {"raw": raw[:500]}
        return e.code, dict(e.headers), parsed


def api_ok(project, method, path, **kw):
    status, headers, data = api_request(project, method, path, **kw)
    if status >= 400:
        raise UploaderError(f"{method} {path} -> {status}: {json.dumps(data)[:500]}")
    return data


def validate_package(pkg):
    problems = []
    title = pkg.get("title", "")
    if not title:
        problems.append("title missing")
    if len(title) > 100:
        problems.append(f"title {len(title)} chars > 100")
    desc = pkg.get("description", "")
    if len(desc) > 5000:
        problems.append(f"description {len(desc)} chars > 5000")
    tags = pkg.get("tags", [])
    tag_chars = sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)
    if tag_chars > 500:
        problems.append(f"tags total {tag_chars} chars > 500")
    if pkg.get("publish_at") and pkg.get("privacy", "private") != "private":
        problems.append("publish_at requires privacy=private")
    return problems


def build_video_body(pkg):
    snippet = {
        "title": pkg["title"],
        "description": pkg.get("description", ""),
        "tags": pkg.get("tags", []),
        "categoryId": str(pkg.get("category_id")
                          or pipeline_config.get("category_id") or 26),
    }
    if pkg.get("language"):
        snippet["defaultLanguage"] = pkg["language"]
        snippet["defaultAudioLanguage"] = pkg["language"]
    status = {
        "privacyStatus": pkg.get("privacy", "private"),
        "selfDeclaredMadeForKids": bool(pkg.get("made_for_kids", False)),
        "embeddable": True,
    }
    if pkg.get("publish_at"):
        status["publishAt"] = pkg["publish_at"]
    return {"snippet": snippet, "status": status}


def resumable_upload(project, video_path, pkg, progress=None):
    body = build_video_body(pkg)
    size = os.path.getsize(video_path)
    status, headers, data = api_request(
        project, "POST", "/videos",
        params={"uploadType": "resumable", "part": "snippet,status"},
        body=body, upload=True,
        extra_headers={"X-Upload-Content-Length": str(size),
                       "X-Upload-Content-Type": "video/mp4"})
    if status != 200 or "Location" not in headers:
        raise UploaderError(f"resumable init failed {status}: {json.dumps(data)[:400]}")
    session_url = headers["Location"]
    sent = 0
    with open(video_path, "rb") as f:
        while sent < size:
            chunk = f.read(CHUNK)
            end = sent + len(chunk) - 1
            req = urllib.request.Request(
                session_url, data=chunk, method="PUT",
                headers={"Content-Length": str(len(chunk)),
                         "Content-Range": f"bytes {sent}-{end}/{size}"})
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    code = r.status
                    raw = r.read()
            except urllib.error.HTTPError as e:
                code = e.code
                raw = e.read()
                if code == 308:
                    rng = e.headers.get("Range", "")
                    sent = int(rng.split("-")[-1]) + 1 if "-" in rng else sent + len(chunk)
                    f.seek(sent)
                    if progress:
                        progress(sent, size)
                    continue
                raise UploaderError(f"chunk PUT failed {code}: {raw.decode(errors='replace')[:400]}")
            sent = end + 1
            if progress:
                progress(sent, size)
            if code in (200, 201):
                return json.loads(raw.decode())
    raise UploaderError("upload ended without final response")


def set_thumbnail(project, video_id, thumb_path):
    with open(thumb_path, "rb") as f:
        data = f.read()
    ctype = "image/png" if thumb_path.lower().endswith(".png") else "image/jpeg"
    status, headers, resp = api_request(
        project, "POST", "/thumbnails/set",
        params={"videoId": video_id}, body=data, content_type=ctype,
        upload=True, raw_body=True)
    if status >= 400:
        raise UploaderError(f"thumbnails.set -> {status}: {json.dumps(resp)[:400]}")
    return resp


def get_or_create_playlist(project, title):
    data = api_ok(project, "GET", "/playlists",
                  params={"part": "snippet", "mine": "true", "maxResults": 50})
    for item in data.get("items", []):
        if item["snippet"]["title"] == title:
            return item["id"], False
    created = api_ok(project, "POST", "/playlists", params={"part": "snippet,status"},
                     body={"snippet": {"title": title}, "status": {"privacyStatus": "public"}})
    return created["id"], True


def add_to_playlist(project, playlist_id, video_id):
    return api_ok(project, "POST", "/playlistItems", params={"part": "snippet"},
                  body={"snippet": {"playlistId": playlist_id,
                                    "resourceId": {"kind": "youtube#video", "videoId": video_id}}})


def video_status(project, video_id):
    data = api_ok(project, "GET", "/videos",
                  params={"part": "status,processingDetails,snippet", "id": video_id})
    items = data.get("items", [])
    if not items:
        raise UploaderError(f"video {video_id} not found")
    return items[0]


def wait_processed(project, video_id, timeout_s=1800, poll_s=20, log=print):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        item = video_status(project, video_id)
        proc = item.get("processingDetails", {}).get("processingStatus", "unknown")
        log(f"processing: {proc} | privacy: {item['status'].get('privacyStatus')}")
        if proc == "succeeded":
            return item
        if proc in ("failed", "terminated"):
            raise UploaderError(f"processing {proc}: {json.dumps(item.get('processingDetails'))[:400]}")
        time.sleep(poll_s)
    raise UploaderError("processing timeout")


def schedule_existing_video(project, video_id, publish_at):
    """Set publishAt on an already-uploaded private video (videos.update)."""
    body = {"id": video_id,
            "status": {"privacyStatus": "private", "publishAt": publish_at,
                       "selfDeclaredMadeForKids": False}}
    return api_ok(project, "PUT", "/videos", params={"part": "status"}, body=body)


def fetch_catalog(project, state=None):
    ch = api_ok(project, "GET", "/channels",
                params={"part": "contentDetails,snippet,statistics", "mine": "true"})
    items = ch.get("items", [])
    if not items:
        raise UploaderError("no channel found for this account")
    channel = items[0]
    uploads_id = channel["contentDetails"]["relatedPlaylists"]["uploads"]
    videos = []
    page = None
    while True:
        params = {"part": "snippet", "playlistId": uploads_id, "maxResults": 50}
        if page:
            params["pageToken"] = page
        data = api_ok(project, "GET", "/playlistItems", params=params)
        for it in data.get("items", []):
            sn = it["snippet"]
            videos.append({"videoId": sn["resourceId"]["videoId"],
                           "title": sn["title"],
                           "publishedAt": sn.get("publishedAt", "")})
        page = data.get("nextPageToken")
        if not page:
            break
    # Enrich with privacy/publishAt so the related picker and the schedule
    # planner can exclude private/scheduled videos and avoid conflicts.
    by_id = {v["videoId"]: v for v in videos}
    ids = list(by_id)
    for i in range(0, len(ids), 50):
        batch = ids[i:i + 50]
        data = api_ok(project, "GET", "/videos",
                      params={"part": "status", "id": ",".join(batch)})
        if state is not None:
            ledger_add(state, "videos.list")
        for item in data.get("items", []):
            rec = by_id.get(item.get("id"))
            if rec is None:
                continue
            st = item.get("status", {})
            rec["privacyStatus"] = st.get("privacyStatus")
            if st.get("publishAt"):
                rec["publishAt"] = st["publishAt"]
    catalog = {"channelId": channel["id"],
               "channelTitle": channel["snippet"]["title"],
               "fetched_at": _now_iso(), "videos": videos}
    with open(CATALOG_PATH, "w", encoding="utf-8") as f:
        json.dump(catalog, f, indent=1)
    return catalog


GENERIC_TOKENS = {"the", "a", "an", "and", "for", "with", "top", "best",
                  "review", "reviews", "compared", "amazon", "2026", "2025",
                  "pick", "picks", "tested", "ranked", "worth", "money",
                  "actually", "work", "works", "working", "your", "you",
                  "that", "this", "on", "of", "to", "in", "vs", "5", "10",
                  "ultimate", "guide", "buy", "buying", "every", "home",
                  "kitchen", "new", "pro", "plus", "set", "sets"}


def _stem(w):
    w = w.lower()
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    return w


def _tokens(text):
    words = "".join(c.lower() if c.isalnum() else " " for c in text).split()
    return {_stem(w) for w in words if _stem(w) not in GENERIC_TOKENS and len(w) > 2}


def _head_token(text):
    """Last distinctive token in title order (the product-type noun)."""
    words = "".join(c.lower() if c.isalnum() else " " for c in text).split()
    toks = [_stem(w) for w in words if _stem(w) not in GENERIC_TOKENS and len(w) > 2]
    return toks[-1] if toks else ""


# Subcategory clusters: phrase rules first, then single-token rules.
# The tables live in automation/config.py DEFAULTS (clusters,
# adjacent_clusters, playlists) so another niche can retune them in
# config.json without code changes.

def _clusters():
    return [(name, list(rules))
            for name, rules in (pipeline_config.get("clusters") or [])]


def _adjacent():
    return {k: set(v) for k, v in
            (pipeline_config.get("adjacent_clusters") or {}).items()}


def _playlists():
    return dict(pipeline_config.get("playlists") or {})


CLUSTERS = _clusters()
ADJACENT = _adjacent()
PLAYLISTS = _playlists()


def cluster_for(text):
    """Map a keyword/title to a subcategory cluster by token rules."""
    low = " " + "".join(c.lower() if c.isalnum() else " " for c in text) + " "
    low = " ".join(low.split())
    padded = f" {low} "
    for cluster, rules in _clusters():
        for rule in rules:
            if " " in rule:
                if rule in low:
                    return cluster
            elif f" {rule} " in padded or f" {rule}s " in padded:
                return cluster
    return pipeline_config.get("default_cluster") or "kitchen-gadgets"


def playlist_for(text):
    playlists = _playlists()
    cluster = cluster_for(text)
    if cluster in playlists:
        return playlists[cluster]
    default = pipeline_config.get("default_cluster") or "kitchen-gadgets"
    return playlists.get(default, "Uploads")


def _keyword_core(text):
    return frozenset(_tokens(text))


def _ordered_tokens(text):
    words = "".join(c.lower() if c.isalnum() else " " for c in text).split()
    return [_stem(w) for w in words if _stem(w) not in GENERIC_TOKENS and len(w) > 2]


def _same_keyword(keyword, title):
    """True when the title is another take on the same keyword: equal
    distinctive-token core, or the keyword's token sequence appears
    contiguously in the title (e.g. 'Churro Maker Kits')."""
    kw_seq = _ordered_tokens(keyword)
    title_seq = _ordered_tokens(title)
    if not kw_seq or not title_seq:
        return False
    if set(kw_seq) == set(title_seq):
        return True
    if len(kw_seq) >= 2:
        n = len(kw_seq)
        return any(title_seq[i:i + n] == kw_seq for i in range(len(title_seq) - n + 1))
    return False


def suggest_related(catalog, pkg, limit=5):
    """Related picker v2: distinctive-token scoring + cluster tiers.

    Same cluster first, then adjacent clusters; self and same-keyword
    videos excluded; one entry per keyword core; max 2 per sub-cluster
    (cluster + head token); known private/unlisted videos excluded.
    Returns [{videoId, title, url, score, reason}].
    """
    keyword = pkg.get("keyword", "")
    want = _tokens(keyword + " " + pkg.get("title", ""))
    for p in pkg.get("products", []):
        want |= _tokens(p.get("name", ""))
    kw_core = _keyword_core(keyword)
    kw_phrase = " ".join(keyword.lower().split())
    my_cluster = cluster_for(keyword + " " + pkg.get("title", ""))
    adjacent = _adjacent().get(my_cluster, set())
    self_id = pkg.get("video_id") or pkg.get("videoId")

    candidates = []
    for v in catalog.get("videos", []):
        if self_id and v.get("videoId") == self_id:
            continue
        privacy = v.get("privacyStatus")
        if privacy in ("private", "unlisted"):
            continue
        title_tokens = _tokens(v["title"])
        if _same_keyword(keyword, v["title"]):
            continue  # same keyword product type (another take on it)
        overlap = want & title_tokens
        cluster = cluster_for(v["title"])
        if cluster == my_cluster:
            tier, bonus = 0, 4
        elif cluster in adjacent:
            tier, bonus = 1, 2
        else:
            tier, bonus = 2, 0
        if not overlap and tier == 2:
            continue
        score = 3 * len(overlap) + bonus
        if kw_phrase and kw_phrase in v["title"].lower():
            score += 5
        head = _head_token(v["title"])
        reason_bits = [f"cluster {cluster}" + (" (same)" if tier == 0 else
                                               " (adjacent)" if tier == 1 else "")]
        if overlap:
            reason_bits.append("tokens: " + ", ".join(sorted(overlap)))
        candidates.append({
            "videoId": v["videoId"], "title": v["title"],
            "url": f"https://www.youtube.com/watch?v={v['videoId']}",
            "score": score, "reason": "; ".join(reason_bits),
            "_tier": tier, "_core": frozenset(title_tokens),
            "_sub": (cluster, head), "_published": v.get("publishedAt", ""),
        })
    candidates.sort(key=lambda c: c["_published"], reverse=True)
    candidates.sort(key=lambda c: (c["_tier"], -c["score"]))

    picked, seen_cores, sub_counts = [], set(), {}
    for c in candidates:
        if len(picked) >= limit:
            break
        if c["_core"] in seen_cores:
            continue
        if sub_counts.get(c["_sub"], 0) >= 2:
            continue
        seen_cores.add(c["_core"])
        sub_counts[c["_sub"]] = sub_counts.get(c["_sub"], 0) + 1
        picked.append({k: c[k] for k in ("videoId", "title", "url", "score", "reason")})
    return picked


def upload_package(project, pkg_path, video_path, thumb_path=None, schedule=None,
                   playlist_title=None, wait=True, log=print):
    with open(pkg_path, encoding="utf-8") as f:
        pkg = json.load(f)
    pkg_dir = os.path.dirname(os.path.abspath(pkg_path))
    if not pkg.get("description") and pkg.get("description_file"):
        with open(os.path.join(pkg_dir, pkg["description_file"]), encoding="utf-8") as f:
            pkg["description"] = f.read()
    if schedule:
        pkg["publish_at"] = schedule
        pkg["privacy"] = "private"
    problems = validate_package(pkg)
    if problems:
        raise UploaderError("package invalid: " + "; ".join(problems))
    state = load_state()
    ledger_add(state, "videos.insert")
    qs = quota_status(state)
    log(f"quota today: uploads {qs['buckets']['uploads'][0]}/{UPLOAD_BUCKET}, "
        f"units {qs['buckets']['units'][0]}/{UNIT_BUCKET}")
    for w in qs["warnings"]:
        log(f"QUOTA WARNING: {w}")

    def prog(sent, size):
        log(f"upload {sent * 100 // size}% ({sent}/{size})")

    result = resumable_upload(project, video_path, pkg, progress=prog)
    video_id = result["id"]
    log(f"uploaded: {video_id}")
    record = {"videoId": video_id, "title": pkg["title"], "keyword": pkg.get("keyword"),
              "uploaded_at": _now_iso(), "publish_at": pkg.get("publish_at"),
              "privacy": pkg.get("privacy", "private"), "source_zip": pkg.get("source_zip_name")}
    if thumb_path:
        set_thumbnail(project, video_id, thumb_path)
        ledger_add(state, "thumbnails.set")
        record["thumbnail"] = "set"
        log("thumbnail set")
    if playlist_title:
        pid, created = get_or_create_playlist(project, playlist_title)
        ledger_add(state, "playlists.insert" if created else "playlists.list")
        add_to_playlist(project, pid, video_id)
        ledger_add(state, "playlistItems.insert")
        record["playlist"] = playlist_title
        log(f"added to playlist {playlist_title}")
    if wait:
        item = wait_processed(project, video_id, log=log)
        record["processing"] = item["processingDetails"]["processingStatus"]
        record["privacy_confirmed"] = item["status"].get("privacyStatus")
        record["publish_at_confirmed"] = item["status"].get("publishAt")
    state["uploads"].append(record)
    save_state(state)
    return record


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="ASIN pipeline YouTube uploader")
    ap.add_argument("--project", default=None,
                    help="Cloud project name (default: config youtube_project)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("connect")
    c.add_argument("--code", help="authorization code (manual flow)")
    c.add_argument("--redirect-uri", default="http://127.0.0.1:8765/")
    c.add_argument("--verifier-file", default=os.path.join(BASE, ".pkce_verifier"))
    u = sub.add_parser("upload")
    u.add_argument("--package", required=True)
    u.add_argument("--video", required=True)
    u.add_argument("--thumbnail")
    u.add_argument("--schedule", help="RFC3339 UTC publishAt, e.g. 2026-12-12T03:00:00Z")
    u.add_argument("--playlist")
    u.add_argument("--no-wait", action="store_true")
    s = sub.add_parser("status")
    s.add_argument("video_id")
    sub.add_parser("catalog")
    r = sub.add_parser("related")
    r.add_argument("--package", required=True)
    r.add_argument("--refresh", action="store_true", help="refresh catalog first")
    sc = sub.add_parser("schedule-existing")
    sc.add_argument("video_id")
    sc.add_argument("--at", required=True, help="RFC3339 UTC publishAt")
    args = ap.parse_args(argv)
    project = args.project or pipeline_config.get("youtube_project") or "amazon-tube-pro"
    try:
        if args.cmd == "connect":
            if not args.code:
                client_id, _ = load_client(project)
                verifier, challenge = make_pkce()
                with open(args.verifier_file, "w") as f:
                    f.write(verifier)
                print("Open this URL, approve, then copy the 'code' value from the")
                print("redirect address bar and run: connect --code <CODE>\n")
                print(build_auth_url(client_id, args.redirect_uri, challenge))
            else:
                with open(args.verifier_file) as f:
                    verifier = f.read().strip()
                exchange_code(project, args.code, args.redirect_uri, verifier)
                os.remove(args.verifier_file)
                ch = api_ok(project, "GET", "/channels",
                            params={"part": "snippet", "mine": "true"})
                name = ch["items"][0]["snippet"]["title"]
                print(f"connected: channel '{name}'")
        elif args.cmd == "upload":
            rec = upload_package(project, args.package, args.video, args.thumbnail,
                                 schedule=args.schedule, playlist_title=args.playlist,
                                 wait=not args.no_wait)
            print(json.dumps(rec, indent=1))
        elif args.cmd == "status":
            print(json.dumps(video_status(project, args.video_id), indent=1))
        elif args.cmd == "catalog":
            state = load_state()
            cat = fetch_catalog(project, state=state)
            save_state(state)
            print(f"{cat['channelTitle']}: {len(cat['videos'])} videos cached")
        elif args.cmd == "related":
            if args.refresh:
                state = load_state()
                cat = fetch_catalog(project, state=state)
                save_state(state)
            else:
                with open(CATALOG_PATH, encoding="utf-8") as f:
                    cat = json.load(f)
            with open(args.package, encoding="utf-8") as f:
                pkg = json.load(f)
            print(json.dumps(suggest_related(cat, pkg), indent=1))
        elif args.cmd == "schedule-existing":
            state = load_state()
            schedule_existing_video(project, args.video_id, args.at)
            ledger_add(state, "videos.update")
            item = video_status(project, args.video_id)
            ledger_add(state, "videos.list")
            save_state(state)
            print(json.dumps({"videoId": args.video_id,
                              "privacy": item["status"].get("privacyStatus"),
                              "publishAt": item["status"].get("publishAt")}, indent=1))
    except UploaderError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
