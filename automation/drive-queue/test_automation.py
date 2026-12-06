"""Tests for full-automation pieces: description builder, schedule planner,
audit wiring, schedule flow, daily summary. Run: python3 test_automation.py
No live Sheets/Drive/YouTube calls — fake CLI runner + fake uploader."""
import json
import os
import sys
import tempfile
from datetime import date, datetime, timezone

# Point the pipeline config at a throwaway file carrying a test audit
# sheet ID (the shipped default is intentionally empty). All other
# values fall back to the reference-channel defaults the fixtures use.
_cfg_fd, _cfg_path = tempfile.mkstemp(prefix="asin-pipeline-test-",
                                      suffix=".json")
with os.fdopen(_cfg_fd, "w", encoding="utf-8") as _f:
    json.dump({"audit_sheet_id": "TEST_AUDIT_SHEET_ID"}, _f)
os.environ["ASIN_PIPELINE_CONFIG"] = _cfg_path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import description_builder as db
import queue_processor as qp
import schedule_planner as sp

FAILURES = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f" {extra}" if extra and not cond else ""))
    if not cond:
        FAILURES.append(name)


PRODUCTS = [
    {"rank": 1, "asin": "B01CEBRM1W", "title": "DOWAN 22 OZ White Ceramic Soup Bowls Set of 4",
     "about": ["Chip-resistant glaze for daily use and easy cleaning."],
     "specs": {"Capacity": "22 Fluid Ounces", "Material": "Ceramic"}},
    {"rank": 2, "asin": "B0B43YTJQ2", "title": "Corelle Vitrelle 28-Oz Soup & Cereal Bowls, Set of 6",
     "about": ["Lightweight stackable design saves cabinet space."],
     "specs": {"Capacity": "28 Fluid Ounces"}},
    {"rank": 3, "asin": "B0DHS6SLY3", "title": "12-Piece Unbreakable Wheat Straw Cereal Bowl Set, 26 Oz",
     "about": ["Made from natural wheat straw fiber, BPA free."],
     "specs": {"Material": "Wheat Straw", "Number of Items": "12"}},
    {"rank": 4, "asin": "B08BJD9FK6", "title": "KooK 24 oz White Ceramic Soup and Cereal Bowl Set of 6",
     "about": [], "specs": {}},
    {"rank": 5, "asin": "B0BWDSPBHZ", "title": "HOTEC 8-Pack 25oz Wheat Straw Cereal Bowls, Multicolor",
     "about": ["Great value at $19.99 with 4.8 stars rating from buyers."],
     "specs": {}},
]
CHAPTERS = [(0, "Intro"), (4, "#5 HOTEC Wheat Straw Bowls"), (14, "#4 KooK Ceramic Bowls"),
            (24, "#3 Wheat Straw Bowl Set"), (34, "#2 Corelle Vitrelle Bowls"),
            (44, "#1 DOWAN Ceramic Bowls"), (53, "Final Thoughts")]
RELATED = [{"title": "Top 5 Dinnerware Set 2026 | Elegant Table Settings", "videoId": "qU0xKjjogtQ"},
           {"title": "Top 5 Ceramic Cookware Sets 2026", "videoId": "NQAoF4dEhjc"}]


def test_description():
    out = db.build_description("Cereal Bowl Set", PRODUCTS, CHAPTERS, RELATED)
    d = out["description"]
    check("desc: title line", d.startswith("Cereal Bowl Set — 5 Best Picks for 2026"))
    check("desc: rank1 first", d.index("✅ 1. DOWAN") < d.index("✅ 5. HOTEC"))
    check("desc: dp link format", "👉 https://www.amazon.com/dp/B01CEBRM1W?tag=smartpicks36-20" in d)
    check("desc: website line", "🌐 For more kitchen product guides, visit: https://kitchenexpertpro.com" in d)
    check("desc: chapter intro", "0:00 Intro — Best Cereal Bowl Set 2026" in d)
    check("desc: chapter review suffix", "0:04 HOTEC Wheat Straw Bowls Review" in d)
    check("desc: chapter final", "0:53 Which Cereal Bowl Set Should You Buy?" in d)
    check("desc: chapter countdown order", d.index("0:04") < d.index("0:44"))
    check("desc: seo uses real spec", "22 Fluid Ounces" in d)
    check("desc: no price/rating leak", "$19.99" not in d and "4.8 stars" not in d)
    check("desc: related block", "📺 Related Videos You Might Like:" in d
          and "🔗 https://www.youtube.com/watch?v=qU0xKjjogtQ" in d)
    check("desc: keywords line", "Keywords: Cereal Bowl Set" in d)
    check("desc: 5 hashtags", d.count("#") >= 5 and "#CerealBowlSet" in d)
    check("desc: disclosure", "I did not personally test or use these products" in d)
    check("desc: ai disclaimer", "Product listings are AI-generated and automatically collected" in d)
    check("desc: under 5000", len(d) <= 5000, str(len(d)))
    p = out["pinned_comment"]
    check("pinned: 5 links", p.count("amazon.com/dp/") == 5 and "tag=smartpicks36-20" in p)
    check("pinned: disclosure", "did not personally test" in p)
    # char limit under stress: huge titles/specs
    big = [dict(p, title=p["title"] + " " + "Extra Long Product Title Words " * 30,
                about=["word " * 200]) for p in PRODUCTS]
    out2 = db.build_description("Cereal Bowl Set", big, CHAPTERS, RELATED * 3)
    check("desc: stress under 5000", len(out2["description"]) <= 5000, str(len(out2["description"])))


