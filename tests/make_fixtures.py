#!/usr/bin/env python3
"""Regenerate the local test fixtures used by the verification scripts.

The fixtures are small, synthetic media files and are **not committed** to git (media files are
ignored by ``.gitignore``).  Run this script once after cloning if you want to execute the
verification scripts (``smoke_test.py``, ``verify_ui.py``, ``verify_upgrade.py``)::

    python -m pip install edge-tts       # optional, only needed for this generator
    python tests\\make_fixtures.py        # writes tests/fixtures/*

What is generated
-----------------
* ``silence_3s.wav``    3 s of digital silence (stdlib ``wave``; no dependencies)
* ``voice_note_en.mp3`` English neural TTS (Edge ``en-US-AriaNeural``, ~40 s)
* ``voice_note_fa.mp3`` Persian neural TTS (Edge ``fa-IR-DilaraNeural``, ~24 s)
* ``video_en.mp4``      H.264 solid-colour 1280x720 video + AAC audio from ``voice_note_en.mp3``
* ``video_fa.mkv``      H.264 ``testsrc2`` 1280x720 video + AAC audio from ``voice_note_fa.mp3``

Requires ``ffmpeg``/``ffprobe`` (same resolution rules as ``transcribe.py``: ``--ffmpeg``,
``$FFMPEG_BIN``, PATH, ``C:\\bin\\ffmpeg.exe``) and, for the voice notes, the optional
``edge-tts`` package plus network access to the Edge speech service.
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
import subprocess
import sys
import wave
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

VOICE_EN = "en-US-AriaNeural"
VOICE_FA = "fa-IR-DilaraNeural"

TEXT_EN = (
    "Hello and welcome to this local transcription test. Today we are testing the tiny ASR "
    "speech recognition pipeline on a real recording. The audio is converted to 16 kHz mono "
    "PCM, then decoded in full context with a four-beam second pass. "
    "The system produces punctuation, capitalization, and paragraph breaks automatically. "
    "Each word also carries start and end timestamps, which we use to generate a subtitle "
    "file. If you can read this text after the first pass, the end-to-end pipeline is "
    "working correctly."
)

TEXT_FA = (
    "سلام. به آزمایش محلی رونویسی گفتار خوش آمدید. امروز مدل تینی از آن را روی یک فایل سوتی "
    "واقعی آزمایش می‌کنیم. صدا به فرمت مناسب تبدیل می‌شود و سپس متن با علائم نگارشی و "
    "زمان‌بندی کلمات تولید می‌شود. اگر این متن را به درستی می‌خوانید، همه چیز درست کار می‌کند. "
    "از توجه شما سپاسگزارم."
)


def find_ffmpeg(explicit: str | None = None) -> str:
    """Locate ffmpeg the same way as the app (argument, env var, PATH, C:\\bin)."""
    import os

    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    if os.environ.get("FFMPEG_BIN"):
        candidates.append(os.environ["FFMPEG_BIN"])
    on_path = shutil.which("ffmpeg")
    if on_path:
        candidates.append(on_path)
    candidates.append(r"C:\bin\ffmpeg.exe")
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise SystemExit("[error] ffmpeg was not found (set FFMPEG_BIN or pass --ffmpeg PATH).")


def run(cmd: list[str]) -> None:
    print("  $", " ".join(str(c) for c in cmd))
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise SystemExit(f"[error] command failed ({proc.returncode}):\n{proc.stderr[-1500:]}")


def make_silence(path: Path) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * (16000 * 3))
    print(f"  wrote {path.name} ({path.stat().st_size} bytes)")


async def _tts(text: str, voice: str, out: Path) -> None:
    try:
        import edge_tts  # type: ignore
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise SystemExit("[error] edge-tts is required for the voice notes: python -m pip install edge-tts") from exc
    await edge_tts.Communicate(text, voice).save(str(out))


def make_voice(text: str, voice: str, out: Path) -> None:
    asyncio.run(_tts(text, voice, out))
    if not out.is_file() or out.stat().st_size < 1000:
        raise SystemExit(f"[error] TTS produced no audio for {out.name}")
    print(f"  wrote {out.name} ({out.stat().st_size} bytes, voice {voice})")


def make_video(ffmpeg: str, audio: Path, out: Path, source_filter: str) -> None:
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-f", "lavfi", "-i", source_filter,
        "-i", str(audio),
        "-shortest",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        str(out),
    ]
    run(cmd)
    print(f"  wrote {out.name} ({out.stat().st_size} bytes)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic test fixtures into tests/fixtures/.")
    parser.add_argument("--out-dir", default=str(FIXTURES_DIR), help="Output directory (default: tests/fixtures)")
    parser.add_argument("--force", action="store_true", help="Overwrite existing fixture files")
    parser.add_argument("--ffmpeg", default=None, help="Path to ffmpeg.exe (default: auto-detect)")
    parser.add_argument("--skip-tts", action="store_true", help="Only (re)create the video files from existing voice notes")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = find_ffmpeg(args.ffmpeg)

    silence = out_dir / "silence_3s.wav"
    en_mp3 = out_dir / "voice_note_en.mp3"
    fa_mp3 = out_dir / "voice_note_fa.mp3"
    en_mp4 = out_dir / "video_en.mp4"
    fa_mkv = out_dir / "video_fa.mkv"

    def wanted(path: Path) -> bool:
        return args.force or not path.is_file()

    print(f"Fixtures -> {out_dir}")
    if wanted(silence):
        make_silence(silence)
    else:
        print(f"  keep {silence.name} (already exists; use --force to overwrite)")

    if args.skip_tts:
        for p in (en_mp3, fa_mp3):
            if not p.is_file():
                raise SystemExit(f"[error] --skip-tts needs an existing {p.name}")
    else:
        if wanted(en_mp3):
            make_voice(TEXT_EN, VOICE_EN, en_mp3)
        else:
            print(f"  keep {en_mp3.name} (already exists; use --force to overwrite)")
        if wanted(fa_mp3):
            make_voice(TEXT_FA, VOICE_FA, fa_mp3)
        else:
            print(f"  keep {fa_mp3.name} (already exists; use --force to overwrite)")

    if wanted(en_mp4):
        make_video(ffmpeg, en_mp3, en_mp4, "color=c=0x1b2440:s=1280x720:r=25")
    else:
        print(f"  keep {en_mp4.name} (already exists; use --force to overwrite)")
    if wanted(fa_mkv):
        make_video(ffmpeg, fa_mp3, fa_mkv, "testsrc2=s=1280x720:r=25")
    else:
        print(f"  keep {fa_mkv.name} (already exists; use --force to overwrite)")

    print("Done. Run:  python smoke_test.py  &&  python verify_ui.py  &&  python verify_upgrade.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
