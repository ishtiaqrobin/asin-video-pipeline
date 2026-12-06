"""Mock-API tests for youtube_uploader (stdlib only). Run: python3 test_uploader.py"""
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import youtube_uploader as yu

FAILURES = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f" {extra}" if extra and not cond else ""))
    if not cond:
        FAILURES.append(name)


class MockState:
    def __init__(self):
        self.session_ranges = []
        self.init_body = None
        self.update_body = None
        self.thumb_bytes = 0
        self.playlist_items = []
        self.token_calls = []
        self.invalid_grant = False


STATE = MockState()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj, headers=None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b""
        if self.path.startswith("/token"):
            STATE.token_calls.append(raw.decode())
            if STATE.invalid_grant:
                return self._json(400, {"error": "invalid_grant"})
            return self._json(200, {"access_token": "AT-1", "refresh_token": "RT-1",
                                    "expires_in": 3600, "token_type": "Bearer"})
        if self.path.startswith("/upload/videos"):
            STATE.init_body = json.loads(raw.decode())
            loc = f"http://127.0.0.1:{self.server.server_port}/session"
            return self._json(200, {}, {"Location": loc})
        if self.path.startswith("/upload/thumbnails/set"):
            STATE.thumb_bytes = length
            return self._json(200, {"items": [{"default": {"url": "x"}}]})
        if self.path.startswith("/playlists"):
            return self._json(200, {"id": "PL1", "snippet": {"title": "Kitchen"}})
        if self.path.startswith("/playlistItems"):
            STATE.playlist_items.append(json.loads(raw.decode()))
            return self._json(200, {"id": "PI1"})
        return self._json(404, {"error": self.path})

    def do_PUT(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        if self.path.startswith("/videos"):
            STATE.update_body = json.loads(raw.decode())
            return self._json(200, {"id": STATE.update_body.get("id"),
                                    "status": STATE.update_body.get("status", {})})
        rng = self.headers.get("Content-Range", "")
        STATE.session_ranges.append(rng)
        total = int(rng.split("/")[1])
        end = int(rng.split("-")[1].split("/")[0])
        if end + 1 < total:
            self.send_response(308)
            self.send_header("Range", f"bytes=0-{end}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        return self._json(201, {"id": "VID123", "status": {"privacyStatus": "private"}})

    def do_GET(self):
        if self.path.startswith("/videos"):
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query)
            ids = (q.get("id") or ["VID123"])[0].split(",")
            items = []
            for vid in ids:
                status = {"privacyStatus": "private",
                          "publishAt": "2026-12-12T03:00:00Z"}
                if STATE.update_body and STATE.update_body.get("id") == vid:
                    status = STATE.update_body.get("status", status)
                items.append({"id": vid, "status": status,
                              "processingDetails": {"processingStatus": "succeeded"},
                              "snippet": {"title": "Test"}})
            return self._json(200, {"items": items})
        if self.path.startswith("/channels"):
            return self._json(200, {"items": [{
                "id": "UC1", "snippet": {"title": "Smart Picks"},
                "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}}]})
        if self.path.startswith("/playlists"):
            return self._json(200, {"items": []})
        if self.path.startswith("/playlistItems"):
            return self._json(200, {"items": [
                {"snippet": {"title": "Top 5 Churro Makers Compared",
                             "publishedAt": "2026-12-01T00:00:00Z",
                             "resourceId": {"videoId": "REL1"}}},
                {"snippet": {"title": "Best Rice Cookers 2026",
                             "publishedAt": "2026-12-02T00:00:00Z",
                             "resourceId": {"videoId": "REL2"}}}]})
        return self._json(404, {"error": self.path})


def main():
    tmp = tempfile.mkdtemp()
    yu.CRED_DIR = os.path.join(tmp, "credentials")
    yu.STATE_PATH = os.path.join(tmp, "state.json")
    yu.CATALOG_PATH = os.path.join(tmp, "catalog.json")
    yu.CHUNK = 1024
    os.makedirs(yu.CRED_DIR)
    with open(os.path.join(yu.CRED_DIR, "testproj.json"), "w") as f:
        json.dump({"installed": {"client_id": "CID", "client_secret": "SECRET"}}, f)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yu.TOKEN_URL = f"http://127.0.0.1:{port}/token"
    yu.API = f"http://127.0.0.1:{port}"
    yu.UPLOAD_API = f"http://127.0.0.1:{port}/upload"

    # validate_package
    bad = {"title": "x" * 101, "description": "", "tags": []}
    check("validate: long title flagged", any("title" in p for p in yu.validate_package(bad)))
    bad2 = {"title": "ok", "publish_at": "2026-12-12T03:00:00Z", "privacy": "public"}
    check("validate: publish_at needs private", len(yu.validate_package(bad2)) == 1)
    good = {"title": "Top 5 Churro Makers", "description": "d", "tags": ["churro maker"]}
    check("validate: good package clean", yu.validate_package(good) == [])

    # build_video_body schedule
    body = yu.build_video_body({**good, "publish_at": "2026-12-12T03:00:00Z", "privacy": "private"})
    check("body: publishAt set", body["status"].get("publishAt") == "2026-12-12T03:00:00Z")
    check("body: madeForKids false", body["status"]["selfDeclaredMadeForKids"] is False)

    # exchange code stores token
    tok = yu.exchange_code("testproj", "CODE1", "http://127.0.0.1:8765/", "verifier")
    check("exchange: token saved", os.path.exists(yu.token_path("testproj")) and tok["refresh_token"] == "RT-1")
    check("exchange: pkce verifier sent", "code_verifier=verifier" in STATE.token_calls[-1])

    # resumable upload with 308 resume (3000 bytes, chunk 1024 -> 3 PUTs)
    video = os.path.join(tmp, "v.mp4")
    with open(video, "wb") as f:
        f.write(b"x" * 3000)
    result = yu.resumable_upload("testproj", video, good)
    check("upload: final id", result.get("id") == "VID123")
    check("upload: 3 chunks", len(STATE.session_ranges) == 3, str(STATE.session_ranges))
    check("upload: init title", STATE.init_body["snippet"]["title"] == "Top 5 Churro Makers")

    # thumbnail
    thumb = os.path.join(tmp, "t.jpg")
    with open(thumb, "wb") as f:
        f.write(b"JPEGDATA")
    yu.set_thumbnail("testproj", "VID123", thumb)
    check("thumbnail: bytes sent", STATE.thumb_bytes == 8)

    # full package upload with schedule + playlist + wait
    pkg_path = os.path.join(tmp, "youtube.json")
    with open(pkg_path, "w") as f:
        json.dump({**good, "keyword": "Churro Maker"}, f)
    rec = yu.upload_package("testproj", pkg_path, video, thumb,
                            schedule="2026-12-12T03:00:00Z", playlist_title="Kitchen",
                            wait=True, log=lambda *a: None)
    check("package: videoId", rec["videoId"] == "VID123")
    check("package: processing succeeded", rec.get("processing") == "succeeded")
    check("package: publishAt confirmed", rec.get("publish_at_confirmed") == "2026-12-12T03:00:00Z")
    check("package: playlist added", len(STATE.playlist_items) == 1)
    state = yu.load_state()
    day = yu._pacific_day()
    check("quota: 1 upload counted", state["quota"][day]["uploads"] == 1)
    check("quota: bucket units (thumb 50 + playlist 50 + item 50)",
          state["quota"][day]["units"] == 150, str(state["quota"][day]))

    # quota bucket model
    st = {"uploads": [], "quota": {}}
    yu.ledger_add(st, "videos.insert", 3)
    yu.ledger_add(st, "thumbnails.set", 2)
    yu.ledger_add(st, "search.list", 5)
    q = st["quota"][day]
    check("buckets: uploads separate", q["uploads"] == 3 and q["units"] == 100)
    check("buckets: search separate", q["search"] == 5)
    yu.ledger_add(st, "videos.insert", 77)  # 80/100 -> warning threshold
    qs = yu.quota_status(st)
    check("buckets: 80% warning", any("uploads" in w for w in qs["warnings"]))

    # schedule existing video (videos.update)
    yu.schedule_existing_video("testproj", "VID123", "2026-12-13T11:42:00Z")
    check("schedule-existing: publishAt sent",
          STATE.update_body["status"]["publishAt"] == "2026-12-13T11:42:00Z")
    item = yu.video_status("testproj", "VID123")
    check("schedule-existing: read-back", item["status"]["publishAt"] == "2026-12-13T11:42:00Z")

    # catalog + related
    cat = yu.fetch_catalog("testproj")
    check("catalog: 2 videos", len(cat["videos"]) == 2)
    check("catalog: privacy enriched",
          all(v.get("privacyStatus") == "private" for v in cat["videos"]))
    rel = yu.suggest_related(cat, {"keyword": "Churro Maker", "title": "Top 5 Churro Makers", "products": []})
    check("related: private catalog excluded (known)", rel == [])

    # related v2 on a synthetic public catalog
    pub_cat = {"videos": [
        {"videoId": "SELF1", "title": "Top 5 Churro Makers 2026", "publishedAt": "2026-12-01T00:00:00Z", "privacyStatus": "public"},
        {"videoId": "SAME1", "title": "Best Churro Maker Kits Compared", "publishedAt": "2026-12-02T00:00:00Z", "privacyStatus": "public"},
        {"videoId": "BAKE1", "title": "Top 5 Cake Levelers 2026", "publishedAt": "2026-12-01T00:00:00Z", "privacyStatus": "public"},
        {"videoId": "BAKE2", "title": "Best Pie Weights for Baking", "publishedAt": "2026-12-03T00:00:00Z", "privacyStatus": "public"},
        {"videoId": "COOK1", "title": "Top 5 Cast Iron Skillets 2026", "publishedAt": "2026-12-01T00:00:00Z", "privacyStatus": "public"},
        {"videoId": "TAB1", "title": "Top 5 Dinnerware Sets 2026", "publishedAt": "2026-12-01T00:00:00Z", "privacyStatus": "public"},
        {"videoId": "TAB2", "title": "Best Cereal Bowl Sets 2026", "publishedAt": "2026-12-01T00:00:00Z", "privacyStatus": "public"},
        {"videoId": "TAB3", "title": "Churro Serving Platter Ideas", "publishedAt": "2026-12-01T00:00:00Z", "privacyStatus": "public"},
        {"videoId": "PRIV1", "title": "Top 5 Piping Tips 2026", "publishedAt": "2026-12-01T00:00:00Z", "privacyStatus": "private"},
    ]}
    rel2 = yu.suggest_related(pub_cat, {"keyword": "Churro Maker",
                                        "title": "Top 5 Churro Makers 2026",
                                        "video_id": "SELF1", "products": []})
    ids = [r["videoId"] for r in rel2]
    check("related v2: self excluded", "SELF1" not in ids)
    check("related v2: same-keyword excluded", "SAME1" not in ids)
    check("related v2: private excluded", "PRIV1" not in ids)
    check("related v2: same cluster first", ids[:2] == ["BAKE2", "BAKE1"] or set(ids[:2]) == {"BAKE1", "BAKE2"}, str(ids))
    check("related v2: adjacent before far", ids.index("COOK1") < ids.index("TAB3"))
    check("related v2: far no-overlap excluded", "TAB1" not in ids and "TAB2" not in ids)
    check("related v2: reasons present", all(r.get("reason") for r in rel2))
    # diversity cap: 3 cake-leveler variants (same sub-cluster) -> max 2
    div_cat = {"videos": [
        {"videoId": "LV1", "title": "Adjustable Cake Leveler Picks", "publishedAt": "2026-12-01T00:00:00Z", "privacyStatus": "public"},
        {"videoId": "LV2", "title": "Stainless Cake Leveler Guide", "publishedAt": "2026-12-02T00:00:00Z", "privacyStatus": "public"},
        {"videoId": "LV3", "title": "Wire Cake Leveler Review", "publishedAt": "2026-12-03T00:00:00Z", "privacyStatus": "public"},
        {"videoId": "PW1", "title": "Ceramic Pie Weights", "publishedAt": "2026-12-01T00:00:00Z", "privacyStatus": "public"},
    ]}
    rel3 = yu.suggest_related(div_cat, {"keyword": "Cake Turntable",
                                        "title": "Top 5 Cake Turntables", "products": []})
    lv = [r for r in rel3 if r["videoId"].startswith("LV")]
    check("related v2: diversity cap 2 per sub-cluster", len(lv) == 2, str([r["videoId"] for r in rel3]))
    check("cluster: churro->baking-tools", yu.cluster_for("Churro Maker") == "baking-tools")
    check("cluster: cereal bowl->tableware", yu.cluster_for("Cereal Bowl Set") == "tableware-dining")
    check("cluster: cast iron griddle->grilling", yu.cluster_for("Cast Iron Griddle") == "grilling-outdoor")
    check("playlist: baking", yu.playlist_for("Churro Maker") == "Baking Essentials")

    # invalid_grant deletes token
    STATE.invalid_grant = True
    try:
        yu.refresh_token("testproj")
        check("invalid_grant: raises", False)
    except yu.UploaderError:
        check("invalid_grant: token deleted", not os.path.exists(yu.token_path("testproj")))

    server.shutdown()
    print(f"\n{len(FAILURES)} failures" if FAILURES else "\nALL TESTS PASSED")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