def test_planner():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    vids = [{"video_id": f"VID{i}", "keyword": f"Kw {i}", "slug": f"kw-{i}"} for i in range(3)]
    plan = sp.plan(vids, start_date=date(2026, 12, 13), now=now)
    check("plan: 3 placed", len(plan) == 3)
    check("plan: first slot 17:30 BD +-12",
          plan[0]["publish_bd"].startswith("2026-12-13 17:") or
          plan[0]["publish_bd"].startswith("2026-12-13 18:"))
    check("plan: utc format", plan[0]["publish_at"].endswith("Z") and "T" in plan[0]["publish_at"])
    check("plan: et display", "EST" in plan[0]["publish_et"])
    # jitter bounds + determinism
    j1 = sp.jitter_minutes("VID0")
    check("plan: jitter in bounds", -12 <= j1 <= 12 and j1 == sp.jitter_minutes("VID0"))
    slots = sp.slot_datetimes(date(2026, 12, 13))
    gaps = [(slots[i + 1] - slots[i]).total_seconds() / 60 for i in range(len(slots) - 1)]
    check("plan: jitter windows disjoint", min(gaps) >= 60)
    # 13-Dec start rule
    early = sp.plan(vids[:1], start_date=date(2026, 12, 10), now=now)
    check("plan: pre-13Dec pushed to 13th", early[0]["publish_bd"].startswith("2026-12-13"))
    opened = sp.plan(vids[:1], start_date=date(2026, 12, 10),
                     open_dates=[date(2026, 12, 10)], now=now)
    check("plan: open date honored", opened[0]["publish_bd"].startswith("2026-12-10"))
    # conflict shift: occupy first slot exactly
    first_utc = plan[0]["publish_at"]
    shifted = sp.plan(vids[:1], existing_publish_ats=[first_utc],
                      start_date=date(2026, 12, 13), now=now)
    check("plan: conflict shifts slot", shifted[0]["publish_at"] != first_utc
          and shifted[0]["publish_bd"].startswith("2026-12-13 18:"))
    # 10/day cap + rollover
    many = [{"video_id": f"V{i}", "keyword": f"K{i}", "slug": f"k{i}"} for i in range(12)]
    plan12 = sp.plan(many, start_date=date(2026, 12, 13), now=now)
    day1 = [a for a in plan12 if a["publish_bd"][:10] in ("2026-12-13", "2026-12-14")
            and a["publish_bd"] < "2026-12-14 07:00"]
    check("plan: 12 placed", len(plan12) == 12)
    check("plan: rollover to next publish day",
          plan12[10]["publish_bd"].startswith("2026-12-14 17:"))
    check("plan: day1 cap 10", len(day1) == 10, str(len(day1)))


class FakeRunner:
    """Fake gws CLI: in-memory sheet + drive trash log."""
    def __init__(self, rows=None):
        self.rows = rows or []
        self.calls = []
        self.trashed = []

    def __call__(self, args):
        self.calls.append(args)
        joined = " ".join(args)
        if "values get" in joined:
            return {"values": [list(r) for r in self.rows]}
        if "values append" in joined:
            body = json.loads(args[args.index("--json") + 1])
            self.rows.extend(body["values"])
            return {}
        if "values update" in joined:
            params = json.loads(args[args.index("--params") + 1])
            rng = params["range"]
            row_no = int(rng.split("!A")[1].split(":")[0])
            body = json.loads(args[args.index("--json") + 1])
            self.rows[row_no - 1] = body["values"][0]
            return {}
        if "files update" in joined:
            params = json.loads(args[args.index("--params") + 1])
            self.trashed.append(params["fileId"])
            return {}
        return {}


def test_audit():
    rec = {"name": "churro-maker.zip", "drive_id": "DRIVE1", "keyword": "Churro Maker",
           "video_id": "VID1", "video_title": "Top 5 Churro Makers",
           "build_date": "2026-12-05", "state": "awaiting_asin_check",
           "asin_gate_verified": False}
    row = qp.audit_row(rec)
    check("audit: 14 cells", len(row) == 14)
    check("audit: youtube link", row[5] == "https://www.youtube.com/watch?v=VID1")
    check("audit: gate pending", row[10] == "pending")
    runner = FakeRunner()
    action = qp.audit_upsert(rec, runner=runner)
    check("audit: header+append", runner.rows[0] == qp.AUDIT_COLUMNS and len(runner.rows) == 2)
    rec["state"] = "scheduled"
    rec["publish_bd"] = "2026-12-13 17:42 +06"
    action = qp.audit_upsert(rec, runner=runner)
    check("audit: update in place", action.startswith("updated") and len(runner.rows) == 2
          and runner.rows[1][11] == "scheduled")
    # match by keyword+video when drive id differs
    rec2 = dict(rec, drive_id="OTHER")
    found = qp.audit_find_row(runner.rows, "OTHER", "Churro Maker", "VID1")
    check("audit: match by keyword+video", found == 2)


