#!/usr/bin/env python3
"""End-to-end local TinyASR transcription for video and audio files.

Pipeline:
  1. ffmpeg extracts the first audio stream to a temporary 16 kHz / mono / 16-bit PCM WAV.
  2. TinyASR (full-context second-pass decoder, int4 .tzf + Silero VAD + tinypar) transcribes it.
     With --lang auto, tinylid picks the spoken language first (speech-only via Silero VAD).
  3. Outputs <basename>.txt (punctuated, paragraph-formatted), <basename>.srt (subtitle cues
     built from word timestamps) and <basename>.json (raw words + metadata) into --output-dir.

Only the Python standard library is required (ctypes wrapper in tinyasr_wrapper.py).
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from array import array
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

from tinyasr_wrapper import (
    DEFAULT_BEAM,
    SAMPLE_RATE,
    TinyASR,
    TinyAsrError,
)

BASE_DIR = Path(__file__).resolve().parent

# Feed 10 s of audio at a time to tinyasr_file_push (bounded memory for long files).
FEED_CHUNK_SAMPLES = 10 * SAMPLE_RATE
# tinylid_detect only looks at the first 30 s of audio.
LID_MAX_SAMPLES = 30 * SAMPLE_RATE

# Models that are inflated automatically from tinyasr_repo/models/*.gz when ./models is empty.
DEFAULT_MODEL_STEMS = ("en-fa", "fa")
# Tie-break order when several multi-language models mention the same language in their filename.
PREFERRED_MODEL_STEMS = DEFAULT_MODEL_STEMS

# Language aliases accepted on the command line.
LANG_ALIASES = {
    "english": "en",
    "eng": "en",
    "persian": "fa",
    "farsi": "fa",
    "fas": "fa",
    "per": "fa",
}

# SRT cue shaping limits.
SRT_MAX_WORDS = 12
SRT_MAX_CHARS = 84
SRT_MAX_DURATION = 6.0
SRT_PAUSE_GAP = 0.8
SRT_MIN_DURATION = 0.8

_SENTENCE_END_RE = re.compile(r"[.!?…؟۔।]+[\"'”’»)\]]*$")


# --------------------------------------------------------------------------- #
# Small utilities
# --------------------------------------------------------------------------- #

def normalize_lang(raw: str) -> str:
    """Normalize a --lang value (aliases, case, underscores)."""
    token = raw.strip().lower().replace("_", "-")
    if token == "auto":
        return "auto"
    return LANG_ALIASES.get(token, token)


def _match_language(requested: str, languages: Sequence[str]) -> Optional[str]:
    """Return the model's own code matching *requested* (exact first, then base language)."""
    req = requested.strip().lower().replace("_", "-")
    for code in languages:
        if code.strip().lower().replace("_", "-") == req:
            return code
    if "-" not in req:
        for code in languages:
            if code.strip().lower().replace("_", "-").split("-", 1)[0] == req:
                return code
    return None


def model_stem(path: Path) -> str:
    """'en-fa.tzf.gz' -> 'en-fa'."""
    name = path.name
    lower = name.lower()
    for suffix in (".gz", ".tzf"):
        if lower.endswith(suffix):
            name = name[: -len(suffix)]
            lower = name.lower()
    return name


def model_hint_languages(path: Path) -> list[str]:
    """Language codes suggested by a model filename, e.g. 'en-fa.tzf' -> ['en', 'fa']."""
    return [tok for tok in model_stem(path).lower().split("-") if tok]


