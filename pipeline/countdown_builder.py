#!/usr/bin/env python3
"""Countdown-style Top-5 video builder (Tube Pro-style workflow).

Script-driven (script.json):
  intro card -> channel intro -> countdown #5..#1 -> outro
Per product: blue "#N" badge top-left, product-name bar bottom-left,
"Check the Links in Description for Best Prices" strip under the bar in
the final seconds, SMART PICKS + SUBSCRIBE badges top-right (channel
name first, then subscribe). Media: 5-second slots alternating seller
video clip / product image (images only when a product has no clip).
Clip windows and images are used sequentially without repeats; repeats
happen only when a product does not have enough distinct media.
Images are shown in full (contain) on a white background with a slow,
smooth, centred zoom-in. Transitions between media are random ffmpeg
xfade effects.

Product media in script.json (preferred form):
  "clips":  [{"src": "assets/x-clip.mp4", "start": 2.0, "end": 16.5}]
  "images": ["assets/x-main.jpg", "assets/x-dims.jpg", ...]
Clip "start"/"end" delimit the usable range; the builder slices
consecutive 5s windows from it. A legacy explicit "media" list
([{"type": "clip"|"image", "src": ..., "start": 0}]) is also accepted
and cycled in order.

Layout (1280x720): margin 48px. Badge 104x52 at (48,48). Top-right
badges at y=48, right margin 48. Name bar x=48, height 48, bottom edge
at H-70. Check strip x=48, 4px under the bar, height 28. All badges
square-cornered. Badge + name bar slide in from the left; check strip
slides up from the bottom; top-right badges slide in from the right.

Usage:
  python countdown_builder.py --script script.json --work workdir \
      --out out.mp4 [--seed 7]
Requires: kokoro-onnx models (KOKORO_MODEL_DIR or ~/workspace/kokoro-models),
ffmpeg, Pillow, soundfile. Fonts: Noto Sans (Bold/SemiBold) if present,
else DejaVu Sans.
"""
import argparse, json, os, random, subprocess, sys

from PIL import Image, ImageDraw, ImageFont

W, H, FPS, T = 1280, 720, 30, 0.7
MARGIN = 48
BADGE_W, BADGE_H = 104, 52
BAR_H = 48
BAR_Y = H - 118          # name bar top; bottom edge at H-70
CHECK_Y = H - 66         # check strip top (4px under bar); height 28
CHECK_H = 28
SLOT = 5.0
BLUE = (33, 150, 243)
ORANGE = (232, 98, 44)
RED = (220, 38, 38)
TRANSITIONS = ["fade", "wipeleft", "wiperight", "wipeup", "wipedown",
               "slideleft", "slideright", "slideup", "slidedown",
               "circlecrop", "rectcrop", "distance", "fadeblack",
               "fadewhite", "radial", "smoothleft", "smoothright",
               "smoothup", "smoothdown", "circleopen", "circleclose",
               "vertopen", "vertclose", "horzopen", "horzclose",
               "dissolve", "pixelize", "diagtl", "diagtr", "diagbl",
               "diagbr", "hlslice"]


def font(weight, size):
    names = {"bold": ["NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf"],
             "semibold": ["NotoSans-SemiBold.ttf", "DejaVuSans-Bold.ttf"],
             "medium": ["NotoSans-Medium.ttf", "DejaVuSans.ttf"],
             "regular": ["NotoSans-Regular.ttf", "DejaVuSans.ttf"]}
    here = os.path.dirname(os.path.abspath(__file__))
    dirs = [os.path.join(here, "fonts"), "/usr/share/fonts/truetype/noto",
            "/usr/share/fonts/truetype/dejavu",
            os.path.expanduser("~/workspace/kokoro-models")]
    for d in dirs:
        for n in names[weight]:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def run(cmd):
    print("+", " ".join(cmd)[:220], flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stderr[-3000:])
        raise SystemExit(f"command failed: {cmd[0]}")
    return r


