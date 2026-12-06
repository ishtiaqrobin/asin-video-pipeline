"""Schedule planner for the ASIN video full automation (stdlib only).

Assigns ready videos to daily publish slots in the channel's primary
timezone with deterministic jitter, avoiding conflicts with
already-scheduled videos. Pure functions + a dry-run CLI; the planner
never writes to any API.

Publish-day model: a publish day D carries the configured slots
(default: D 17:30..22:30 plus D+1 00:00, 01:30, 04:30, 06:30, all
primary timezone — slots before noon belong to the next calendar
day). Cap is max_per_day per publish day; overflow rolls to the next
publish day. Automation scheduling starts on schedule_start_date;
earlier dates are used only when explicitly opened.

Timezones, slots, cap and start date come from automation/config.json
(see automation/config.py); defaults reproduce the reference channel.
"""
import hashlib
import importlib.util
import os
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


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
    raise ImportError("automation/config.py not found next to schedule_planner.py")


pipeline_config = _load_pipeline_config()

JITTER_MINUTES = 12
CONFLICT_MINUTES = 45
MIN_LEAD_MINUTES = 15


def _primary_tz():
    return ZoneInfo(pipeline_config.get("primary_timezone") or "Asia/Dhaka")


def _secondary_tz():
    return ZoneInfo(pipeline_config.get("secondary_timezone") or "America/New_York")


def _automation_start():
    raw = pipeline_config.get("schedule_start_date") or "2026-12-13"
    return date.fromisoformat(str(raw))


def _slot_times():
    out = []
    for raw in pipeline_config.get("publish_slots") or []:
        hh, mm = str(raw).split(":")
        out.append((int(hh), int(mm)))
    return out


def _max_per_day():
    return int(pipeline_config.get("max_per_day") or 10)


def jitter_minutes(seed_key):
    """Deterministic jitter in [-12, +12] minutes from a stable seed."""
    digest = hashlib.sha256(str(seed_key).encode()).digest()
    return int.from_bytes(digest[:2], "big") % (2 * JITTER_MINUTES + 1) - JITTER_MINUTES


def slot_datetimes(publish_day):
    """The slot datetimes (primary tz) for one publish day, in order."""
    tz = _primary_tz()
    out = []
    for hh, mm in _slot_times():
        d = publish_day if hh >= 12 else publish_day + timedelta(days=1)
        out.append(datetime.combine(d, time(hh, mm), tzinfo=tz))
    return out