def inflate_gz(src: Path, dst: Path) -> Path:
    """Stream-decompress *src* (.gz) to *dst* atomically and return *dst*."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + ".part")
    print(f"[models] inflating {src.name} -> {dst}", file=sys.stderr)
    try:
        with gzip.open(src, "rb") as f_in, open(part, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out, length=1 << 20)
        os.replace(part, dst)
    except Exception:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    return dst


def ensure_model_file(models_dir: Path, repo_models_dir: Path, filename: str) -> Path:
    """Return models_dir/filename, inflating it from a nearby .gz if necessary."""
    target = models_dir / filename
    if target.is_file():
        return target
    for source_dir in (models_dir, repo_models_dir):
        gz = source_dir / (filename + ".gz")
        if gz.is_file():
            return inflate_gz(gz, target)
    raise FileNotFoundError(
        f"required model '{filename}' not found in {models_dir} or {repo_models_dir} "
        f"(expected {filename} or {filename}.gz)."
    )


def ensure_asr_models(models_dir: Path, repo_models_dir: Path) -> list[Path]:
    """List available .tzf models, inflating default ones from the repo on first use."""
    tzfs = sorted(models_dir.glob("*.tzf"))
    if tzfs:
        return tzfs
    for stem in DEFAULT_MODEL_STEMS:
        gz = repo_models_dir / f"{stem}.tzf.gz"
        target = models_dir / f"{stem}.tzf"
        if gz.is_file() and not target.exists():
            inflate_gz(gz, target)
    tzfs = sorted(models_dir.glob("*.tzf"))
    if not tzfs:
        gz_files = sorted(repo_models_dir.glob("*.tzf.gz"))
        if len(gz_files) == 1:
            target = models_dir / (gz_files[0].name[:-3])
            inflate_gz(gz_files[0], target)
            tzfs = [target]
    if not tzfs:
        raise FileNotFoundError(
            f"no TinyASR recognizer models (*.tzf) found in {models_dir}. "
            f"Copy/inflate a model from {repo_models_dir} (e.g. en-fa.tzf.gz or fa.tzf.gz) "
            "or pass --models-dir."
        )
    return tzfs


def maybe_inflate_for_language(
    lang: str, tzfs: Sequence[Path], models_dir: Path, repo_models_dir: Path
) -> list[Path]:
    """Make sure the best model for *lang* is inflated and available.

    Rules (keeps disk usage bounded on a full repo clone):
      1. A dedicated '<lang>.tzf' is inflated from the repo's '<lang>.tzf.gz' if missing, so it
         wins over multi-language models.
      2. If any already-inflated model lists *lang* in its filename, nothing else is inflated.
      3. Otherwise only the single best-matching '.tzf.gz' from the repo is inflated.
    """
    if lang == "auto":
        return list(tzfs)
    existing = list(tzfs)

    exact_target = models_dir / f"{lang}.tzf"
    exact_gz = repo_models_dir / f"{lang}.tzf.gz"
    if not exact_target.exists() and exact_gz.is_file():
        try:
            inflate_gz(exact_gz, exact_target)
            existing = sorted(models_dir.glob("*.tzf"))
        except OSError:
            pass
    if any(lang in model_hint_languages(p) for p in existing):
        return existing

    def pref(stem: str) -> int:
        return PREFERRED_MODEL_STEMS.index(stem) if stem in PREFERRED_MODEL_STEMS else len(PREFERRED_MODEL_STEMS)

    gz_matches = [
        g
        for g in repo_models_dir.glob("*.tzf.gz")
        if lang in model_hint_languages(g) and not (models_dir / (model_stem(g) + ".tzf")).exists()
    ]
    gz_matches.sort(key=lambda g: (pref(model_stem(g).lower()), g.name.lower()))
    if gz_matches:
        target = models_dir / (model_stem(gz_matches[0]) + ".tzf")
        try:
            inflate_gz(gz_matches[0], target)
            return sorted(models_dir.glob("*.tzf"))
        except OSError:
            pass
    return existing


def prepare_explicit_model(model_arg: str, models_dir: Path, repo_models_dir: Path) -> Path:
    """Resolve --model (path, model name, or .gz archive) to an uncompressed .tzf path."""
    direct = Path(model_arg).expanduser()
    if direct.is_file():
        path = direct.resolve()
    else:
        candidates = [
            models_dir / model_arg,
            models_dir / f"{model_arg}.tzf",
            models_dir / f"{model_arg}.tzf.gz",
            repo_models_dir / model_arg,
            repo_models_dir / f"{model_arg}.tzf.gz",
        ]
        path = next((c for c in candidates if c.is_file()), None)  # type: ignore[assignment]
        if path is None:
            raise FileNotFoundError(
                f"--model {model_arg!r} not found (looked in {models_dir} and {repo_models_dir})."
            )
    if path.name.lower().endswith(".gz"):
        target = models_dir / (model_stem(path) + ".tzf")
        if not target.exists():
            inflate_gz(path, target)
        path = target
    return path


# --------------------------------------------------------------------------- #
# ffmpeg extraction and WAV reading
# --------------------------------------------------------------------------- #

def find_ffmpeg(explicit: Optional[str] = None) -> str:
    """Locate the ffmpeg executable (explicit flag, $FFMPEG_BIN, PATH, common Windows path)."""
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    env_bin = os.environ.get("FFMPEG_BIN")
    if env_bin:
        candidates.append(env_bin)
    which = shutil.which("ffmpeg")
    if which:
        candidates.append(which)
    if os.name == "nt":
        candidates.extend(
            [
                r"C:\bin\ffmpeg.exe",
                r"C:\ffmpeg\bin\ffmpeg.exe",
                r"C:\ProgramData\chocolatey\bin\ffmpeg.exe",
            ]
        )
    for candidate in candidates:
        p = Path(candidate)
        if p.is_file():
            return str(p)
        found = shutil.which(candidate)
        if found:
            return found
    raise FileNotFoundError(
        "ffmpeg was not found. Install ffmpeg and put it on PATH, set FFMPEG_BIN, "
        "or pass --ffmpeg <path-to-ffmpeg>."
    )


def extract_audio(ffmpeg: str, input_path: Path, wav_path: Path) -> None:
    """Extract the first audio stream to 16 kHz mono 16-bit PCM WAV with ffmpeg."""
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel", "error",
        "-nostdin",
        "-y",
        "-i", str(input_path),
        "-map", "0:a:0",
        "-vn", "-sn", "-dn",
        "-ac", "1",
        "-ar", str(SAMPLE_RATE),
        "-c:a", "pcm_s16le",
        "-f", "wav",
        str(wav_path),
    ]
    proc = subprocess.run(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace"
    )
    if proc.returncode != 0 or not wav_path.is_file() or wav_path.stat().st_size == 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(
            f"ffmpeg failed to extract audio from '{input_path}' (exit code {proc.returncode}): "
            f"{detail[-1500:] or 'no details'}"
        )


def wav_info(wav_path: Path) -> dict[str, int]:
    """Validate the extracted WAV and return its format parameters."""
    with wave.open(str(wav_path), "rb") as w:
        info = {
            "channels": w.getnchannels(),
            "sample_width": w.getsampwidth(),
            "rate": w.getframerate(),
            "nframes": w.getnframes(),
        }
    if info["channels"] != 1 or info["sample_width"] != 2 or info["rate"] != SAMPLE_RATE:
        raise RuntimeError(f"unexpected WAV format from ffmpeg: {info}")
    return info


def _pcm16_bytes_to_f32(raw: bytes) -> array:
    """Convert little-endian signed 16-bit PCM bytes to float32 samples in [-1, 1]."""
    pcm = array("h")
    pcm.frombytes(raw)
    if sys.byteorder == "big":
        pcm.byteswap()
    return array("f", (s / 32768.0 for s in pcm))


def iter_wav_chunks(wav_path: Path, chunk_samples: int = FEED_CHUNK_SAMPLES) -> Iterator[array]:
    """Yield float32 mono 16 kHz chunks from the extracted 16-bit PCM WAV."""
    with wave.open(str(wav_path), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != SAMPLE_RATE:
            raise RuntimeError(
                f"unexpected WAV format: channels={w.getnchannels()}, "
                f"width={w.getsampwidth()}, rate={w.getframerate()}"
            )
        remaining = w.getnframes()
        frame_bytes = 2  # mono s16
        while remaining > 0:
            n = min(chunk_samples, remaining)
            raw = w.readframes(n)
            if not raw:
                break
            actual = len(raw) // frame_bytes
            remaining -= actual
            if actual <= 0:
                break
            yield _pcm16_bytes_to_f32(raw)


def read_wav_head(wav_path: Path, max_samples: int) -> array:
    """Read at most *max_samples* float32 samples from the start of the WAV (for tinylid)."""
    with wave.open(str(wav_path), "rb") as w:
        n = min(w.getnframes(), max_samples)
        raw = w.readframes(n) if n > 0 else b""
    if not raw:
        return array("f")
    return _pcm16_bytes_to_f32(raw)


# --------------------------------------------------------------------------- #
# Model selection
# --------------------------------------------------------------------------- #

def pick_model_for_language(
    tiny: TinyASR,
    tzfs: Sequence[Path],
    lang: str,
    vad_path: Path,
    para_path: Optional[Path],
    threads: int,
    models_dir: Path,
    repo_models_dir: Path,
) -> tuple[Path, Any, list[str], str, float]:
    """Load and return the best available model for *lang*.

    Preference: a dedicated '<lang>.tzf', then a multi-language model whose filename lists
    *lang*, then any other model that actually reports supporting *lang*.
    Returns ``(model_path, models, languages, resolved_lang_code, load_seconds)``.
    """
    candidates = maybe_inflate_for_language(lang, tzfs, models_dir, repo_models_dir)

    def rank(p: Path) -> tuple[int, str]:
        stem = model_stem(p).lower()
        if stem == lang:
            return (0, p.name.lower())
        if lang in model_hint_languages(p):
            return (1, p.name.lower())
        return (2, p.name.lower())

    problems: list[str] = []
    for path in sorted(candidates, key=rank):
        started = time.perf_counter()
        try:
            models = tiny.load_models(path, vad_path, para_path, threads=threads)
        except TinyAsrError as exc:
            problems.append(f"{path.name}: {exc}")
            continue
        load_sec = time.perf_counter() - started
        languages = models.languages()
        resolved = _match_language(lang, languages)
        if resolved is not None:
            return path, models, languages, resolved, load_sec
        problems.append(f"{path.name} supports only: {', '.join(languages)}")
        models.free()

    available = ", ".join(p.name for p in candidates) or "none"
    raise TinyAsrError(
        f"no available model supports language {lang!r}. "
        f"Models in {models_dir}: {available}. "
        + ("; ".join(problems) if problems else "")
    )


# --------------------------------------------------------------------------- #
# Text, SRT and JSON output helpers
# --------------------------------------------------------------------------- #

def _is_break_word(word: dict[str, Any]) -> bool:
    return word.get("text") in ("\n", "\n\n")


def _join_word_texts(words: Sequence[dict[str, Any]]) -> str:
    """Join word dicts honoring the C API 'join' flag (no space before joined words)."""
    out = ""
    for w in words:
        text = str(w.get("text", "")).replace("\r", " ").replace("\n", " ").strip()
        if not text:
            continue
        if not out:
            out = text
        elif w.get("join"):
            out += text
        else:
            out += " " + text
    return out


def format_text(words: Sequence[dict[str, Any]]) -> tuple[str, list[str]]:
    """Build clean punctuated text with paragraphs from the word stream.

    tinypar emits break markers as words with text '\\n' (line break) or '\\n\\n' (paragraph
    break) and join=true. Consecutive breaks collapse; leading/trailing breaks are dropped.
    """
    out: list[str] = []
    pending_break = ""
    has_text = False
    for word in words:
        text = str(word.get("text", ""))
        if text in ("\n", "\n\n"):
            pending_break = "\n\n" if ("\n\n" == text or pending_break == "\n\n") else "\n"
            continue
        if not text:
            continue
        if has_text:
            if pending_break:
                out.append(pending_break)
            elif not word.get("join"):
                out.append(" ")
        out.append(text)
        has_text = True
        pending_break = ""
    full_text = "".join(out).strip()
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", full_text) if p.strip()]
    return full_text, paragraphs


def build_srt_cues(
    words: Sequence[dict[str, Any]],
    max_words: int = SRT_MAX_WORDS,
    max_chars: int = SRT_MAX_CHARS,
    max_duration: float = SRT_MAX_DURATION,
    pause_gap: float = SRT_PAUSE_GAP,
    min_duration: float = SRT_MIN_DURATION,
) -> list[dict[str, Any]]:
    """Group word timestamps into readable subtitle cues.

    A cue ends at sentence punctuation, a tinypar line/paragraph break, a pause longer than
    *pause_gap*, or when it would exceed *max_words* / *max_chars* / *max_duration*.
    """
    raw: list[dict[str, Any]] = []
    cur: list[dict[str, Any]] = []
    cur_chars = 0

    def flush() -> None:
        nonlocal cur, cur_chars
        if cur:
            text = _join_word_texts(cur).strip()
            if text:
                start = min(float(w.get("start", 0.0)) for w in cur)
                end = max(float(w.get("end", 0.0)) for w in cur)
                raw.append({"start": max(0.0, start), "end": max(0.0, end), "text": text})
        cur = []
        cur_chars = 0

    for word in words:
        if _is_break_word(word):
            flush()
            continue
        text = str(word.get("text", "")).replace("\r", " ").replace("\n", " ").strip()
        if not text:
            continue
        w_start = max(0.0, float(word.get("start", 0.0)))
        w_end = max(w_start, float(word.get("end", w_start)))
        if cur:
            first_start = float(cur[0].get("start", 0.0))
            prev_end = float(cur[-1].get("end", cur[-1].get("start", 0.0)))
            added = len(text) + (0 if word.get("join") else 1)
            too_many = len(cur) >= max_words
            too_long = (cur_chars + added) > max_chars
            too_wide = (w_end - first_start) > max_duration
            pause = (w_start - prev_end) > pause_gap
            if too_many or too_long or too_wide or pause:
                flush()
        cur_chars += len(text) + (0 if (word.get("join") or not cur) else 1)
        cur.append(word)
        if _SENTENCE_END_RE.search(text):
            flush()
    flush()

    # Integer-millisecond timing cleanup: minimum display time, never overlap the next cue.
    n = len(raw)
    if n == 0:
        return []
    starts = [max(0, int(round(c["start"] * 1000))) for c in raw]
    ends = [max(0, int(round(c["end"] * 1000))) for c in raw]
    min_ms = int(round(min_duration * 1000))
    cues: list[dict[str, Any]] = []
    for i, cue in enumerate(raw):
        start = starts[i]
        end = max(ends[i], start + 50)
        next_start = starts[i + 1] if i + 1 < n else None
        if end - start < min_ms:
            target = start + min_ms
            if next_start is None or target <= next_start:
                end = target
            elif next_start > start:
                end = next_start
        if next_start is not None and end > next_start:
            end = next_start if next_start > start else start + 50
        cues.append(
            {
                "index": i + 1,
                "start": start / 1000.0,
                "end": end / 1000.0,
                "text": cue["text"],
            }
        )
    return cues


def srt_timestamp(seconds: float) -> str:
    """Format seconds as SRT 'HH:MM:SS,mmm'."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def format_srt(cues: Sequence[dict[str, Any]]) -> str:
    """Render cues as an SRT document (empty string when there are no cues)."""
    blocks: list[str] = []
    for i, cue in enumerate(cues, start=1):
        text = str(cue["text"]).replace("\r", " ").replace("\n", " ").strip()
        blocks.append(
            f"{i}\n{srt_timestamp(cue['start'])} --> {srt_timestamp(cue['end'])}\n{text}\n"
        )
    return "\n".join(blocks)


