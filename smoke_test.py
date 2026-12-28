#!/usr/bin/env python3
"""Smoke test for the TinyASR local transcription pipeline.

Checks, in order:
  1. The tinyasr shared library loads through tinyasr_wrapper and reports API version 10
     with the expected symbols.
  2. ffmpeg and the required model files (decompressing .gz models if needed) are available.
  3. ``transcribe.py --help`` runs.
  4. A generated 2 s silence WAV transcribes end-to-end with --lang en, fa and auto
     (auto falls back cleanly because tinylid detects no speech).
  5. Unless --quick is given: the generated English/Persian voice-note fixtures are
     transcribed, producing non-empty TXT/SRT/JSON; tinylid auto-detects Persian as 'fa'.

All temporary files live in a TemporaryDirectory that is removed on exit.
Exit code 0 means every check passed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
TRANSCRIBE = BASE_DIR / "transcribe.py"
FIXTURES = BASE_DIR / "tests" / "fixtures"


def _fail(message: str) -> None:
    raise AssertionError(message)


def _run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, str(TRANSCRIBE), *[str(a) for a in args]]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if proc.returncode != 0:
        _fail(
            f"CLI failed with exit code {proc.returncode}: {' '.join(cmd)}\n"
            f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
        )
    return proc


def _write_silence(path: Path, seconds: float = 2.0, rate: int = 16000) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))


def _check_outputs(out_dir: Path, basename: str) -> dict:
    txt = out_dir / f"{basename}.txt"
    srt = out_dir / f"{basename}.srt"
    js = out_dir / f"{basename}.json"
    for path in (txt, srt, js):
        if not path.is_file():
            _fail(f"missing expected output file: {path}")

    data = json.loads(js.read_text(encoding="utf-8"))
    md = data["metadata"]
    for key in (
        "input", "language", "model", "beam", "audio_duration_sec", "processing_time_sec",
        "speedup_realtime", "timings_sec", "word_count", "segment_count", "lid", "outputs",
    ):
        if key not in md:
            _fail(f"JSON metadata is missing key {key!r}")

    txt_text = txt.read_text(encoding="utf-8")
    expected_txt = data["text"] + "\n" if data["text"] else ""
    if txt_text != expected_txt:
        _fail(f"TXT does not match JSON text: {txt.name}")

    words = [w for w in data["words"] if w["text"] not in ("\n", "\n\n")]
    breaks = [w for w in data["words"] if w["text"] in ("\n", "\n\n")]
    if md["word_count"] != len(words):
        _fail("metadata.word_count does not match words[]")
    if md["break_count"] != len(breaks):
        _fail("metadata.break_count does not match break markers in words[]")
    if md["segment_count"] != len(data["segments"]):
        _fail("metadata.segment_count does not match segments[]")
    if md["paragraph_count"] != len(data["paragraphs"]):
        _fail("metadata.paragraph_count does not match paragraphs[]")

    srt_text = srt.read_text(encoding="utf-8")
    if data["segments"]:
        if srt_text.count(" --> ") != len(data["segments"]):
            _fail(f"SRT cue count mismatch in {srt.name}")
    elif srt_text.strip():
        _fail(f"SRT should be empty when there are no cues: {srt.name}")

    prev_end = -1.0
    for i, cue in enumerate(data["segments"], start=1):
        if cue["index"] != i:
            _fail(f"bad cue index {cue['index']} (expected {i})")
        if not (0.0 <= cue["start"] < cue["end"]):
            _fail(f"invalid cue timing: {cue}")
        if cue["start"] < prev_end - 1e-9:
            _fail(f"overlapping cues at index {i}")
        if not str(cue["text"]).strip():
            _fail(f"empty cue text at index {i}")
        prev_end = cue["end"]

    # SRT must cover the same words as the TXT (ignoring whitespace).
    cue_words = " ".join(c["text"] for c in data["segments"])
    if "".join(cue_words.split()) != "".join(data["text"].split()):
        _fail("SRT cues do not cover the same text as the TXT output")
    return data


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(description="Smoke test the TinyASR local transcription pipeline.")
    parser.add_argument("--quick", action="store_true", help="skip the voice-note fixtures (library + help + silence only)")
    args = parser.parse_args(argv)

    passed = 0

    def ok(name: str, detail: str = "") -> None:
        nonlocal passed
        passed += 1
        print(f"[PASS] {name}" + (f"  ({detail})" if detail else ""))

    try:
        # 1) Library loading + ABI symbols.
        from tinyasr_wrapper import API_VERSION, TinyASR

        tiny = TinyASR()
        if tiny.version != API_VERSION:
            _fail(f"tinyasr_version()={tiny.version}, expected {API_VERSION}")
        required_symbols = (
            "tinyasr_version", "tinyasr_load", "tinyasr_load_file", "tinyasr_set_para",
            "tinyasr_set_para_file", "tinyasr_free", "tinyasr_lang_count", "tinyasr_lang",
            "tinyasr_set_threads", "tinyasr_set_parallel_for", "tinyasr_session_new",
            "tinyasr_file_new", "tinyasr_file_push", "tinyasr_file_finish", "tinyasr_file_next",
            "tinyasr_file_free", "tinylid_load", "tinylid_free", "tinylid_detect",
            "tinylid_predict", "tinylid_set_vad", "tinylid_speech",
        )
        for symbol in required_symbols:
            getattr(tiny.lib, symbol)
        ok("shared library loads via ctypes", f"{tiny.lib_path.name}, tinyasr_version={tiny.version}, {len(required_symbols)} symbols")

        # 2) ffmpeg + model files.
        import transcribe as T

        ffmpeg = T.find_ffmpeg()
        ok("ffmpeg found", ffmpeg)

        models_dir = BASE_DIR / "models"
        repo_models_dir = BASE_DIR / "tinyasr_repo" / "models"
        for filename in ("silero_vad.onnx", "tinypar.tpar", "tinylid.bin"):
            path = T.ensure_model_file(models_dir, repo_models_dir, filename)
            if not path.is_file():
                _fail(f"model file missing: {path}")
        tzfs = T.ensure_asr_models(models_dir, repo_models_dir)
        ok("model files available", ", ".join(p.name for p in tzfs) + " + silero_vad.onnx + tinypar.tpar + tinylid.bin")

        # 3) CLI help.
        help_proc = _run_cli(["--help"])
        for flag in ("--input", "--lang", "--output-dir", "--beam"):
            if flag not in help_proc.stdout:
                _fail(f"--help output does not mention {flag}")
        ok("transcribe.py --help", "parses arguments")

        # 4) Silence WAV end-to-end.
        with tempfile.TemporaryDirectory(prefix="tinyasr_smoke_") as tmp:
            tmp_dir = Path(tmp)
            silence = tmp_dir / "silence_2s.wav"
            _write_silence(silence, seconds=2.0)

            for lang, expected_lang, expected_model in (
                ("en", "en", "en-fa.tzf"),
                ("fa", "fa", "fa.tzf"),
                ("auto", "en", "en-fa.tzf"),
            ):
                out_dir = tmp_dir / f"out_{lang}"
                _run_cli(["--input", silence, "--lang", lang, "--output-dir", out_dir, "--quiet"])
                data = _check_outputs(out_dir, "silence_2s")
                md = data["metadata"]
                if md["language"] != expected_lang:
                    _fail(f"--lang {lang}: language {md['language']!r} != {expected_lang!r}")
                if md["model"] != expected_model:
                    _fail(f"--lang {lang}: model {md['model']!r} != {expected_model!r}")
                if md["word_count"] != 0 or md["segment_count"] != 0:
                    _fail(f"--lang {lang}: silence unexpectedly produced {md['word_count']} words")
                if abs(md["audio_duration_sec"] - 2.0) > 0.05:
                    _fail(f"--lang {lang}: audio duration {md['audio_duration_sec']} != 2.0")
                if lang == "auto" and (not md["lid"] or md["lid"]["used"]):
                    _fail("--lang auto on silence should record a tinylid fallback (lid.used == false)")
                ok(f"silence WAV end-to-end --lang {lang}", f"model={md['model']}, words=0, speedup={md['speedup_realtime']}x")

            # 5) Real (generated neural TTS) voice-note fixtures.
            if args.quick:
                print("[SKIP] voice-note fixtures (--quick)")
            else:
                en_fixture = FIXTURES / "voice_note_en.mp3"
                fa_fixture = FIXTURES / "voice_note_fa.mp3"

                if en_fixture.is_file():
                    out_dir = tmp_dir / "out_voice_en"
                    _run_cli(["--input", en_fixture, "--lang", "en", "--output-dir", out_dir, "--quiet"])
                    data = _check_outputs(out_dir, en_fixture.stem)
                    md = data["metadata"]
                    if md["language"] != "en" or md["beam"] != 4:
                        _fail("English fixture metadata mismatch")
                    if md["word_count"] < 20 or not data["text"].strip():
                        _fail("English fixture produced too little text")
                    if len(data["segments"]) < 3:
                        _fail("English fixture produced too few SRT cues")
                    ok("English voice note --lang en", f"words={md['word_count']}, cues={len(data['segments'])}, {md['speedup_realtime']}x")
                else:
                    print(f"[SKIP] {en_fixture.relative_to(BASE_DIR)} not present")

                if fa_fixture.is_file():
                    out_dir = tmp_dir / "out_voice_fa"
                    _run_cli(["--input", fa_fixture, "--lang", "auto", "--output-dir", out_dir, "--quiet"])
                    data = _check_outputs(out_dir, fa_fixture.stem)
                    md = data["metadata"]
                    if md["language"] != "fa" or md["model"] != "fa.tzf":
                        _fail(f"Persian auto-detection picked language={md['language']!r} model={md['model']!r}")
                    if not md["lid"] or not md["lid"]["used"] or md["lid"]["probability"] < 0.5:
                        _fail("tinylid did not confidently detect Persian")
                    if md["word_count"] < 20 or not data["text"].strip():
                        _fail("Persian fixture produced too little text")
                    if len(data["segments"]) < 3:
                        _fail("Persian fixture produced too few SRT cues")
                    ok(
                        "Persian voice note --lang auto",
                        f"detected fa p={md['lid']['probability']}, words={md['word_count']}, cues={len(data['segments'])}",
                    )
                else:
                    print(f"[SKIP] {fa_fixture.relative_to(BASE_DIR)} not present")

    except AssertionError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - report any unexpected error as a failed smoke test
        print(f"[FAIL] unexpected {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(f"\nSMOKE TEST PASSED ({passed} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
