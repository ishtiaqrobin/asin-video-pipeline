#!/usr/bin/env python3
"""Setup helper shared by setup.sh / setup.bat.

Downloads the Whisper small model (if missing) and runs a Kokoro smoke
synthesis so a broken install fails loudly during setup, not mid-video.
"""
import os, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def whisper_ready():
    base = os.path.join(ROOT, "models", "whisper")
    for dirpath, _dirs, files in os.walk(base):
        if "model.bin" in files:
            return True
    return False


def main():
    if not whisper_ready():
        from faster_whisper import WhisperModel
        WhisperModel("small", device="cpu", compute_type="int8",
                     download_root=os.path.join(ROOT, "models", "whisper"))
    print("whisper small ok")

    import soundfile as sf
    from kokoro_onnx import Kokoro
    kokoro = Kokoro(os.path.join(ROOT, "models", "kokoro-v1.0.onnx"),
                    os.path.join(ROOT, "models", "voices-v1.0.bin"))
    samples, sr = kokoro.create("Setup complete. The voice pipeline is working.",
                                voice="af_heart", speed=1.0, lang="en-us")
    out = os.path.join(tempfile.gettempdir(), "asin-pipeline-smoke.wav")
    sf.write(out, samples, sr)
    print(f"kokoro ok: {len(samples) / sr:.1f}s of audio")


if __name__ == "__main__":
    main()
