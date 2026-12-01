# Third-party components

This pipeline orchestrates open-source tools; it does not redistribute their
code or model weights. `setup.sh` downloads them from their official sources.

| Component | Used for | License | Source |
|---|---|---|---|
| HyperFrames (HeyGen) | HTML → MP4 rendering | Apache-2.0 | https://github.com/heygen-com/hyperframes |
| Kokoro-82M model + voices (hexgrad) | Text-to-speech weights | Apache-2.0 | https://huggingface.co/hexgrad/Kokoro-82M |
| kokoro-onnx (thewh1teagle) | ONNX export + Python wrapper | MIT (wrapper), Apache-2.0 (weights) | https://github.com/thewh1teagle/kokoro-onnx |
| espeak-ng | Phonemization for Kokoro | GPL-3.0-or-later | https://github.com/espeak-ng/espeak-ng |
| faster-whisper / Whisper small | Word timestamps, verification | MIT | https://github.com/SYSTRAN/faster-whisper |
| GSAP | Animation | GSAP standard license (free core) | https://gsap.com |
| Roboto | Typeface | Apache-2.0 | https://fonts.google.com/specimen/Roboto |
| ffmpeg | Audio processing, chapters | LGPL-2.1+ / GPL (build-dependent) | https://ffmpeg.org |

Notes:

- espeak-ng and ffmpeg are invoked as external system tools; no GPL code is
  included in this repository.
- Model files are downloaded at setup time into `models/` (gitignored) and
  are never committed.
- Videos produced with this pipeline are the property of their creators.
  Product names and trademarks belong to their respective owners; example
  scripts are editorial content, not endorsements.