def write_text(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")


# --------------------------------------------------------------------------- #
# Main pipeline
# --------------------------------------------------------------------------- #

def build_epilog() -> str:
    return (
        "examples:\n"
        "  python transcribe.py --input voice_note.ogg --lang en\n"
        "  python transcribe.py --input video.mp4 --lang en --output-dir output\n"
        "  python transcribe.py --input voice_note_fa.ogg --lang fa\n"
        "  python transcribe.py --input video_fa.mp4 --lang auto --beam 4\n"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="transcribe.py",
        description=(
            "Transcribe a video or audio file locally with TinyASR: full-context second-pass "
            "decoding (beam 4), punctuation, paragraphs, word timestamps, TXT/SRT/JSON output."
        ),
        epilog=build_epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--input", required=True, help="Path to a video or audio file (.mp4, .mkv, .mp3, .wav, .ogg, ...)."
    )
    parser.add_argument(
        "--lang",
        default="auto",
        help=(
            "Language/model selection: 'en' (English), 'fa' (Persian/Farsi), or 'auto' "
            "(detect with tinylid); aliases 'english', 'persian', 'farsi' are accepted. Default: auto."
        ),
    )
    parser.add_argument(
        "--output-dir",
        default="./output",
        help="Directory for <basename>.txt, <basename>.srt and <basename>.json. Default: ./output",
    )
    parser.add_argument(
        "--beam",
        type=int,
        default=DEFAULT_BEAM,
        help=f"Beam width of the full-context second-pass decoder (1 = greedy/fastest). Default: {DEFAULT_BEAM}",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Optional explicit recognizer model: a .tzf/.tzf.gz path or a name in --models-dir (e.g. 'fa' or 'en-fa.tzf').",
    )
    parser.add_argument(
        "--models-dir",
        default=None,
        help="Directory containing decompressed models (default: ./models next to transcribe.py).",
    )
    parser.add_argument(
        "--lib",
        default=None,
        help="Path to the tinyasr shared library (default: tinyasr_repo/target/release/tinyasr.dll, or $TINYASR_LIB).",
    )
    parser.add_argument(
        "--ffmpeg",
        default=None,
        help="Path to the ffmpeg executable (default: $FFMPEG_BIN, then PATH).",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=0,
        help="Worker threads for tinyasr / tinylid (0 or 1 = calling thread only). Default: 0",
    )
    parser.add_argument(
        "--no-para",
        action="store_true",
        help="Disable the tinypar paragraph/line-break model (no \\n / \\n\\n breaks, one flat paragraph).",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Do not print the benchmark report (output files are still written).",
    )
    return parser


def transcribe_file(args: argparse.Namespace) -> int:
    t_start = time.perf_counter()

    if args.beam < 1:
        raise ValueError("--beam must be >= 1")
    if args.threads < 0:
        raise ValueError("--threads must be >= 0")

    input_path = Path(args.input).expanduser().resolve()
    if not input_path.is_file():
        raise FileNotFoundError(f"input file not found: {input_path}")

    requested = normalize_lang(args.lang)
    models_dir = (
        Path(args.models_dir).expanduser().resolve() if args.models_dir else (BASE_DIR / "models")
    )
    repo_models_dir = BASE_DIR / "tinyasr_repo" / "models"
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    basename = input_path.stem

    ffmpeg = find_ffmpeg(args.ffmpeg)
    vad_path = ensure_model_file(models_dir, repo_models_dir, "silero_vad.onnx")
    para_path = None if args.no_para else ensure_model_file(models_dir, repo_models_dir, "tinypar.tpar")
    tzfs = ensure_asr_models(models_dir, repo_models_dir)
    explicit_model = (
        prepare_explicit_model(args.model, models_dir, repo_models_dir) if args.model else None
    )

    tiny = TinyASR(args.lib)

    with tempfile.TemporaryDirectory(prefix="tinyasr_") as tmp_dir:
        tmp_wav = Path(tmp_dir) / "audio_16k_mono_s16.wav"

        # 1) Audio extraction (temp WAV is removed when the TemporaryDirectory exits).
        t_extract_start = time.perf_counter()
        extract_audio(ffmpeg, input_path, tmp_wav)
        extract_sec = time.perf_counter() - t_extract_start
        info = wav_info(tmp_wav)
        duration = info["nframes"] / float(info["rate"])

        # 2) Resolve model + language.
        models: Any = None
        model_path: Optional[Path] = None
        model_langs: list[str] = []
        load_sec = 0.0
        resolved_lang: Optional[str] = None
        language_source = "specified"
        lid_candidates: list[str] = []
        detected_lang: Optional[str] = None
        detected_prob: Optional[float] = None
        lid_sec = 0.0
        lid_used = False

        if explicit_model is not None:
            t0 = time.perf_counter()
            models = tiny.load_models(explicit_model, vad_path, para_path, threads=args.threads)
            load_sec = time.perf_counter() - t0
            model_path = explicit_model
            model_langs = models.languages()

        if requested == "auto":
            if models is not None:
                lid_candidates = list(model_langs)
            else:
                for path in tzfs:
                    for hint in model_hint_languages(path):
                        if hint not in lid_candidates:
                            lid_candidates.append(hint)

            t_lid_start = time.perf_counter()
            if lid_candidates:
                lid_path = ensure_model_file(models_dir, repo_models_dir, "tinylid.bin")
                lid = tiny.load_lid(lid_path, vad_path, threads=args.threads)
                try:
                    head = read_wav_head(tmp_wav, LID_MAX_SAMPLES)
                    detected = lid.detect(head, lid_candidates) if len(head) > 0 else None
                finally:
                    lid.free()
                if detected is not None:
                    detected_lang, detected_prob = detected
            lid_sec = time.perf_counter() - t_lid_start

            if models is not None:
                # Explicit --model with --lang auto: detection must map onto that model's languages.
                if detected_lang is not None:
                    code = _match_language(detected_lang, model_langs)
                    if code is not None:
                        resolved_lang = code
                        language_source = "tinylid"
                        lid_used = True
                if resolved_lang is None:
                    resolved_lang = _match_language("en", model_langs) or model_langs[0]
                    language_source = "tinylid_fallback"
            else:
                if detected_lang is not None:
                    try:
                        model_path, models, model_langs, resolved_lang, load_sec = (
                            pick_model_for_language(
                                tiny, tzfs, detected_lang, vad_path, para_path,
                                args.threads, models_dir, repo_models_dir,
                            )
                        )
                        language_source = "tinylid"
                        lid_used = True
                    except TinyAsrError:
                        models = None
                if models is None:
                    # Fallback for silence / unusable detection: English if available, else first model.
                    if any("en" in model_hint_languages(p) for p in tzfs):
                        model_path, models, model_langs, resolved_lang, load_sec = (
                            pick_model_for_language(
                                tiny, tzfs, "en", vad_path, para_path,
                                args.threads, models_dir, repo_models_dir,
                            )
                        )
                    else:
                        first = tzfs[0]
                        t0 = time.perf_counter()
                        models = tiny.load_models(first, vad_path, para_path, threads=args.threads)
                        load_sec = time.perf_counter() - t0
                        model_path = first
                        model_langs = models.languages()
                        resolved_lang = model_langs[0]
                    language_source = "tinylid_fallback"
        else:
            if models is not None:
                code = _match_language(requested, model_langs)
                if code is None:
                    models.free()
                    raise TinyAsrError(
                        f"model {model_path.name if model_path else '?'} does not support "
                        f"language {requested!r}; it supports: {', '.join(model_langs)}"
                    )
                resolved_lang = code
            else:
                model_path, models, model_langs, resolved_lang, load_sec = pick_model_for_language(
                    tiny, tzfs, requested, vad_path, para_path,
                    args.threads, models_dir, repo_models_dir,
                )
            language_source = "specified"

        assert models is not None and model_path is not None and resolved_lang is not None

        # 3) Full-context second-pass transcription.
        words: list[dict[str, Any]] = []
        t_infer_start = time.perf_counter()
        file_lang: Optional[str] = None
        try:
            file_tr = models.new_file(resolved_lang, beam=args.beam)
            try:
                for chunk in iter_wav_chunks(tmp_wav):
                    file_tr.push(chunk)
                    while True:
                        piece = file_tr.next()
                        if piece is None:
                            break
                        words.extend(piece)
                file_tr.finish()
                while True:
                    piece = file_tr.next()
                    if piece is None:
                        break
                    words.extend(piece)
                file_lang = file_tr.lang
            finally:
                file_tr.free()
        finally:
            infer_sec = time.perf_counter() - t_infer_start
            models.free()

        if file_lang:
            resolved_lang = file_lang

        # 4) Build text, cues and metadata.
        text, paragraphs = format_text(words)
        cues = build_srt_cues(words)
        srt_text = format_srt(cues)
        word_items = [w for w in words if not _is_break_word(w)]
        break_items = [w for w in words if _is_break_word(w)]
        speedup = (duration / infer_sec) if infer_sec > 0 else 0.0

        txt_path = output_dir / f"{basename}.txt"
        srt_path = output_dir / f"{basename}.srt"
        json_path = output_dir / f"{basename}.json"

        lid_info: Optional[dict[str, Any]] = None
        if requested == "auto":
            lid_info = {
                "used": lid_used,
                "enabled": True,
                "candidates": lid_candidates,
                "detected_language": detected_lang,
                "probability": round(detected_prob, 4) if detected_prob is not None else None,
                "no_speech_or_unusable": detected_lang is None or not lid_used,
                "time_sec": round(lid_sec, 4),
            }

        metadata: dict[str, Any] = {
            "input": str(input_path),
            "basename": basename,
            "language": resolved_lang,
            "requested_language": requested,
            "language_source": language_source,
            "lid": lid_info,
            "model": model_path.name,
            "model_path": str(model_path),
            "model_languages": model_langs,
            "beam": args.beam,
            "paragraphs_enabled": para_path is not None,
            "threads": args.threads,
            "tinyasr_api_version": tiny.version,
            "library_path": str(tiny.lib_path),
            "audio": {
                "sample_rate": info["rate"],
                "channels": info["channels"],
                "sample_width_bytes": info["sample_width"],
                "num_samples": info["nframes"],
                "duration_sec": round(duration, 4),
            },
            "audio_duration_sec": round(duration, 4),
            "processing_time_sec": round(infer_sec, 4),
            "speedup_realtime": round(speedup, 2),
            "timings_sec": {
                "audio_extraction": round(extract_sec, 4),
                "lid": round(lid_sec, 4),
                "model_load": round(load_sec, 4),
                "transcription": round(infer_sec, 4),
                "total": round(time.perf_counter() - t_start, 4),
            },
            "word_count": len(word_items),
            "break_count": len(break_items),
            "paragraph_count": len(paragraphs),
            "segment_count": len(cues),
            "outputs": {"txt": str(txt_path), "srt": str(srt_path), "json": str(json_path)},
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

        payload: dict[str, Any] = {
            "metadata": metadata,
            "text": text,
            "paragraphs": paragraphs,
            "words": words,
            "segments": cues,
        }

        # 5) Write outputs (UTF-8, LF line endings).
        write_text(txt_path, text + "\n" if text else "")
        write_text(srt_path, srt_text)
        write_text(json_path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        total_wall = time.perf_counter() - t_start

    if not args.quiet:
        print_report(
            input_path=input_path,
            requested=requested,
            resolved_lang=resolved_lang,
            model_path=model_path,
            model_langs=model_langs,
            beam=args.beam,
            threads=args.threads,
            lid_info=lid_info,
            language_source=language_source,
            duration=duration,
            infer_sec=infer_sec,
            speedup=speedup,
            extract_sec=extract_sec,
            lid_sec=lid_sec,
            load_sec=load_sec,
            total_wall=total_wall,
            word_count=len(word_items),
            cue_count=len(cues),
            text=text,
            txt_path=txt_path,
            srt_path=srt_path,
            json_path=json_path,
        )
    return 0


def print_report(
    *,
    input_path: Path,
    requested: str,
    resolved_lang: str,
    model_path: Path,
    model_langs: Sequence[str],
    beam: int,
    threads: int,
    lid_info: Optional[dict[str, Any]],
    language_source: str,
    duration: float,
    infer_sec: float,
    speedup: float,
    extract_sec: float,
    lid_sec: float,
    load_sec: float,
    total_wall: float,
    word_count: int,
    cue_count: int,
    text: str,
    txt_path: Path,
    srt_path: Path,
    json_path: Path,
) -> None:
    print("=" * 64)
    print("TinyASR transcription benchmark")
    print("-" * 64)
    print(f"Input              : {input_path}")
    if requested == "auto":
        if lid_info and lid_info.get("used"):
            lang_note = (
                f"requested auto; tinylid detected '{lid_info['detected_language']}' "
                f"p={lid_info['probability']} among [{', '.join(lid_info['candidates'])}]"
            )
        else:
            lang_note = "requested auto; tinylid found no usable speech -> fallback"
    else:
        lang_note = f"requested {requested}"
    print(f"Language           : {resolved_lang}  ({lang_note})")
    print(
        f"Model              : {model_path.name}  (supports: {', '.join(model_langs)}), "
        f"beam={beam}, threads={threads if threads > 1 else 1}"
    )
    print(f"Audio duration     : {duration:.2f} s")
    print(f"Processing time    : {infer_sec:.3f} s  (transcription wall-clock, full-context second pass)")
    print(f"Speedup            : {speedup:.1f}x realtime")
    print(
        "Overhead           : "
        f"ffmpeg extract {extract_sec:.2f} s | model load {load_sec:.2f} s | "
        f"tinylid {lid_sec:.2f} s | total wall {total_wall:.2f} s"
    )
    print(f"Output             : {word_count} words, {cue_count} subtitle cues")
    if text:
        preview = " / ".join(line.strip() for line in text.splitlines() if line.strip())
        if len(preview) > 160:
            preview = preview[:157] + "..."
        print(f"Preview            : {preview}")
    else:
        print("Preview            : (no speech recognized)")
    print("-" * 64)
    print(f"TXT                : {txt_path}")
    print(f"SRT                : {srt_path}")
    print(f"JSON               : {json_path}")
    print("=" * 64)


def main(argv: Optional[Sequence[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return transcribe_file(args)
    except KeyboardInterrupt:
        print("error: interrupted", file=sys.stderr)
        return 130
    except (TinyAsrError, FileNotFoundError, RuntimeError, ValueError, wave.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