def probe_dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def fit_font(draw, text, weight, start_size, max_w):
    size = start_size
    while size > 12:
        f = font(weight, size)
        if draw.textlength(text, font=f) <= max_w:
            return f, size
        size -= 1
    return font(weight, 12), 12


def draw_centered(draw, box_w, y, text, f, fill, box_h=None):
    # Draw text centred on its ink box inside box_w (and box_h when given,
    # with y as the box top). Without box_h, y is the text top as before.
    bb = draw.textbbox((0, 0), text, font=f)
    x = (box_w - (bb[2] - bb[0])) / 2 - bb[0]
    if box_h is not None:
        y = y + (box_h - (bb[3] - bb[1])) / 2 - bb[1]
    draw.text((x, y), text, font=f, fill=fill)
    return bb[2] - bb[0]


def wrap_name(draw, text, weight, size, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font(weight, size)) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    return lines


# ---------------------------------------------------------------- overlays
def dark_gradient(center_alpha=240, edge_alpha=200):
    """Full-frame black overlay, ~88% overall, darker at the centre so
    centred text stays crisp while the background remains visible."""
    sw, sh = 160, 90
    small = Image.new("L", (sw, sh))
    px = small.load()
    for y in range(sh):
        for x in range(sw):
            dx = (x - sw / 2) / (sw / 2)
            dy = (y - sh / 2) / (sh / 2)
            dist = min(1.0, (dx * dx + dy * dy) ** 0.5)
            px[x, y] = int(center_alpha + (edge_alpha - center_alpha) * dist)
    alpha = small.resize((W, H), Image.BILINEAR)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    img.putalpha(alpha)
    return img


