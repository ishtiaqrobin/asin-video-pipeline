#!/usr/bin/env python3
"""Build a HyperFrames composition (index.html) from script.json.

Scenes are timed to the narration: spec cards, chips and rows appear when
the voiceover mentions them (word timestamps from word_times.py). Layouts:
intro, product, specs, bullets, text, recap, outro.

Usage:
  build_composition.py --script script.json --work work/demo --project work/demo/project
Expects <work>/scene_starts.json and <work>/words.json (from synth.py and
word_times.py), and copies <work>/voice.wav into the project assets.
Product images are referenced from script.json as assets/<file> and must
exist in <work>/assets/ (copied into the project). A scene may carry an
"images" list instead of a single "image"/"bg_image": each entry
{src, anchors, effect, label} appears at its narration anchor with a
crossfade / kenburns / slide / zoom transition (see docs/ARCHITECTURE.md).
Recap rows accept an optional "thumb" image.
"""
import argparse, json, os, re, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def norm(w):
    return re.sub(r"[^a-z0-9]", "", w.lower())


class Builder:
    def __init__(self, script, starts, total, words):
        self.script = script
        self.starts = starts
        self.total = total
        self.norm_words = [(norm(w["w"]), w["s"]) for w in words]
        self.els = []          # timed text elements
        self.report = []
        self.scenes = script["scenes"]
        self.scene_start, self.scene_end = {}, {}
        order = [s["segment"] for s in self.scenes]
        for i, seg in enumerate(order):
            self.scene_start[seg] = starts[seg]
            self.scene_end[seg] = starts[order[i + 1]] if i + 1 < len(order) else total

    def anchor(self, scene, candidates, fallback_offset, label):
        lo, hi = self.scene_start[scene], self.scene_end[scene]
        window = [(t, s) for (t, s) in self.norm_words if lo <= s < hi]
        toks = [t for t, _ in window]
        for cand in candidates or []:
            cand = [norm(c) for c in cand]
            n = len(cand)
            for i in range(len(toks) - n + 1):
                if toks[i:i + n] == cand:
                    t = round(window[i][1], 2)
                    self.report.append(f"{label:36s} t={t:7.2f}  via {' '.join(cand)}")
                    return t
        t = round(lo + fallback_offset, 2)
        self.report.append(f"{label:36s} t={t:7.2f}  via FALLBACK")
        return t

    @staticmethod
    def sid(seg):
        return ("s" + seg) if seg[0].isdigit() else seg

    def add(self, eid, scene, start, html, style, anim="rise"):
        if eid[0].isdigit():
            eid = "s" + eid
        self.els.append({"id": eid, "scene": scene, "start": start,
                         "html": html, "style": style, "anim": anim})

    def anchored(self, scene, spec, fallback_offset, label):
        if isinstance(spec, dict):
            return self.anchor(scene, spec.get("anchors"), fallback_offset, label)
        return round(self.scene_start[scene] + fallback_offset, 2)

    # ---------- multi-image scenes ----------
    @staticmethod
    def scene_images(sc):
        if sc.get("images"):
            return [{"src": im["src"], "anchors": im.get("anchors"),
                     "effect": im.get("effect"), "label": im.get("label"),
                     "fit": im.get("fit")} for im in sc["images"]]
        src = sc.get("image") or sc.get("bg_image")
        return [{"src": src}] if src else []

    def plan_images(self):
        self.img_plan = {}
        for sc in self.scenes:
            seg = sc["segment"]
            imgs = self.scene_images(sc)
            if not imgs:
                self.img_plan[seg] = []
                continue
            S, dur = self.scene_start[seg], self.scene_end[seg] - self.scene_start[seg]
            plan = []
            for i, im in enumerate(imgs):
                if i == 0:
                    t = round(S, 2)
                else:
                    label = f"{seg} img{i}" + (f" {im['label']}" if im.get("label") else "")
                    t = self.anchor(seg, im.get("anchors"), dur * i / len(imgs), label)
                plan.append((t, im.get("effect") or ("kenburns" if i == 0 else "crossfade"),
                             im.get("label"), im["src"], im.get("fit")))
            self.img_plan[seg] = plan

    @staticmethod
    def stack_html(sid, plan):
        out = []
        for i, (_t, _eff, label, src, fit) in enumerate(plan):
            cls = "stack first" if i == 0 else "stack"
            if fit == "contain":
                cls += " fit-contain"
            out.append(f'<img class="{cls}" id="{sid}-img{i}" src="{src}" alt="" />')
            if label:
                out.append(f'<div class="pcap" id="{sid}-cap{i}">{label}</div>')
        return "".join(out)

    # ---------- scene builders ----------
    def build_intro(self, sc, seg, theme):
        S = self.scene_start[seg]
        self.add(f"{seg}-eyebrow", seg, round(S + 0.3, 2),
                 f'<div class="eyebrow">{sc["eyebrow"]}</div>', "left:64px; top:110px;")
        title = sc["title"].replace("\n", "<br>")
        self.add(f"{seg}-title", seg, round(S + 0.5, 2),
                 f'<h1 class="big-title">{title}</h1>', "left:64px; top:150px; width:640px;")
        if sc.get("subtitle"):
            t = self.anchored(seg, sc["subtitle"], 1.2, f"{seg} subtitle")
            text = sc["subtitle"]["text"] if isinstance(sc["subtitle"], dict) else sc["subtitle"]
            self.add(f"{seg}-sub", seg, t, f'<p class="subtitle">{text}</p>',
                     "left:64px; top:345px; width:560px;")
        for i, chip in enumerate(sc.get("chips", [])):
            t = self.anchored(seg, chip, 6 + i * 3, f"{seg} chip{i}")
            self.add(f"{seg}-chip{i}", seg, t, f'<div class="chip">{chip["text"]}</div>',
                     f"left:64px; top:{470 + i * 65}px;", "pop")

    def build_product(self, sc, seg, theme):
        S = self.scene_start[seg]
        self.add(f"{seg}-badge", seg, round(S + 0.3, 2),
                 f'<div class="badge">{sc["rank"]}</div>', "left:64px; top:56px;", "pop")
        self.add(f"{seg}-eyebrow", seg, round(S + 0.4, 2),
                 f'<div class="eyebrow">{sc["eyebrow"]}</div>', "left:160px; top:84px;")
        self.add(f"{seg}-name", seg, round(S + 0.5, 2),
                 f'<h2 class="p-name">{sc["name"]}<span class="p-sub">{sc.get("sub", "")}</span></h2>',
                 "left:64px; top:160px; width:700px;")
        card_x = [64, 295, 526]
        for i, card in enumerate(sc.get("cards", [])[:3]):
            t = self.anchored(seg, card, 4 + i * 2, f"{seg} card{i} {card['value']}")
            self.add(f"{seg}-card{i}", seg, t,
                     f'<div class="spec-card"><div class="spec-val">{card["value"]}</div>'
                     f'<div class="spec-lab">{card["label"]}</div></div>',
                     f"left:{card_x[i]}px; top:330px;", "card")
        if sc.get("chip"):
            t = self.anchored(seg, sc["chip"], 12, f"{seg} chip")
            self.add(f"{seg}-chip", seg, t, f'<div class="chip">{sc["chip"]["text"]}</div>',
                     "left:64px; top:500px;", "pop")

    def build_specs(self, sc, seg, theme):
        S = self.scene_start[seg]
        self.add(f"{seg}-title", seg, round(S + 0.3, 2),
                 f'<h2 class="sec-title">{sc["title"]}</h2>', "left:64px; top:64px;")
        card_x, card_y = [64, 295, 526], [170, 310]
        for i, card in enumerate(sc.get("cards", [])[:6]):
            t = self.anchored(seg, card, 2 + i * 2, f"{seg} spec{i} {card['value']}")
            self.add(f"{seg}-card{i}", seg, t,
                     f'<div class="spec-card"><div class="spec-val">{card["value"]}</div>'
                     f'<div class="spec-lab">{card["label"]}</div></div>',
                     f"left:{card_x[i % 3]}px; top:{card_y[i // 3]}px;", "card")

    def build_bullets(self, sc, seg, theme):
        S = self.scene_start[seg]
        self.add(f"{seg}-title", seg, round(S + 0.3, 2),
                 f'<h2 class="sec-title">{sc["title"]}</h2>', "left:64px; top:64px;")
        marker = sc.get("marker", "✓")
        for i, item in enumerate(sc.get("items", [])[:7]):
            t = self.anchored(seg, item, 2 + i * 2, f"{seg} item{i}")
            self.add(f"{seg}-item{i}", seg, t,
                     f'<div class="bullet"><span class="b-mark">{marker}</span>{item["text"]}</div>',
                     f"left:64px; top:{160 + i * 64}px; width:700px;", "slide")

    def build_text(self, sc, seg, theme):
        S = self.scene_start[seg]
        if sc.get("eyebrow"):
            self.add(f"{seg}-eyebrow", seg, round(S + 0.3, 2),
                     f'<div class="eyebrow">{sc["eyebrow"]}</div>', "left:64px; top:110px;")
        self.add(f"{seg}-title", seg, round(S + 0.5, 2),
                 f'<h2 class="text-title">{sc["title"]}</h2>', "left:64px; top:150px; width:640px;")
        if sc.get("body"):
            t = self.anchored(seg, sc["body"], 2, f"{seg} body")
            text = sc["body"]["text"] if isinstance(sc["body"], dict) else sc["body"]
            self.add(f"{seg}-body", seg, t, f'<p class="body-text">{text}</p>',
                     "left:64px; top:300px; width:620px;")
        for i, chip in enumerate(sc.get("chips", [])):
            t = self.anchored(seg, chip, 8 + i * 3, f"{seg} chip{i}")
            self.add(f"{seg}-chip{i}", seg, t, f'<div class="chip">{chip["text"]}</div>',
                     f"left:64px; top:{470 + i * 65}px;", "pop")

    def build_recap(self, sc, seg, theme):
        S = self.scene_start[seg]
        self.add(f"{seg}-title", seg, round(S + 0.3, 2),
                 f'<h2 class="sec-title">{sc["title"]}</h2>', "left:64px; top:64px;")
        for i, row in enumerate(sc.get("rows", [])):
            t = self.anchored(seg, row, 3 + i * 4, f"{seg} row {row['name']}")
            thumb = f'<img class="row-thumb" src="{row["thumb"]}" alt="" />' if row.get("thumb") else ""
            self.add(f"{seg}-row{i}", seg, t,
                     f'<div class="row">{thumb}<span class="row-rank">{row["rank"]}</span>'
                     f'<span class="row-name">{row["name"]}</span>'
                     f'<span class="row-note">— {row["note"]}</span></div>',
                     f"left:64px; top:{150 + i * 62}px; width:1150px;", "slide")
        if sc.get("tip"):
            t = self.anchored(seg, sc["tip"], 24, f"{seg} tip")
            self.add(f"{seg}-tip", seg, t, f'<div class="tip">{sc["tip"]["text"]}</div>',
                     "left:64px; top:512px; width:1100px;")
        chip_x = [64, 330, 720]
        for i, chip in enumerate(sc.get("chips", [])[:3]):
            t = self.anchored(seg, chip, 28 + i * 2, f"{seg} gchip{i}")
            self.add(f"{seg}-g{i}", seg, t, f'<div class="chip">{chip["text"]}</div>',
                     f"left:{chip_x[i]}px; top:575px;", "pop")

    def build_outro(self, sc, seg, theme):
        S = self.scene_start[seg]
        self.add(f"{seg}-thanks", seg, round(S + 0.3, 2),
                 f'<h2 class="thanks">{sc.get("thanks", "Thanks for Watching!")}</h2>',
                 "left:0; top:215px; width:1280px;")
        if sc.get("links"):
            t = self.anchored(seg, sc["links"], 1, f"{seg} links")
            self.add(f"{seg}-links", seg, t, f'<p class="outro-sub">{sc["links"]["text"]}</p>',
                     "left:0; top:315px; width:1280px;")
        if sc.get("subscribe") is not False:
            t = self.anchored(seg, sc.get("subscribe", {}), 5, f"{seg} subscribe")
            self.add(f"{seg}-sub", seg, t, '<div class="subscribe">SUBSCRIBE</div>',
                     "left:525px; top:385px; width:230px;", "pop")
        if sc.get("question"):
            t = self.anchored(seg, sc["question"], 7, f"{seg} question")
            self.add(f"{seg}-q", seg, t, f'<p class="outro-q">{sc["question"]["text"]}</p>',
                     "left:0; top:490px; width:1280px;")
        if sc.get("brand"):
            self.add(f"{seg}-brand", seg, round(S + 1.0, 2),
                     f'<div class="brand">{sc["brand"]}</div>', "left:0; top:565px; width:1280px;")

    # ---------- HTML ----------
    CSS = """
@font-face { font-family: "Roboto"; src: url("assets/roboto-400.woff2") format("woff2"); font-weight: 400; }
@font-face { font-family: "Roboto"; src: url("assets/roboto-700.woff2") format("woff2"); font-weight: 700; }
* { margin: 0; padding: 0; box-sizing: border-box; }
html, body { margin: 0; width: 1280px; height: 720px; overflow: hidden; background: #1d2126; font-family: "Roboto", sans-serif; }
#root { position: relative; width: 100%; height: 100%; }
.clip { position: absolute; }
.scene { inset: 0; }
.scene-dark { background: #1d2126; }
.scene-cream { background: #f5f1ea; }
.theme-dark { color: #f5f1ea; }
.theme-cream { color: #23262b; }
.eyebrow { color: #e8622c; font-size: 20px; font-weight: 700; letter-spacing: 4px; }
.chip { display: inline-block; padding: 12px 22px; border: 2px solid #e8622c; border-radius: 999px; font-size: 23px; font-weight: 700; }
.theme-dark .chip { color: #f5f1ea; background: rgba(232,98,44,0.12); }
.theme-cream .chip { color: #23262b; background: rgba(232,98,44,0.10); }
#progress { left: 0; bottom: 0; width: 1280px; height: 6px; background: #e8622c; transform-origin: left center; z-index: 50; }
.bg-img { inset: 0; }
.bg-img img { width: 100%; height: 100%; object-fit: cover; display: block; }
.intro-shade { inset: 0; background: linear-gradient(90deg, rgba(20,22,26,0.97) 0%, rgba(20,22,26,0.95) 50%, rgba(20,22,26,0.55) 78%, rgba(20,22,26,0.12) 100%); }
.big-title { font-size: 76px; font-weight: 700; line-height: 1.08; }
.subtitle { font-size: 26px; line-height: 1.4; }
.theme-dark .subtitle { color: #d7dade; }
.theme-cream .subtitle { color: #4b5563; }
.badge { width: 76px; height: 76px; border-radius: 50%; background: #e8622c; color: #fff; font-size: 32px; font-weight: 700; display: flex; align-items: center; justify-content: center; }
.p-name { font-size: 50px; font-weight: 700; line-height: 1.12; }
.p-sub { display: block; font-size: 26px; font-weight: 400; margin-top: 8px; }
.theme-dark .p-sub { color: #b8bec6; }
.theme-cream .p-sub { color: #6b7280; }
.sec-title { font-size: 48px; font-weight: 700; }
.text-title { font-size: 54px; font-weight: 700; line-height: 1.12; }
.body-text { font-size: 27px; line-height: 1.5; }
.theme-dark .body-text { color: #d7dade; }
.theme-cream .body-text { color: #4b5563; }
.spec-card { width: 215px; min-height: 118px; border-radius: 16px; padding: 16px 18px; }
.theme-dark .spec-card { background: #262b31; border: 1px solid #333a42; }
.theme-cream .spec-card { background: #ffffff; border: 1px solid #e5ded2; }
.spec-val { font-size: 31px; font-weight: 700; color: #e8622c; line-height: 1.15; }
.spec-lab { font-size: 17px; margin-top: 6px; line-height: 1.3; }
.theme-dark .spec-lab { color: #b8bec6; }
.theme-cream .spec-lab { color: #6b7280; }
.bullet { font-size: 27px; line-height: 1.35; }
.b-mark { color: #e8622c; font-weight: 700; display: inline-block; width: 40px; }
.pcard { right: 64px; top: 70px; width: 400px; height: 480px; border-radius: 24px; overflow: hidden; box-shadow: 0 18px 40px rgba(0,0,0,0.25); }
.pcard img { width: 100%; height: 100%; object-fit: cover; display: block; }
.ppill { right: 64px; top: 566px; width: 400px; text-align: center; color: #e8622c; font-size: 22px; font-weight: 700; }
.row { font-size: 29px; }
.row-rank { color: #e8622c; font-weight: 700; display: inline-block; width: 64px; }
.row-name { font-weight: 700; display: inline-block; width: 380px; }
.theme-dark .row-note { color: #b8bec6; }
.theme-cream .row-note { color: #6b7280; }
.row-note { font-size: 26px; }
.tip { font-size: 26px; }
.theme-dark .tip { color: #d7dade; }
.theme-cream .tip { color: #4b5563; }
.ghost-bg { right: 0; top: 0; width: 560px; height: 720px; opacity: 0.16; }
.ghost-bg img { width: 100%; height: 100%; object-fit: cover; display: block; }
.outro-bg { inset: 0; opacity: 0.13; }
.outro-bg img { width: 100%; height: 100%; object-fit: cover; display: block; }
.thanks { text-align: center; font-size: 64px; font-weight: 700; }
.outro-sub { text-align: center; font-size: 27px; }
.theme-dark .outro-sub { color: #b8bec6; }
.theme-cream .outro-sub { color: #6b7280; }
.subscribe { text-align: center; padding: 16px 0; border-radius: 999px; background: #e8622c; color: #fff; font-size: 24px; font-weight: 700; letter-spacing: 2px; }
.outro-q { text-align: center; font-size: 26px; }
.theme-dark .outro-q { color: #d7dade; }
.theme-cream .outro-q { color: #4b5563; }
.brand { text-align: center; color: #e8622c; font-size: 24px; font-weight: 700; }
.pcard .stack, .bg-img .stack, .ghost-bg .stack, .outro-bg .stack { position: absolute; inset: 0; opacity: 0; }
.pcard .stack.first, .bg-img .stack.first, .ghost-bg .stack.first, .outro-bg .stack.first { opacity: 1; }
.pcap { position: absolute; left: 14px; bottom: 14px; padding: 7px 14px; border-radius: 999px; background: rgba(20,22,26,0.78); color: #f5f1ea; font-size: 17px; font-weight: 700; opacity: 0; z-index: 3; }
.row-thumb { width: 84px; height: 54px; object-fit: cover; border-radius: 8px; vertical-align: middle; margin-right: 16px; }
.pcard .stack.fit-contain, .pcard img.fit-contain { object-fit: contain; background: #ffffff; }
"""

    def scene_html(self):
        out = []
        for sc in self.scenes:
            seg, theme = sc["segment"], sc.get("theme", "dark")
            out.append(f'<div id="scene-{seg}" class="clip scene scene-{theme}" '
                       f'data-start="{self.scene_start[seg]:.2f}" '
                       f'data-duration="{self.scene_end[seg] - self.scene_start[seg]:.2f}" '
                       f'data-track-index="0" data-hold></div>')
        for sc in self.scenes:
            seg, layout = sc["segment"], sc["layout"]
            dur = self.scene_end[seg] - self.scene_start[seg]
            if layout == "intro" and self.img_plan.get(seg):
                plan = self.img_plan[seg]
                inner = self.stack_html(self.sid(seg), plan) if len(plan) > 1 else f'<img src="{plan[0][3]}" alt="" />'
                out.append(f'<div id="{self.sid(seg)}-bg" class="clip bg-img" data-start="{self.scene_start[seg]:.2f}" data-duration="{dur:.2f}" data-track-index="1">{inner}</div>')
                out.append(f'<div id="{self.sid(seg)}-shade" class="clip intro-shade" data-start="{self.scene_start[seg]:.2f}" data-duration="{dur:.2f}" data-track-index="1"></div>')
            if layout in ("product", "specs", "bullets", "text") and self.img_plan.get(seg):
                plan = self.img_plan[seg]
                fit_cls = ' class="fit-contain"' if plan[0][4] == "contain" else ""
                inner = self.stack_html(self.sid(seg), plan) if len(plan) > 1 else f'<img id="{self.sid(seg)}-pimg"{fit_cls} src="{plan[0][3]}" alt="" />'
                out.append(f'<div id="{self.sid(seg)}-pcard" class="clip pcard" data-start="{self.scene_start[seg]:.2f}" data-duration="{dur:.2f}" data-track-index="1" data-layout-allow-overflow>{inner}</div>')
                if sc.get("pill"):
                    out.append(f'<div id="{self.sid(seg)}-ppill" class="clip ppill" data-start="{self.scene_start[seg] + 0.4:.2f}" data-duration="{dur - 0.4:.2f}" data-track-index="1">{sc["pill"]}</div>')
            if layout == "recap" and self.img_plan.get(seg):
                plan = self.img_plan[seg]
                inner = self.stack_html(self.sid(seg), plan) if len(plan) > 1 else f'<img src="{plan[0][3]}" alt="" />'
                out.append(f'<div id="{self.sid(seg)}-bg" class="clip ghost-bg" data-start="{self.scene_start[seg]:.2f}" data-duration="{dur:.2f}" data-track-index="1" data-layout-allow-overflow>{inner}</div>')
            if layout == "outro" and self.img_plan.get(seg):
                plan = self.img_plan[seg]
                inner = self.stack_html(self.sid(seg), plan) if len(plan) > 1 else f'<img src="{plan[0][3]}" alt="" />'
                out.append(f'<div id="{self.sid(seg)}-bg" class="clip outro-bg" data-start="{self.scene_start[seg]:.2f}" data-duration="{dur:.2f}" data-track-index="1" data-layout-allow-overflow>{inner}</div>')
        themes = {s["segment"]: s.get("theme", "dark") for s in self.scenes}
        for e in self.els:
            dur = round(self.scene_end[e["scene"]] - e["start"], 2)
            out.append(f'<div id="{e["id"]}" class="clip theme-{themes[e["scene"]]}" '
                       f'data-start="{e["start"]:.2f}" data-duration="{dur:.2f}" '
                       f'data-track-index="2" style="{e["style"]}">{e["html"]}</div>')
        out.append(f'<div id="progress" class="clip" data-start="0" data-duration="{self.total:.2f}" data-track-index="9"></div>')
        out.append(f'<audio id="voice" data-start="0" data-duration="{self.total:.2f}" data-track-index="10" data-volume="1" src="assets/voice.wav"></audio>')
        return "\n      ".join(out)

    def gsap_js(self):
        lines = ['const tl = gsap.timeline({ paused: true });']
        for i, sc in enumerate(self.scenes):
            seg = sc["segment"]
            if i > 0:
                lines.append(f'tl.fromTo("#scene-{seg}", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.35, ease: "power1.out" }}, {self.scene_start[seg]:.2f});')
            dur = self.scene_end[seg] - self.scene_start[seg]
            plan = self.img_plan.get(seg, [])
            sid = self.sid(seg)
            if sc["layout"] in ("product", "specs", "bullets", "text") and plan:
                lines.append(f'tl.fromTo("#{sid}-pcard", {{ opacity: 0, x: 44 }}, {{ opacity: 1, x: 0, duration: 0.6, ease: "power3.out" }}, {self.scene_start[seg] + 0.2:.2f});')
                if sc.get("pill"):
                    lines.append(f'tl.fromTo("#{sid}-ppill", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.5, ease: "power1.out" }}, {self.scene_start[seg] + 0.4:.2f});')
            if len(plan) == 1:
                if sc["layout"] == "intro":
                    lines.append(f'tl.fromTo("#{sid}-bg img", {{ scale: 1 }}, {{ scale: 1.08, duration: {dur:.2f}, ease: "none" }}, {self.scene_start[seg]:.2f});')
                elif sc["layout"] in ("product", "specs", "bullets", "text"):
                    lines.append(f'tl.fromTo("#{sid}-pimg", {{ scale: 1.12, x: -12 }}, {{ scale: 1.12, x: 12, duration: {dur:.2f}, ease: "none" }}, {self.scene_start[seg]:.2f});')
                elif sc["layout"] in ("recap", "outro"):
                    lines.append(f'tl.fromTo("#{sid}-bg img", {{ scale: 1.02 }}, {{ scale: 1.12, duration: {dur:.2f}, ease: "none" }}, {self.scene_start[seg]:.2f});')
            elif len(plan) > 1:
                for i, (t, eff, label, _src, _fit) in enumerate(plan):
                    end = plan[i + 1][0] if i + 1 < len(plan) else self.scene_end[seg]
                    span = max(end - t, 0.5)
                    img = f"#{sid}-img{i}"
                    # slow Ken Burns drift during this image's span (alternating direction)
                    a, b = (1.03, 1.10) if i % 2 == 0 else (1.10, 1.03)
                    if eff != "zoom":
                        lines.append(f'tl.fromTo("{img}", {{ scale: {a} }}, {{ scale: {b}, duration: {span:.2f}, ease: "none" }}, {t:.2f});')
                    if i > 0:
                        prev = f"#{sid}-img{i - 1}"
                        if eff == "slide":
                            lines.append(f'tl.fromTo("{img}", {{ opacity: 0, x: 48 }}, {{ opacity: 1, x: 0, duration: 0.55, ease: "power3.out" }}, {t:.2f});')
                            lines.append(f'tl.to("{prev}", {{ opacity: 0, x: -24, duration: 0.5, ease: "power1.out" }}, {t:.2f});')
                        elif eff == "zoom":
                            lines.append(f'tl.fromTo("{img}", {{ opacity: 0, scale: 0.94 }}, {{ opacity: 1, scale: 1.04, duration: 0.55, ease: "power2.out" }}, {t:.2f});')
                            lines.append(f'tl.to("{prev}", {{ opacity: 0, duration: 0.5, ease: "power1.out" }}, {t + 0.1:.2f});')
                        else:  # crossfade / kenburns
                            lines.append(f'tl.to("{img}", {{ opacity: 1, duration: 0.65, ease: "power1.inOut" }}, {t:.2f});')
                            lines.append(f'tl.to("{prev}", {{ opacity: 0, duration: 0.65, ease: "power1.inOut" }}, {t + 0.15:.2f});')
                    if label:
                        lines.append(f'tl.to("#{sid}-cap{i}", {{ opacity: 1, duration: 0.4, ease: "power1.out" }}, {t + 0.25:.2f});')
                        if i + 1 < len(plan):
                            lines.append(f'tl.to("#{sid}-cap{i}", {{ opacity: 0, duration: 0.3, ease: "power1.out" }}, {end - 0.3:.2f});')
        anims = {
            "rise": ('{ opacity: 0, y: 26 }', '{ opacity: 1, y: 0, duration: 0.55, ease: "power3.out" }'),
            "pop": ('{ opacity: 0, scale: 0.8 }', '{ opacity: 1, scale: 1, duration: 0.45, ease: "back.out(1.7)" }'),
            "card": ('{ opacity: 0, y: 30 }', '{ opacity: 1, y: 0, duration: 0.5, ease: "power3.out" }'),
            "slide": ('{ opacity: 0, x: -36 }', '{ opacity: 1, x: 0, duration: 0.5, ease: "power3.out" }'),
        }
        for e in self.els:
            a, b = anims[e["anim"]]
            lines.append(f'tl.fromTo("#{e["id"]}", {a}, {b}, {e["start"]:.2f});')
        for e in self.els:
            if e["id"].endswith("-sub") and "subscribe" in e["html"].lower():
                lines.append(f'tl.to("#{e["id"]}", {{ scale: 1.07, duration: 0.5, ease: "power1.inOut", yoyo: true, repeat: 3 }}, {e["start"] + 0.6:.2f});')
        lines.append(f'tl.fromTo("#progress", {{ scaleX: 0 }}, {{ scaleX: 1, duration: {self.total:.2f}, ease: "none" }}, 0);')
        lines.append('window.__timelines = window.__timelines || {};')
        lines.append('window.__timelines["main"] = tl;')
        lines.append('tl.seek(0);')
        return "\n      ".join(lines)

    def build(self):
        self.plan_images()
        builders = {"intro": self.build_intro, "product": self.build_product,
                    "specs": self.build_specs, "bullets": self.build_bullets,
                    "text": self.build_text, "recap": self.build_recap, "outro": self.build_outro}
        for sc in self.scenes:
            builders[sc["layout"]](sc, sc["segment"], sc.get("theme", "dark"))
        return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1280, height=720" />
    <script src="assets/gsap.min.js"></script>
    <style>{self.CSS}</style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{self.total:.2f}" data-width="1280" data-height="720">
      {self.scene_html()}
    </div>
    <script>
      {self.gsap_js()}
    </script>
  </body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--project", required=True)
    args = ap.parse_args()

    script = json.load(open(args.script))
    timing = json.load(open(os.path.join(args.work, "scene_starts.json")))
    words = json.load(open(os.path.join(args.work, "words.json")))

    builder = Builder(script, timing["starts"], timing["total"], words)
    html = builder.build()

    os.makedirs(os.path.join(args.project, "assets"), exist_ok=True)
    # template scaffolding
    for name in ("hyperframes.json", "meta.json", "package.json"):
        src = os.path.join(ROOT, "template", name)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(args.project, name))
    for name in ("gsap.min.js", "roboto-400.woff2", "roboto-700.woff2"):
        src = os.path.join(ROOT, "template", "assets", name)
        if not os.path.exists(src):
            raise SystemExit(f"missing {src} — run ./setup.sh first")
        shutil.copy(src, os.path.join(args.project, "assets", name))
    # voice + product images
    shutil.copy(os.path.join(args.work, "voice.wav"), os.path.join(args.project, "assets", "voice.wav"))
    work_assets = os.path.join(args.work, "assets")
    if os.path.isdir(work_assets):
        for name in os.listdir(work_assets):
            shutil.copy(os.path.join(work_assets, name), os.path.join(args.project, "assets", name))

    open(os.path.join(args.project, "index.html"), "w").write(html)
    print(f"index.html written ({len(html)} bytes) -> {args.project}")
    print("--- anchor report ---")
    for r in builder.report:
        print(r)


if __name__ == "__main__":
    main()