def _parse_utc(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _conflicts(candidate_utc, taken_utc):
    for other in taken_utc:
        if abs((candidate_utc - other).total_seconds()) < CONFLICT_MINUTES * 60:
            return True
    return False


def format_assignment(video, slot_primary):
    utc = slot_primary.astimezone(timezone.utc)
    return {
        "video_id": video.get("video_id") or video.get("videoId"),
        "keyword": video.get("keyword"),
        "slug": video.get("slug"),
        "publish_at": utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "publish_bd": slot_primary.strftime("%Y-%m-%d %H:%M %Z"),
        "publish_et": slot_primary.astimezone(_secondary_tz()).strftime("%Y-%m-%d %H:%M %Z"),
    }


def plan(videos, existing_publish_ats=(), start_date=None, open_dates=(),
         now=None):
    """Assign each video the next free slot. Returns list of assignments.

    videos: [{video_id/videoId, keyword, slug}] in priority order.
    existing_publish_ats: RFC3339 UTC strings (or datetimes) already taken.
    start_date: first publish day to consider (default: today, primary tz).
    open_dates: dates before the configured start date explicitly opened.
    now: injectable current time (UTC) for tests.
    """
    now_utc = now or datetime.now(timezone.utc)
    earliest = now_utc + timedelta(minutes=MIN_LEAD_MINUTES)
    open_set = set(open_dates)
    automation_start = _automation_start()
    max_per_day = _max_per_day()
    day = start_date or now_utc.astimezone(_primary_tz()).date()
    if day < automation_start and day not in open_set:
        day = automation_start
    taken = [_parse_utc(v) for v in existing_publish_ats if v]
    assignments = []
    idx = 0
    guard = 0
    while idx < len(videos):
        guard += 1
        if guard > 370:
            raise ValueError("planner could not place all videos within a year")
        if day < automation_start and day not in open_set:
            day += timedelta(days=1)
            continue
        placed_today = 0
        for slot in slot_datetimes(day):
            if idx >= len(videos) or placed_today >= max_per_day:
                break
            video = videos[idx]
            seed = video.get("video_id") or video.get("videoId") or video.get("keyword") or idx
            candidate = slot + timedelta(minutes=jitter_minutes(seed))
            cand_utc = candidate.astimezone(timezone.utc)
            if cand_utc < earliest:
                continue
            if _conflicts(cand_utc, taken):
                continue
            assignments.append(format_assignment(video, candidate))
            taken.append(cand_utc)
            placed_today += 1
            idx += 1
        day += timedelta(days=1)
    return assignments


def existing_from_catalog(catalog):
    """publishAt values of scheduled (private + publishAt) catalog videos."""
    out = []
    for v in (catalog or {}).get("videos", []):
        if v.get("publishAt"):
            out.append(v["publishAt"])
    return out


def existing_from_state(state):
    out = []
    for rec in (state or {}).get("zips", {}).values():
        if rec.get("publish_at"):
            out.append(rec["publish_at"])
    return out


def main(argv=None):
    import argparse
    import json
    import os
    ap = argparse.ArgumentParser(description="ASIN pipeline schedule planner (dry-run only)")
    ap.add_argument("--videos", help="comma-separated keywords/slugs to place")
    ap.add_argument("--from-queue", action="store_true",
                    help="place queue entries awaiting ASIN check with gate verified")
    ap.add_argument("--date", help="first publish day YYYY-MM-DD")
    ap.add_argument("--open-date", action="append", default=[],
                    help="explicitly open a date before schedule_start_date (repeatable)")
    ap.add_argument("--dry-run", action="store_true", help="print plan only (planner never writes)")
    args = ap.parse_args(argv)
    base = os.path.dirname(os.path.abspath(__file__))
    videos = []
    existing = []
    if args.from_queue:
        with open(os.path.join(base, "queue_state.json"), encoding="utf-8") as f:
            state = json.load(f)
        existing += existing_from_state(state)
        for rec in state["zips"].values():
            if rec.get("state") in ("awaiting_asin_check", "uploaded_private") \
                    and rec.get("asin_gate_verified") and rec.get("video_id"):
                videos.append({"video_id": rec["video_id"], "keyword": rec.get("keyword"),
                               "slug": rec.get("slug")})
    if args.videos:
        for name in args.videos.split(","):
            name = name.strip()
            if name:
                videos.append({"video_id": None, "keyword": name, "slug": name})
    cat_path = os.path.join(pipeline_config.resolve_uploader_dir(base),
                            "catalog.json")
    if os.path.exists(cat_path):
        with open(cat_path, encoding="utf-8") as f:
            existing += existing_from_catalog(json.load(f))
    start = date.fromisoformat(args.date) if args.date else None
    open_dates = [date.fromisoformat(d) for d in args.open_date]
    result = plan(videos, existing, start_date=start, open_dates=open_dates)
    pl = pipeline_config.get("primary_tz_label") or "primary"
    sl = pipeline_config.get("secondary_tz_label") or "secondary"
    print(f"{'Keyword':32} {f'Publish ({pl})':22} {f'Publish ({sl})':22} publishAt (UTC)")
    for a in result:
        print(f"{(a['keyword'] or '')[:32]:32} {a['publish_bd']:22} {a['publish_et']:22} {a['publish_at']}")
    if not result:
        print("(nothing to schedule)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
