# Screenshots

All showcase screenshots were captured from the real **PGS-FrameTalk** Electron desktop app through
the Chrome DevTools Protocol (2× device pixel ratio, 1480×940 CSS viewport). The demo video is the
synthetic solid-colour `tests/fixtures/video_en.mp4` fixture, so no third-party footage appears.

| File | What it shows |
|---|---|
| `01-live-player.png` | Live Player & Subtitles: streaming TinyASR captions over the video, active cue highlighted in the live transcript, fullscreen/overlay controls, settings sidebar |
| `02-lookup-popover.png` | Clickable word lookup with **stacked popovers**: a nested lookup for “paragraph” opened from the “punctuation” card (Back button, breadcrumb, depth badge, layered cards), Persian translation, dictionary definitions, context sentence |
| `03-ai-tutor.png` | Ollama **local AI tutor** panel (`phi4-mini:latest`) explaining the looked-up word in context — including the automatic CPU fallback notice |
| `04-vocabulary.png` | SQLite **Vocabulary notebook** tab: search, word/phrase filters, saved entries with translations, context, examples and Anki-compatible CSV/JSON export |
| `05-settings.png` | Sidebar settings: the three translation engines (`Online (Fast)`, `Offline — Marian EN-FA`, `Offline — NLLB-200 600M`) with the offline model **Ready**, plus **Ollama Online** and the recommended `phi4-mini` model |

The older `1.png`–`6.jpg` files remain in this folder for the author locally but are excluded from
git via `.gitignore` (they show the previous “TinyASR Studio” branding and third-party movie
frames).

The captures were taken from the running Electron window (launched with a remote-debugging port)
via the Chrome DevTools Protocol, driving the real UI: loading `video_en.mp4` in Live mode, pausing
at a committed cue, clicking `punctuation` and then `paragraph` inside the popover, asking the
Ollama tutor to explain the word, opening the Vocabulary tab, and expanding the translation-mode
selector in the sidebar.