def make_overlays(script, work):
    od = os.path.join(work, "overlays")
    os.makedirs(od, exist_ok=True)
    ov = {}

    # intro overlay: 60% black gradient + white title, laid over the
    # #1 product's clip/image background
    card = dark_gradient()
    d = ImageDraw.Draw(card)
    lines = script.get("intro_title_lines", ["TOP 5 PICKS"])
    f1 = font("bold", 54)
    y = H // 2 - 90
    for ln in lines:
        draw_centered(d, W, y, ln, f1, (255, 255, 255, 255))
        y += 70
    sub = script.get("intro_subtitle", "")
    if sub:
        f2 = font("regular", 24)
        draw_centered(d, W, y + 8, sub, f2, (230, 230, 230, 255))
    card.save(os.path.join(od, "intro-card.png"))
    ov["intro_card"] = os.path.join(od, "intro-card.png")

    # outro overlay (full-frame translucent teal + text)
    out = dark_gradient()
    d = ImageDraw.Draw(out)
    f = font("semibold", 30)
    t1 = "Thanks for watching! Check the links in"
    t2 = "description for more details and best prices."
    d.text(((W - d.textlength(t1, font=f)) / 2, H // 2 - 40), t1, font=f,
           fill=(255, 255, 255, 255))
    d.text(((W - d.textlength(t2, font=f)) / 2, H // 2 + 4), t2, font=f,
           fill=(255, 255, 255, 255))
    out.save(os.path.join(od, "outro.png"))
    ov["outro"] = os.path.join(od, "outro.png")

    # channel watermark + subscribe (square corners, 12px side padding)
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    f = font("bold", 20)
    for key, label, color, hh in [("watermark", "SMART PICKS", BLUE, 40),
                                  ("subscribe", "SUBSCRIBE", RED, 42)]:
        bb = probe.textbbox((0, 0), label, font=f)
        bw = int(bb[2] - bb[0]) + 24
        img = Image.new("RGBA", (bw, hh), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, bw - 1, hh - 1], fill=color + (255,))
        draw_centered(d, bw, 0, label, f, (255, 255, 255, 255), box_h=hh)
        img.save(os.path.join(od, f"{key}.png"))
        ov[key] = (os.path.join(od, f"{key}.png"), bw)

    # check strip (square corners, SemiBold)
    txt = "Check the Links in Description for Best Prices"
    f = font("medium", 17)
    bb = ImageDraw.Draw(Image.new("RGBA", (8, 8))).textbbox((0, 0), txt, font=f)
    sw = int(bb[2] - bb[0]) + 28
    strip = Image.new("RGBA", (sw, CHECK_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(strip)
    d.rectangle([0, 0, sw - 1, CHECK_H - 1], fill=ORANGE + (255,))
    draw_centered(d, sw, 0, txt, f, (255, 255, 255, 255), box_h=CHECK_H)
    strip.save(os.path.join(od, "check-strip.png"))
    ov["check"] = (os.path.join(od, "check-strip.png"), sw)

    # per-product badge + name bar (square corners)
    for seg in script["segments"]:
        if seg["type"] != "product":
            continue
        sid = seg["id"]
        badge = Image.new("RGBA", (BADGE_W, BADGE_H), (0, 0, 0, 0))
        d = ImageDraw.Draw(badge)
        d.rectangle([0, 0, BADGE_W - 1, BADGE_H - 1], fill=BLUE + (255,))
        f = font("bold", 30)
        draw_centered(d, BADGE_W, 0, f"#{seg['rank']}", f,
                      (255, 255, 255, 255), box_h=BADGE_H)
        badge.save(os.path.join(od, f"badge-{sid}.png"))

        probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        fsize = 30
        lines = wrap_name(probe, seg["name"], "semibold", fsize, 1090)
        while len(lines) > 2 and fsize > 18:
            fsize -= 2
            lines = wrap_name(probe, seg["name"], "semibold", fsize, 1090)
        f = font("semibold", fsize)
        line_h = fsize + 10
        bar_h = len(lines) * line_h + 18
        tw = max(int(probe.textbbox((0, 0), ln, font=f)[2]
                     - probe.textbbox((0, 0), ln, font=f)[0]) for ln in lines)
        bw = tw + 44
        bar = Image.new("RGBA", (bw, bar_h), (0, 0, 0, 0))
        d = ImageDraw.Draw(bar)
        d.rectangle([0, 0, bw - 1, bar_h - 1], fill=(18, 20, 24, 175))
        d.rectangle([0, 0, 7, bar_h - 1], fill=BLUE + (255,))
        y = (bar_h - len(lines) * line_h) // 2
        for ln in lines:
            draw_centered(d, bw, y, ln, f, (255, 255, 255, 255),
                          box_h=line_h)
            y += line_h
        bar.save(os.path.join(od, f"bar-{sid}.png"))
        ov[sid] = {"badge": os.path.join(od, f"badge-{sid}.png"),
                   "bar": os.path.join(od, f"bar-{sid}.png"),
                   "bar_w": bw, "bar_h": bar_h}
    return ov


# ---------------------------------------------------------------- media plan
def slot_durations(seg_dur):
    # 5s slots filling the narration length; the last slot takes the
    # remainder and may be shorter than 5s. A remainder under 1s would
    # be swallowed by the 0.7s crossfade, so it merges into the
    # previous slot instead.
    n = max(1, int(seg_dur // SLOT) + (1 if seg_dur % SLOT > 0.01 else 0))
    if n > 1 and seg_dur - SLOT * (n - 1) < 1.0:
        n -= 1
    slots = [SLOT] * (n - 1) + [seg_dur - SLOT * (n - 1)]
    return slots


def clip_windows(clips):
    wins = []
    for c in clips:
        start, end = float(c.get("start", 0)), float(c["end"])
        k = 0
        while start + SLOT * k + SLOT <= end + 0.01:
            wins.append((c["src"], start + SLOT * k))
            k += 1
        if k == 0:
            wins.append((c["src"], start))
    return wins


def plan_media(seg, seg_dur, base):
    """Return [(kind, path, slot_dur, start)] for one product segment."""
    slots = slot_durations(seg_dur)
    items = []
    if "media" in seg:  # explicit legacy list, cycled in order
        media = seg["media"]
        for i, sd in enumerate(slots):
            m = media[i % len(media)]
            items.append((m["type"], os.path.join(base, m["src"]), sd,
                          float(m.get("start", 0))))
        return items
    clips = seg.get("clips", [])
    images = [os.path.join(base, p) for p in seg.get("images", [])]
    wins = clip_windows(clips)
    ci = ii = 0
    for i, sd in enumerate(slots):
        want_clip = bool(wins) and (i % 2 == 0 or not images)
        if want_clip:
            src, st = wins[ci % len(wins)]
            ci += 1
            items.append(("clip", os.path.join(base, src), sd, st))
        else:
            items.append(("image", images[ii % len(images)], sd, 0.0))
            ii += 1
    return items


# ---------------------------------------------------------------- filters
def img_filter(idx, dur):
    frames = max(int(dur * FPS), 2)
    return (f"[{idx}:v]scale=5120:2880:force_original_aspect_ratio=decrease,"
            f"pad=5120:2880:(ow-iw)/2:(oh-ih)/2:white,"
            f"zoompan=z='1+0.06*on/{frames}':x='iw/2-(iw/zoom/2)'"
            f":y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
            f"trim=duration={dur:.2f},setpts=PTS-STARTPTS,"
            f"format=yuv420p,setsar=1[v{idx}]")


def card_filter(idx, dur):
    return (f"[{idx}:v]scale={W}:{H},fps={FPS},trim=duration={dur:.2f},"
            f"setpts=PTS-STARTPTS,format=yuv420p,setsar=1[v{idx}]")


def clip_filter(idx, dur):
    return (f"[{idx}:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H},fps={FPS},trim=duration={dur:.2f},"
            f"setpts=PTS-STARTPTS,format=yuv420p,setsar=1[v{idx}]")


def slide_left(seg_start, seg_end, wpx, xfin):
    a, b = seg_start, seg_end
    return (f"if(lt(t,{a + 1.4:.2f}),-{wpx}+({wpx}+{xfin})*max(0,(t-{a + 0.2:.2f}))/1.2,"
            f"if(gt(t,{b - 1.0:.2f}),{xfin}-({wpx}+{xfin})*(t-({b - 1.0:.2f}))/1.0,{xfin}))")


def slide_right(win_start, wpx):
    """x expression for a badge sliding in from the right edge.

    Window is 6s: 0.8s in, hold, 0.8s out. win_start is the phase
    offset inside a 100s cycle (mod(t,100) in [win_start, win_start+6)).
    """
    ph = f"mod(t,100)"
    xf = W - MARGIN - wpx
    return (f"if(lt({ph},{win_start + 0.8}),{W}-(24+{wpx})*({ph}-{win_start})/0.8,"
            f"if(gt({ph},{win_start + 5.2}),{xf}+(24+{wpx})*({ph}-{win_start + 5.2})/0.8,{xf}))")


# ---------------------------------------------------------------- main build
def build(script_path, work, out_path, seed):
    random.seed(seed)
    script = json.load(open(script_path))
    base = os.path.dirname(os.path.abspath(script_path))
    work = os.path.abspath(work)
    os.makedirs(work, exist_ok=True)
    voice = script.get("voice", "af_heart")

    # ---- narration synth (reuse existing wavs)
    from kokoro_onnx import Kokoro
    model_dir = os.environ.get("KOKORO_MODEL_DIR",
                               os.path.expanduser("~/workspace/kokoro-models"))
    kokoro = Kokoro(os.path.join(model_dir, "kokoro-v1.0.onnx"),
                    os.path.join(model_dir, "voices-v1.0.bin"))
    import soundfile as sf
    seg_durs = {}
    for seg in script["segments"]:
        wav = os.path.join(work, seg["id"] + ".wav")
        if os.path.exists(wav) and os.path.getsize(wav) > 10000:
            print(f"reuse synth {seg['id']}", flush=True)
        else:
            samples, sr = kokoro.create(seg["text"], voice=voice, speed=1.0,
                                        lang="en-us")
            sf.write(wav, samples, sr)
        seg_durs[seg["id"]] = probe_dur(wav)

    # ---- timeline
    ci_path = None
    if script.get("channel_intro"):
        ci_path = os.path.join(base, script["channel_intro"])
    timeline = []  # (seg_id, start, end)
    t = 0.0
    for seg in script["segments"]:
        if seg["type"] == "intro":
            d = seg_durs[seg["id"]] + 0.6
            timeline.append((seg["id"], t, t + d)); t += d
            if ci_path:
                d = probe_dur(ci_path)
                timeline.append(("channel_intro", t, t + d)); t += d
        elif seg["type"] == "outro":
            d = seg_durs[seg["id"]] + 1.6
            timeline.append((seg["id"], t, t + d)); t += d
        else:
            d = seg_durs[seg["id"]] + 0.7
            timeline.append((seg["id"], t, t + d)); t += d
    total = t
    print("timeline:", [(s, round(a, 1), round(b, 1)) for s, a, b in timeline],
          flush=True)
    seg_by_id = {s["id"]: s for s in script["segments"]}
    seg_span = {sid: (a, b) for sid, a, b in timeline}

    # ---- audio track
    def has_audio(path):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a",
                            "-show_entries", "stream=codec_type", "-of",
                            "csv=p=0", path], capture_output=True, text=True)
        return "audio" in r.stdout

    parts = []
    for sid, a, b in timeline:
        d = b - a
        if sid == "channel_intro" and ci_path and has_audio(ci_path):
            p = os.path.join(work, "pad-channel_intro.wav")
            run(["ffmpeg", "-y", "-v", "error", "-i", ci_path, "-vn", "-af",
                 f"atrim=0:{d:.2f},apad=whole_dur={d:.2f},aresample=48000",
                 "-ac", "1", p])
        elif sid == "channel_intro":
            p = os.path.join(work, f"sil-{d:.2f}.wav")
            if not os.path.exists(p):
                run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                     "anullsrc=r=48000:cl=mono", "-t", f"{d:.2f}", p])
        else:
            p = os.path.join(work, f"pad-{sid}.wav")
            run(["ffmpeg", "-y", "-v", "error", "-i",
                 os.path.join(work, sid + ".wav"), "-af",
                 f"apad=whole_dur={d:.2f},aresample=48000", "-ac", "1", p])
        parts.append(p)
    concat_list = os.path.join(work, "audio-concat.txt")
    with open(concat_list, "w") as f:
        for p in parts:
            f.write(f"file '{p}'\n")
    voice_wav = os.path.join(work, "voice.wav")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i",
         concat_list, "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000",
         "-ac", "1", voice_wav])
    vdur = probe_dur(voice_wav)
    if abs(vdur - total) > 0.15:
        raise SystemExit(f"audio/video length mismatch: voice {vdur:.2f}s "
                         f"vs timeline {total:.2f}s")

    # ---- overlays + media items
    ov = make_overlays(script, work)
    items = []  # (kind, path, slot_dur, is_card, start, seg_id)
    for sid, a, b in timeline:
        d = b - a
        if sid == "channel_intro":
            items.append(("clip", ci_path, d, False, 0.0, sid))
            continue
        seg = seg_by_id[sid]
        if seg["type"] == "intro":
            prods = [x for x in script["segments"] if x["type"] == "product"]
            top = next((x for x in prods if x.get("rank") == 1),
                       prods[-1] if prods else None)
            kind, path, start = "image", ov["intro_card"], 0.0
            if top is not None:
                clips = top.get("clips") or []
                if clips:
                    c0 = clips[0]
                    cs = float(c0.get("start", 0))
                    ce = float(c0.get("end", cs + d + 2))
                    start = cs + max(0.0, (ce - cs - d) / 2)
                    kind = "clip"
                    path = c0["src"] if os.path.isabs(c0["src"]) else os.path.join(base, c0["src"])
                elif top.get("images"):
                    kind = "image"
                    im0 = top["images"][0]
                    path = im0 if os.path.isabs(im0) else os.path.join(base, im0)
                elif top.get("media"):
                    m0 = top["media"][0]
                    kind = m0["type"]
                    start = float(m0.get("start", 0))
                    path = m0["src"] if os.path.isabs(m0["src"]) else os.path.join(base, m0["src"])
            items.append((kind, path, d, False, start, sid))
        elif seg["type"] == "outro":
            last = [i for i in items if i[5] != "channel_intro"][-1]
            items.append((last[0], last[1], d, last[3], last[4], sid))
        else:
            for kind, path, sd, st in plan_media(seg, d, base):
                items.append((kind, path, sd, False, st, sid))

    # ---- ffmpeg inputs + per-item filters
    # Items are xfade-chained in groups split at the channel intro:
    # hard cuts on BOTH sides of the intro (no transition into or out
    # of it), so the intro item keeps its exact duration with no loop
    # tail and the title card cuts straight to the logo.
    ci_idx = next((i for i, it in enumerate(items)
                   if it[5] == "channel_intro"), None)
    groups = ([(0, ci_idx - 1), (ci_idx, ci_idx),
               (ci_idx + 1, len(items) - 1)]
              if ci_idx is not None else [(0, len(items) - 1)])
    groups = [g for g in groups if g[0] <= g[1]]
    group_last = {g[1] for g in groups}
    inputs, filters = [], []
    for i, (kind, path, slot, is_card, start, sid) in enumerate(items):
        dur = slot + (T if i not in group_last else 0)
        if kind == "image":
            inputs += ["-loop", "1", "-framerate", str(FPS), "-t",
                       f"{dur:.2f}", "-i", path]
            filters.append(card_filter(i, dur) if is_card
                           else img_filter(i, dur))
        else:
            inputs += ["-stream_loop", "-1", "-ss", f"{start:.2f}", "-t",
                       f"{dur:.2f}", "-i", path]
            filters.append(clip_filter(i, dur))

    # ---- xfade chains (one per group), joined by a hard cut
    group_labels = []
    for gi, (g0, g1) in enumerate(groups):
        cur = f"v{g0}"
        offset = 0.0
        for i in range(g0 + 1, g1 + 1):
            offset += items[i - 1][2]
            tr = random.choice(TRANSITIONS)
            lbl = f"x{gi}_{i}"
            filters.append(f"[{cur}][v{i}]xfade=transition={tr}:duration={T}"
                           f":offset={offset:.2f}[{lbl}]")
            cur = lbl
        group_labels.append(cur)
    if len(group_labels) > 1:
        joined = "".join(f"[{g}]" for g in group_labels)
        filters.append(f"{joined}concat=n={len(group_labels)}:v=1:a=0[base]")
        cur = "base"
    else:
        cur = group_labels[0]

    # ---- overlay inputs
    ov_inputs = []
    def add_ov(path):
        ov_inputs.append(path)
        return len(items) + len(ov_inputs) - 1

    prod_ov = {}
    for seg in script["segments"]:
        if seg["type"] == "product":
            prod_ov[seg["id"]] = (add_ov(ov[seg["id"]]["badge"]),
                                  add_ov(ov[seg["id"]]["bar"]))
    check_i = add_ov(ov["check"][0])
    wm_i = add_ov(ov["watermark"][0])
    sb_i = add_ov(ov["subscribe"][0])
    outro_i = add_ov(ov["outro"])
    intro_i = add_ov(ov["intro_card"])
    for p in ov_inputs:
        inputs += ["-loop", "1", "-i", p]
    audio_i = len(items) + len(ov_inputs)
    inputs += ["-i", voice_wav]

    # ---- overlay application
    n_ov = 0
    for seg in script["segments"]:
        if seg["type"] == "intro":
            a, b = seg_span[seg["id"]]
            filters.append(f"[{cur}][{intro_i}:v]overlay=0:0"
                           f":enable='between(t,{a:.2f},{b:.2f})'[o{n_ov}]")
            cur = f"o{n_ov}"; n_ov += 1
    for seg in script["segments"]:
        if seg["type"] != "product":
            continue
        sid = seg["id"]
        a, b = seg_span[sid]
        bi, bari = prod_ov[sid]
        filters.append(f"[{cur}][{bi}:v]overlay=x='{slide_left(a, b, BADGE_W, MARGIN)}'"
                       f":y={MARGIN}:enable='between(t,{a:.2f},{b:.2f})'[o{n_ov}]")
        cur = f"o{n_ov}"; n_ov += 1
        bw = ov[sid]["bar_w"]
        bar_y = H - 70 - ov[sid]["bar_h"]
        filters.append(f"[{cur}][{bari}:v]overlay=x='{slide_left(a, b, bw, MARGIN)}'"
                       f":y={bar_y}:enable='between(t,{a:.2f},{b:.2f})'[o{n_ov}]")
        cur = f"o{n_ov}"; n_ov += 1
        s2 = b - 6.0
        y = (f"if(lt(t,{s2 + 0.9:.2f}),{H}-({H}-{CHECK_Y})*max(0,(t-{s2:.2f}))/0.9,"
             f"if(gt(t,{b - 0.9:.2f}),{CHECK_Y}+({H}-{CHECK_Y})*(t-({b - 0.9:.2f}))/0.9,{CHECK_Y}))")
        filters.append(f"[{cur}][{check_i}:v]overlay=x={MARGIN}:y='{y}'"
                       f":enable='between(t,{s2:.2f},{b:.2f})'[o{n_ov}]")
        cur = f"o{n_ov}"; n_ov += 1

    # channel name first (20-26s of each 100s cycle); subscribe starts
    # 0.5s after the channel badge finishes (26.5-32.5s)
    filters.append(f"[{cur}][{wm_i}:v]overlay=x='{slide_right(20, ov['watermark'][1])}':y={MARGIN}"
                   f":enable='between(mod(t,100),20,26)'[o{n_ov}]")
    cur = f"o{n_ov}"; n_ov += 1
    filters.append(f"[{cur}][{sb_i}:v]overlay=x='{slide_right(26.5, ov['subscribe'][1])}':y={MARGIN}"
                   f":enable='between(mod(t,100),26.5,32.5)'[o{n_ov}]")
    cur = f"o{n_ov}"; n_ov += 1

    oa, ob = seg_span[[s["id"] for s in script["segments"]
                       if s["type"] == "outro"][0]]
    filters.append(f"[{cur}][{outro_i}:v]overlay=x=0:y=0"
                   f":enable='between(t,{oa:.2f},{ob:.2f})'[o{n_ov}]")
    cur = f"o{n_ov}"; n_ov += 1

    raw = os.path.join(work, "raw.mp4")
    run(["ffmpeg", "-y", "-v", "error"] + inputs +
        ["-filter_complex", ";".join(filters),
         "-map", f"[{cur}]", "-map", f"{audio_i}:a",
         "-c:v", "libx264", "-preset", "medium", "-crf", "19",
         "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.2f}", raw])

    # ---- chapters
    meta = [";FFMETADATA1"]
    for sid, a, b in timeline:
        title = seg_by_id[sid].get("chapter", sid) if sid != "channel_intro" else "channel_intro"
        meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(a * 1000)}",
                 f"END={int(b * 1000)}", f"title={title}"]
    meta_path = os.path.join(work, "chapters.txt")
    open(meta_path, "w").write("\n".join(meta))
    run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-i", meta_path,
         "-map_metadata", "1", "-codec", "copy", out_path])
    print("DONE:", out_path, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    build(args.script, args.work, args.out, args.seed)
