# Screenshots

All eleven screenshots in this folder are tracked in git and displayed in the root
[`README.md`](../README.md).

## Product tour — synthetic demo media (`01`–`05`)

Captured from the real **PGS-FrameTalk** Electron desktop app through the Chrome DevTools Protocol
(2× device pixel ratio, 1480×940 CSS viewport). The demo video is the synthetic solid-colour
`tests/fixtures/video_en.mp4` fixture, so no third-party footage appears.

| File | What it shows |
|---|---|
| `01-live-player.png` | Live Player & Subtitles: streaming TinyASR captions over the video, active cue highlighted in the live transcript, fullscreen/overlay controls, settings sidebar |
| `02-lookup-popover.png` | Clickable word lookup with **stacked popovers**: a nested lookup for “paragraph” opened from the “punctuation” card (Back button, breadcrumb, depth badge, layered cards), Persian translation, dictionary definitions, context sentence |
| `03-ai-tutor.png` | Ollama **local AI tutor** panel (`phi4-mini:latest`) explaining the looked-up word in context — including the automatic CPU fallback notice |
| `04-vocabulary.png` | SQLite **Vocabulary notebook** tab: search, word/phrase filters, saved entries with translations, context, examples and Anki-compatible CSV/JSON export |
| `05-settings.png` | Sidebar settings: the three translation engines (`Online (Fast)`, `Offline — Marian EN-FA`, `Offline — NLLB-200 600M`) with the offline model **Ready**, plus **Ollama Online** and the recommended `phi4-mini` model |

These were captured from the running Electron window (launched with a remote-debugging port) via
the Chrome DevTools Protocol, driving the real UI: loading `video_en.mp4` in Live mode, pausing at
a committed cue, clicking `punctuation` and then `paragraph` inside the popover, asking the Ollama
tutor to explain the word, opening the Vocabulary tab, and expanding the translation-mode selector
in the sidebar.

## Real-world playback showcase (`1.png`–`6.jpg`)

Six captures from the author's real playback sessions with a full-length film (zero-copy
`Local file · no copy`, ~442 MB). The Electron window title in these earlier captures still reads
“TinyASR Studio” (before the PGS-FrameTalk rename); the UI, features and data flows are the same.
They contain third-party movie frames and are included as real-world demos only.

| File | What it shows |
|---|---|
| `1.png` | Live Player & Subtitles over a real film: streaming captions, auto-scrolling live transcript (9 segments), `Local file · no copy` source, English detected by `tinylid` at 76% |
| `2.png` | Stacked lookup during a paused scene: nested card (`can › enabled`, `2 layers`) with Back, breadcrumb, translation, dictionary senses, examples and the context sentence |
| `3.png` | Vocabulary notebook built from real viewing: 3 saved words with translation, phonetic, part of speech, source, timestamp, context and examples |
| `4.png` | Fullscreen playback with a draggable caption block and the “whole” lookup card (translation, dictionary senses, examples, context sentence) |
| `5.png` | Fullscreen playback with the “swore” lookup card and its **Save word** / **Ask AI Tutor** actions |
| `6.jpg` | Local Ollama tutor (`phi4-mini:latest`) explaining the looked-up word from the paused scene next to the lookup card, including the automatic CPU-fallback notice |
