#!/usr/bin/env python3
"""Write an ffmetadata chapter file from script.json + scene_starts.json.

Usage: chapters.py <script.json> <work-dir> <out.txt>
"""
import json, sys


def main():
    script = json.load(open(sys.argv[1]))
    timing = json.load(open(f"{sys.argv[2]}/scene_starts.json"))
    starts, total = timing["starts"], timing["total"]
    scenes = script["scenes"]
    lines = [";FFMETADATA1"]
    for i, sc in enumerate(scenes):
        seg = sc["segment"]
        start = int(starts[seg] * 1000)
        end = int((starts[scenes[i + 1]["segment"]] if i + 1 < len(scenes) else total) * 1000)
        title = sc.get("chapter") or sc.get("name") or sc.get("title", seg).replace("\n", " ")
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={start}", f"END={end}", f"title={title}"]
    open(sys.argv[3], "w").write("\n".join(lines) + "\n")
    print(f"chapters: {len(scenes)}")


if __name__ == "__main__":
    main()
