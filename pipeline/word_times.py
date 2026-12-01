#!/usr/bin/env python3
"""Word-level timestamps for a voiceover wav (Whisper small).

The composition builder uses these to make spec cards and chips appear
exactly when the narration mentions them.

Usage: word_times.py --wav work/demo/voice.wav --out work/demo/words.json
"""
import argparse, json, os, subprocess, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default=os.path.join(ROOT, "models", "whisper", "models--Systran--faster-whisper-small", "snapshots"))
    args = ap.parse_args()

    # Decode via ffmpeg to raw float32: some faster-whisper/PyAV combos fail
    # to open wav files directly, the numpy path always works.
    raw = os.path.join(tempfile.gettempdir(), "word-times-16k.raw")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", args.wav,
                    "-ac", "1", "-ar", "16000", "-f", "f32le", raw], check=True)

    import numpy as np
    from faster_whisper import WhisperModel

    model_path = "small"
    if os.path.isdir(args.model):
        if os.path.exists(os.path.join(args.model, "model.bin")):
            model_path = args.model  # direct model directory
        else:
            snaps = [os.path.join(args.model, d) for d in sorted(os.listdir(args.model))
                     if os.path.isdir(os.path.join(args.model, d))]
            if snaps:
                model_path = snaps[0]  # snapshots/<hash> layout from setup.sh
    model = WhisperModel(model_path, device="cpu", compute_type="int8")
    audio = np.fromfile(raw, dtype=np.float32)
    segments, _ = model.transcribe(audio, language="en", word_timestamps=True,
                                   beam_size=1, vad_filter=False)
    words = []
    for seg in segments:
        for w in (seg.words or []):
            words.append({"w": w.word.strip(), "s": round(float(w.start), 3), "e": round(float(w.end), 3)})
    json.dump(words, open(args.out, "w"))
    print(f"words: {len(words)}")


if __name__ == "__main__":
    main()
