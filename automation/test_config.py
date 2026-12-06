"""Tests for automation/config.py + config-driven behavior.

Run: python3 test_config.py
No live API calls. Uses throwaway config files via $ASIN_PIPELINE_CONFIG.
"""
import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "drive-queue"))
sys.path.insert(0, os.path.join(HERE, "youtube-uploader"))

import config as pipeline_config  # noqa: E402

FAILURES = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f" {extra}" if extra and not cond else ""))
    if not cond:
        FAILURES.append(name)


def write_config(data):
    fd, path = tempfile.mkstemp(prefix="asin-pipeline-cfg-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.environ["ASIN_PIPELINE_CONFIG"] = path
    return path


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_defaults():
    os.environ.pop("ASIN_PIPELINE_CONFIG", None)
    # No config.json ships in the repo, so defaults must apply. Point at
    # a nonexistent file to be hermetic even if a developer has one.
    os.environ["ASIN_PIPELINE_CONFIG"] = os.path.join(HERE, "no-such-config.json")
    cfg = pipeline_config.load_config()
    check("defaults: channel name", cfg["channel_name"] == "Smart Picks")
    check("defaults: amazon tag", cfg["amazon_tag"] == "smartpicks36-20")
    check("defaults: audit sheet empty", cfg["audit_sheet_id"] == "")
    check("defaults: 10 slots", len(cfg["publish_slots"]) == 10
          and cfg["publish_slots"][0] == "17:30")
    check("defaults: max per day", cfg["max_per_day"] == 10)
    check("defaults: start date", cfg["schedule_start_date"] == "2026-12-13")
    check("defaults: timezones", cfg["primary_timezone"] == "Asia/Dhaka"
          and cfg["secondary_timezone"] == "America/New_York")
    check("defaults: category", cfg["category_id"] == 26)
    check("defaults: playlists", cfg["playlists"]["bakeware"] == "Baking Essentials")
    check("defaults: clusters", len(cfg["clusters"]) == 11)
    try:
        pipeline_config.require_audit_sheet_id()
        check("defaults: audit id raises", False, "no error raised")
    except pipeline_config.ConfigError as e:
        check("defaults: audit id raises", "SETUP-AUTOMATION" in str(e)
              and "audit_sheet_id" in str(e))


def test_override_wins():
    write_config({
        "channel_name": "Test Channel",
        "amazon_tag": "testtag-20",
        "website_line": "",
        "audit_sheet_id": "SHEET123",
        "publish_slots": ["09:00", "21:00"],
        "max_per_day": 2,
        "playlists": {"bakeware": "My Baking"},
    })
    cfg = pipeline_config.load_config()
    check("override: channel", cfg["channel_name"] == "Test Channel")
    check("override: tag", cfg["amazon_tag"] == "testtag-20")
    check("override: slots replace", cfg["publish_slots"] == ["09:00", "21:00"])
    check("override: cap", cfg["max_per_day"] == 2)
    check("override: playlist deep-merge keeps others",
          cfg["playlists"]["bakeware"] == "My Baking"
          and cfg["playlists"]["cookware"] == "Cookware & Bakeware")
    check("override: untouched default kept",
          cfg["primary_timezone"] == "Asia/Dhaka")
    check("override: audit id ok",
          pipeline_config.require_audit_sheet_id() == "SHEET123")

    # Description builder honors the override: new tag, no website line,
    # new channel name in the pinned disclosure.
    db = load_module("db_override",
                     os.path.join(HERE, "drive-queue", "description_builder.py"))
    products = [{"rank": 1, "asin": "B000000001", "title": "Test Pan",
                 "about": ["A sturdy test pan for daily cooking."],
                 "specs": {"Material": "Steel"}}]
    out = db.build_description("Test Pan", products,
                               [(0, "Intro"), (10, "#1 Test Pan"),
                                (20, "Final Thoughts")], [])
    check("override: dp link tag", "tag=testtag-20" in out["description"])
    check("override: website line omitted",
          "kitchenexpertpro.com" not in out["description"]
          and "Chapters:" in out["description"])
    check("override: pinned channel",
          "Test Channel earns" in out["pinned_comment"])

    # Planner honors override slots + cap.
    sp = load_module("sp_override",
                     os.path.join(HERE, "drive-queue", "schedule_planner.py"))
    from datetime import date, datetime, timezone
    now = datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)
    vids = [{"video_id": f"V{i}", "keyword": f"K{i}", "slug": f"k{i}"}
            for i in range(3)]
    plan = sp.plan(vids, start_date=date(2026, 12, 13), now=now)
    check("override: planner places 3", len(plan) == 3)
    # Publish-day model: the 09:00 slot of publish day 2026-12-13 lands
    # on calendar 2026-12-14 morning (pre-noon slots roll forward).
    check("override: planner slot times",
          plan[0]["publish_bd"].startswith("2026-12-14 09:")
          or plan[0]["publish_bd"].startswith("2026-12-14 08:"))
    check("override: planner cap rolls day",
          plan[2]["publish_bd"].startswith("2026-12-15")
          or plan[2]["publish_bd"].startswith("2026-12-14 21:"))

    # Uploader playlist mapping honors the override.
    yu = load_module("yu_override",
                     os.path.join(HERE, "youtube-uploader", "youtube_uploader.py"))
    check("override: playlist_for", yu.playlist_for("cake pan") == "My Baking")
    body = yu.build_video_body({"title": "T", "description": "d", "tags": []})
    check("override: category default", body["snippet"]["categoryId"] == "26")


def test_example_file():
    path = os.path.join(HERE, "config.example.json")
    with open(path, encoding="utf-8") as f:
        example = json.load(f)
    check("example: same keys as defaults",
          set(example.keys()) == set(pipeline_config.DEFAULTS.keys()))
    check("example: placeholders",
          example["channel_name"] == "YOUR_CHANNEL_NAME"
          and example["audit_sheet_id"] == "YOUR_AUDIT_SHEET_ID")


def main():
    test_defaults()
    test_override_wins()
    test_example_file()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURES: {FAILURES}")
        return 1
    print("ALL TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
