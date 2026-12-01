#!/usr/bin/env python3
"""Synthesize the voiceover for a script.json with Kokoro TTS.

Reads segments [{id, text}], synthesizes each one, pads 0.4s between
segments (0.6s tail), concatenates and loudness-normalizes to -16 LUFS.
Writes <out>/voice.wav and <out>/scene_starts.json.

Usage: synth.py --script script.json --out work/demo [--voice af_heart]
"""
import argparse, json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--voice", default=None)
    ap.add_argument("--models", default=os.path.join(ROOT, "models"))
    args = ap.parse_args()

    script = json.load(open(args.script))
    voice = args.voice or script.get("voice", "af_heart")
    os.makedirs(args.out, exist_ok=True)
    audio_dir = os.path.join(args.out, "audio")
    os.makedirs(audio_dir, exist_ok=True)

    import soundfile as sf
    from kokoro_onnx import Kokoro

    kokoro = Kokoro(os.path.join(args.models, "kokoro-v1.0.onnx"),
                    os.path.join(args.models, "voices-v1.0.bin"))

    segments = script["segments"]
    starts, t = {}, 0.0
    padded = []
    for i, seg in enumerate(segments):
        samples, sr = kokoro.create(seg["text"], voice=voice, speed=1.0, lang="en-us")
        raw = os.path.join(audio_dir, f"{seg['id']}.wav")
        sf.write(raw, samples, sr)
        dur = len(samples) / sr
        pad = 0.6 if i == len(segments) - 1 else 0.4
        starts[seg["id"]] = round(t, 3)
        out = os.path.join(audio_dir, f"{seg['id']}-padded.wav")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw,
                        "-af", f"apad,atrim=0:{dur + pad:.3f}", "-ar", "48000", out], check=True)
        padded.append(out)
        t += dur + pad
        print(f"{seg['id']}: {dur:.1f}s")

    concat_list = os.path.join(audio_dir, "concat.txt")
    with open(concat_list, "w") as f:
        for p in padded:
            f.write(f"file '{os.path.abspath(p)}'\n")
    raw_concat = os.path.join(audio_dir, "voice-raw.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
                    "-i", concat_list, "-c:a", "pcm_s16le", raw_concat], check=True)
    voice_wav = os.path.join(args.out, "voice.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw_concat,
                    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", voice_wav], check=True)

    json.dump({"starts": starts, "total": round(t, 3)},
              open(os.path.join(args.out, "scene_starts.json"), "w"), indent=1)
    print(f"voice.wav ready: {t:.1f}s total")


if __name__ == "__main__":
    main()
