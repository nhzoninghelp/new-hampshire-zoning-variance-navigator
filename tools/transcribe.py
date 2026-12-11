"""Transcribe a meeting recording on this computer into an SRT file (optional tool).

Usage: <reading-tools python> transcribe.py RECORDING OUT.srt --data PLUGIN_DATA_DIR
                                            [--model base.en] [--start HH:MM:SS] [--end HH:MM:SS]
                                            [--offset HH:MM:SS]

--start/--end transcribe only part of the recording. --offset is for a recording that is an
excerpt of a longer meeting: it is added to every time, so the SRT shows positions in the full
meeting video (an excerpt that begins 2:28:00 into the meeting: --offset 02:28:00).

Needs the transcription extras (setup_reading_tools.py DATA_DIR --transcription). The speech
model is downloaded once from Hugging Face into DATA_DIR/models (base.en is about 140 MB) and
nothing else leaves the computer. Times in the SRT are positions in the full recording, so a
[[vid:hh:mm:ss "..."]] citation matches the video. The result is a machine transcript: words
can be wrong and speakers are not identified.
"""

import sys
import time
from pathlib import Path


def hms(t):
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def secs(s):
    parts = [float(x) for x in s.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def arg(args, name, default=None):
    return args[args.index(name) + 1] if name in args else default


def main():
    args = sys.argv[1:]
    if len(args) < 2 or "--data" not in args:
        sys.exit(__doc__)
    src, out = Path(args[0]).expanduser(), Path(args[1]).expanduser()
    data = Path(arg(args, "--data")).expanduser()
    model_name = arg(args, "--model", "base.en")
    start = secs(arg(args, "--start", "0"))
    end = secs(arg(args, "--end")) if "--end" in args else None
    offset = secs(arg(args, "--offset", "0"))
    if not src.exists():
        sys.exit(f"Recording not found: {src}")
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit("Transcription is not installed. Run: python3 setup_reading_tools.py DATA_DIR --transcription")

    models = data / "models"
    models.mkdir(parents=True, exist_ok=True)
    print(f"Loading model {model_name} (downloaded once into {models}) ...", flush=True)
    model = WhisperModel(model_name, device="cpu", compute_type="int8", download_root=str(models))

    clip = {"clip_timestamps": [start] + ([end] if end else [])} if (start or end) else {}
    segments, info = model.transcribe(str(src), language="en", vad_filter=True, beam_size=1, **clip)
    if start >= info.duration:
        sys.exit(f"--start is past the end of the recording ({hms(info.duration)[:8]} long). If this file is an "
                 f"excerpt of a longer meeting, give times within the file and use --offset.")
    end = min(end, info.duration) if end else None
    total = (end or info.duration) - start
    t0, n, lines = time.time(), 0, []
    for seg in segments:
        if end and seg.start >= end:
            break
        n += 1
        lines.append(f"{n}\n{hms(seg.start + offset)} --> {hms(seg.end + offset)}\n{seg.text.strip()}\n")
        done = min(1.0, (seg.end - start) / total) if total > 0 else 1.0
        print(f"\r{done:5.1%} transcribed, {time.time() - t0:,.0f} s elapsed", end="", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not lines:
        sys.exit("No speech found in that part of the recording; nothing written.")
    out.write_text("\n".join(lines), "utf-8")
    print(f"\n{n} segments written to {out}. Machine transcript: check quotes against the video.")


if __name__ == "__main__":
    main()