class FakeUploader:
    def __init__(self):
        self.scheduled = {}
        self.playlist_adds = []
        self.state = {"uploads": [], "quota": {}}

    def schedule_existing_video(self, project, video_id, publish_at):
        self.scheduled[video_id] = publish_at
        return {}

    def video_status(self, project, video_id):
        return {"status": {"privacyStatus": "private",
                           "publishAt": self.scheduled.get(video_id)}}

    def get_or_create_playlist(self, project, title):
        return "PL1", True

    def add_to_playlist(self, project, pid, video_id):
        self.playlist_adds.append((pid, video_id))

    def playlist_for(self, text):
        return "Baking Essentials"

    def load_state(self):
        return self.state

    def save_state(self, state):
        self.state = state

    def ledger_add(self, state, op, count=1):
        return {}


def test_schedule_flow():
    runner = FakeRunner()
    yu = FakeUploader()
    state = {"zips": {
        "D1": {"name": "churro-maker.zip", "drive_id": "D1", "slug": "churro-maker",
               "keyword": "Churro Maker", "state": "awaiting_asin_check",
               "video_id": "VID1", "video_title": "Top 5 Churro Makers",
               "build_date": "2026-12-05", "asin_gate_verified": True},
        "D2": {"name": "pie-weights.zip", "drive_id": "D2", "slug": "pie-weights",
               "keyword": "Pie Weights", "state": "awaiting_asin_check",
               "video_id": "VID2", "video_title": "Top 5 Pie Weights",
               "build_date": "2026-12-05", "asin_gate_verified": False},
    }}
    orig_save = qp.save_state
    qp.save_state = lambda s: None
    try:
        dry = qp.schedule_ready(state, dry_run=True, uploader=yu, runner=runner,
                                log=lambda *a: None)
        check("sched dry: 1 planned", len(dry.get("planned", [])) == 1)
        check("sched dry: no writes", runner.calls == [] and yu.scheduled == {})
        result = qp.schedule_ready(state, uploader=yu, runner=runner,
                                   log=lambda *a: None)
    finally:
        qp.save_state = orig_save
    check("sched: 1 scheduled", len(result["scheduled"]) == 1)
    check("sched: gate blocks pie weights", result["skipped"] == ["pie-weights"]
          and state["zips"]["D2"]["state"] == "awaiting_asin_check")
    check("sched: state scheduled", state["zips"]["D1"]["state"] == "scheduled")
    check("sched: publishAt set", yu.scheduled.get("VID1") == state["zips"]["D1"]["publish_at"])
    check("sched: playlist added", yu.playlist_adds == [("PL1", "VID1")])
    check("sched: zip trashed after read-back", runner.trashed == ["D1"]
          and bool(state["zips"]["D1"].get("drive_cleaned_at")))
    audit_states = [r[11] for r in runner.rows[1:]]
    check("sched: audit rows written", "scheduled" in audit_states
          and "awaiting_asin_check" in audit_states)
    cleaned_cell = [r[12] for r in runner.rows[1:] if r[6] == "VID1"][0]
    check("sched: audit cleaned date", bool(cleaned_cell))
    # force keyword overrides gate
    runner2 = FakeRunner()
    yu2 = FakeUploader()
    qp.save_state = lambda s: None
    try:
        result2 = qp.schedule_ready(state, force_keywords=["Pie Weights"],
                                    uploader=yu2, runner=runner2, log=lambda *a: None)
    finally:
        qp.save_state = orig_save
    check("sched: force keyword schedules", len(result2["scheduled"]) == 1
          and state["zips"]["D2"].get("gate_forced") is True)


def test_daily_summary():
    today = qp.bd_today()
    state = {"zips": {
        "D1": {"slug": "a", "keyword": "Alpha", "state": "scheduled",
               "build_date": today, "publish_bd": f"{today} 17:42 +06",
               "publish_et": f"{today} 06:42 EST", "drive_cleaned_at": today},
        "D2": {"slug": "b", "keyword": "Beta", "state": "awaiting_asin_check",
               "asin_gate_verified": False},
        "D3": {"slug": "c", "keyword": "Gamma", "state": "rejected", "strong": 1},
    }}
    text = qp.daily_summary(state)
    check("summary: built count", "Built today: 1" in text)
    check("summary: scheduled listed", "Alpha" in text and "17:42" in text)
    check("summary: awaiting listed", "Beta" in text and "pending" in text)
    check("summary: failure listed", "Gamma" in text and "rejected" in text)


def main():
    test_description()
    test_planner()
    test_audit()
    test_schedule_flow()
    test_daily_summary()
    print(f"\n{len(FAILURES)} failures" if FAILURES else "\nALL TESTS PASSED")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
