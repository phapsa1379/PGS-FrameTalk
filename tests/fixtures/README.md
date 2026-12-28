# Test fixtures (generated locally, not committed)

The verification scripts (`smoke_test.py`, `verify_ui.py`, `verify_upgrade.py`) and the optional
browser test (`tests/verify_browser.py`) expect the following small, synthetic media files in this
folder. They are **not tracked by git** (media files are ignored by `.gitignore`) and contain no
copyrighted third-party recordings.

| File | Origin |
|---|---|
| `silence_3s.wav` | 3 s of digital silence, generated with Python's `wave` module |
| `voice_note_en.mp3` | English neural TTS (Edge `en-US-AriaNeural`), ~40 s |
| `voice_note_fa.mp3` | Persian neural TTS (Edge `fa-IR-DilaraNeural`), ~24 s |
| `video_en.mp4` | H.264 solid-colour 1280×720 video + AAC audio from `voice_note_en.mp3` (ffmpeg) |
| `video_fa.mkv` | H.264 `testsrc2` 1280×720 video + AAC audio from `voice_note_fa.mp3` (ffmpeg, Matroska) |

## Regenerate them

```powershell
python -m pip install edge-tts      # optional: only needed for this generator
python tests\make_fixtures.py       # requires ffmpeg on PATH (or FFMPEG_BIN / C:\bin\ffmpeg.exe)
```

`tests\make_fixtures.py --force` overwrites existing files; `--out-dir DIR` writes elsewhere;
`--skip-tts` rebuilds the videos from existing voice notes. The spoken text is embedded in the
script, so the generated clips exercise both English and Persian transcription paths.

The original local fixtures used by the author have durations of 39.86 s (EN) / 24.48 s (FA);
newly generated Edge TTS clips may differ slightly in length because the service's pacing changes
over time. The upload checks in `verify_ui.py` accept a range for that reason.
