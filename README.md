# PGS-FrameTalk

**Local-first bilingual video player, live subtitle engine & AI language tutor** — English ⇄ Persian, built as a real Electron desktop app on top of a FastAPI backend. Zero cloud AI APIs.

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Electron 38](https://img.shields.io/badge/Desktop-Electron%2038-47848F?logo=electron&logoColor=white)](https://www.electronjs.org/)
[![TinyASR](https://img.shields.io/badge/Speech%20engine-TinyASR-6A5BFF)](https://github.com/dkaraush/tinyasr)
[![Ollama](https://img.shields.io/badge/AI%20tutor-Ollama%20local-111111)](https://ollama.com/)
[![Local-first](https://img.shields.io/badge/Local--first-no%20cloud%20AI-22C55E)](#privacy--local-first)

![PGS-FrameTalk — live player and subtitles](images/01-live-player.png)

---

## Overview

**PGS-FrameTalk** turns any video or audio file into an interactive language lesson — entirely on your own machine. Inspired by [Language Reactor](https://www.languagereactor.com/), it adds a local-first learning layer on top of Telegram's **TinyASR** speech engine:

- play any local or direct-URL media and get **real-time English / Persian subtitles** streamed through `ffmpeg` + TinyASR;
- **click any word** (or select a phrase) in the subtitles, transcript or batch preview to get Persian translation, dictionary definitions, a pronunciation button and the exact scene context;
- drill deeper with **stacked lookup cards** — click a word inside a definition and the previous card stays underneath with a breadcrumb trail and a Back button;
- save what matters into a searchable **SQLite vocabulary notebook** and export it as Anki-friendly CSV or JSON;
- ask a **local Ollama tutor** to explain the word *in this exact scene*, check your own sentence, or give usage examples — streaming token by token.

There are no accounts, no API keys, no cloud speech recognition and no cloud LLM. The desktop shell is Electron; the backend is Python FastAPI; the frontend is dependency-free vanilla HTML/CSS/JS with a bundled EN/FA bilingual UI (dark & light themes).

---

## Key Features

### Speech-to-text & media
- **Live streaming subtitles** — an HTML5 player stays in sync with a TinyASR streaming session over WebSocket (`/ws/live/{file_id}`). The page reports the player clock; the backend feeds matching 16 kHz mono PCM from `ffmpeg` and returns partial words + committed cues. Pause, seek, replay and direct-URL playback all work; seeking starts a fresh session at the new position while keeping earlier cues.
- **Batch file export** — full-context second pass with configurable beam width (`1` greedy / `2` balanced / `4` accurate), CPU threads and tinypar paragraphs. Progress (percentage, ETA, × realtime, word count, live text preview) streams over **SSE**; jobs can be cancelled mid-run. Outputs **TXT, SRT, JSON** (selectable) into `output/ui` and can be downloaded or opened in the file manager.
- **Fast `ffmpeg` streaming & seek support** — media is served with HTTP Range (`206` / `416`) for instant seeking; direct media URLs are played in place and piped straight into `ffmpeg` without downloading. Unsupported browser codecs fall back to a 16 kHz WAV with an audio visualizer card. Streaming pages (YouTube, Aparat, …) are rejected with a clear bilingual message.
- **Turbo / tiny models, no GPU required** — TinyASR's int4 `.tzf` models (`en-fa.tzf`, `fa.tzf`) run on the CPU through a native C library loaded with `ctypes` (≈ 17× realtime on a 40 s clip, single thread, on the test machine). Language auto-detection via `tinylid`, VAD via Silero, punctuation/paragraphs via `tinypar`.

### Desktop experience
- **Native Electron wrapper** (`run_desktop.bat`) — picks a free localhost port, spawns the FastAPI backend, waits for health, then opens a native window. The shell is locked down (`contextIsolation`, `sandbox`, no `nodeIntegration`, single-instance lock) and exposes only a tiny preload bridge for the native file dialog, fullscreen IPC and drag-and-drop file paths.
- **Zero-copy local playback** — the native **Open file** dialog hands the real path to the backend via `POST /api/local-file`; media is streamed from disk with Range support, so multi-GB videos start instantly and never get copied into `tmp/`.
- **Automatic `tmp/` wipe on exit** — quitting kills the Python process tree and unconditionally removes everything under `tmp/` (both Electron and `run_ui.bat` do this); stale workspaces from dead runs are wiped at startup; a sidebar widget shows current temp usage and a **Clean now** button.
- **Fullscreen subtitle overlay** — fullscreen is requested on the **player wrapper** (`#player-shell`), so video and captions always stay together; captions scale with the viewport and tools auto-hide. The subtitle block is **draggable** (position persisted, reset button) with font-size and backdrop sliders; `F11` mirrors native window fullscreen.
- **Dynamic RTL / LTR** — subtitle direction follows the **spoken language**: Persian captions render right-aligned in the Vazirmatn font (`dir="rtl"`), English captions left-aligned with clickable tokens (`dir="ltr"`) — independently of the interface language.

### Learning workflow
- **Smart auto-scroll transcript** — the live transcript follows new partial and final cues; scrolling up pauses auto-scroll and reveals a floating **“Jump to latest ↓”** button (scrolling back to the bottom or clicking it resumes). Clicking any cue seeks the player to it.
- **Interactive word & phrase lookup** — words in the overlay, transcript, partial cue and batch TXT preview are rendered as clickable tokens; selecting text looks up a phrase/sentence. The popover shows the Persian translation, phonetic, part of speech, dictionary definitions, examples with translations, scene context + timestamp, pronunciation (Dictionary audio with `speechSynthesis` fallback), **Save word** and **Ask AI Tutor**. Optional *Auto-pause on lookup*.
- **Stacked / nested popovers** — clicking a word inside a definition, example or context sentence pushes a **new lookup layer** on top of the current card. The stack shows visual underlays, a **Back** button, **clickable breadcrumbs**, a depth badge (`2 layers`), and `Esc` pops the top layer. Lookups opened from AI-tutor answers join the same stack.
- **SQLite vocabulary notebook** — every saved word or phrase stores translation, part of speech, phonetic, audio URL, source, timestamp, context sentence + translation and examples in `data/vocab.db`. The **Vocabulary** tab offers instant search, **All / Words / Phrases** filters, pronunciation playback, per-entry AI tutor, delete, and **Anki-compatible CSV** (UTF-8 BOM, CRLF, 12 flat columns: `Word, Translation, Part of Speech, Phonetic, Context Sentence, Context Translation, Timestamp, Example Sentence(s), Example Translation(s), Audio URL, Source, Date Added`) plus **JSON** export.
- **Local AI tutor (Ollama)** — a docked tutor panel streams answers from your own Ollama server. Chips: *Explain in context*, *Grammar & usage*, *More examples*, *Check my sentence*; free-form questions are supported with conversation history. Answers render clickable words and compact markdown, and every request uses the word + current scene sentence. Model picker prefers `phi4-mini`, falls back to any installed model, and shows an honest status badge (Online / Offline / checking) with a refresh button. See [Local AI tutor](#local-ai-tutor-ollama) for the resilience details.
- **Keyboard shortcuts** — `Space` play/pause, `←` / `→` seek ∓5 s, `F` fullscreen the player, `F11` native fullscreen (Electron), `Esc` closes the top popover, the tutor or fullscreen. Shortcuts are ignored while typing in inputs.
- **Full EN / FA bilingual UI** — one click switches the whole interface between English (LTR) and Persian (RTL, mirrored layout). Both catalogs contain the same 380 keys (parity-tested), with bundled Inter + Vazirmatn fonts (no CDN) and dark / light themes.

---

## Screenshots

### Product tour — synthetic demo media

Captured from the real Electron app through the Chrome DevTools Protocol. Demo media is the synthetic fixture `tests/fixtures/video_en.mp4`, so no third-party footage appears.

**01 · Live Player & Subtitles** — streaming captions, active cue highlighted in the live transcript, overlay controls and the settings sidebar.

![Live player and subtitles](images/01-live-player.png)

| 02 · Stacked word lookup | 03 · Local AI tutor (Ollama) |
|---|---|
| ![Nested lookup popover — paragraph opened from punctuation](images/02-lookup-popover.png) | ![Ollama tutor panel explaining the word in context](images/03-ai-tutor.png) |
| Clicking a word in the context sentence pushes a second layer: Back button, breadcrumb (`punctuation › paragraph`), depth badge and layered cards. | `phi4-mini:latest` explaining *punctuation* in the current scene; the CPU-fallback notice is the automatic GPU-OOM guard at work. |

| 04 · Vocabulary notebook | 05 · Translation engines & Ollama status |
|---|---|
| ![Vocabulary notebook tab](images/04-vocabulary.png) | ![Translation mode and Ollama settings](images/05-settings.png) |
| Search, word/phrase filters, translations, context, examples, pronunciation and Anki-compatible CSV/JSON export. | All three translation engines in the mode selector (Offline Marian **Ready**), with Ollama **Online** and the recommended `phi4-mini` model. |

> Screenshot `05` shows the mode selector expanded for clarity. More details and reproduction notes: [`images/README.md`](images/README.md).

### Real-world playback showcase

Six additional captures from real viewing sessions — a full-length English film playing locally from a zero-copy `Local file · no copy` source, TinyASR streaming live captions, lookups opened over the paused scene, the vocabulary notebook filled from that session, and the local Ollama tutor answering in context. These captures predate the **PGS-FrameTalk** rename (the window title still reads *TinyASR Studio*); the product and features are the same. All six files (`1.png`–`6.jpg`) are tracked in `images/` alongside the product tour.

**`1.png` · Live player & streaming transcript during real playback**

![Real-world live player with streaming subtitles and transcript](images/1.png)

*TinyASR transcribes a 50-minute local video in real time (`Local file · no copy · 442 MB`, English detected by `tinylid` at 76%): the subtitle block overlays the video while the live transcript keeps 9 committed segments on the right and auto-scrolls.*

| `2.png` · Stacked lookup over a paused film scene | `3.png` · Vocabulary notebook built from real viewing |
|---|---|
| ![Real-world nested lookup popover for the word enabled](images/2.png) | ![Real-world vocabulary notebook with saved words](images/3.png) |
| Clicking a word inside the popover pushes a second layer (`can › enabled`, `2 layers`) with Back, breadcrumb, translation, dictionary senses, examples and the exact scene sentence. | Every saved word carries its translation, phonetic, part of speech, source, timestamp, context sentence and examples — searchable, filterable and exportable as CSV/JSON. |

| `4.png` · Fullscreen lookup: “whole” | `5.png` · Fullscreen lookup: “swore” |
|---|---|
| ![Real-world fullscreen lookup popover for the word whole](images/4.png) | ![Real-world fullscreen lookup popover for the word swore](images/5.png) |
| Fullscreen playback keeps video and subtitles together; the draggable caption block sits over the image while the lookup card shows Persian translation, senses, examples and the exact context sentence. | The same fullscreen flow with **Save word** and **Ask AI Tutor** anchored under the lookup card. |

**`6.jpg` · Local AI tutor on a real scene**

![Real-world Ollama AI tutor explaining a word in context](images/6.jpg)

*The Ollama tutor (`phi4-mini:latest`) explains the looked-up word from the paused scene next to the lookup card, streaming its answer (Stop button visible mid-stream) with the automatic CPU-fallback notice when the GPU is busy.*

---

## Models & Tech Stack

| Layer | Technology | Notes |
|---|---|---|
| **Speech-to-Text** | **Telegram TinyASR** — `en-fa.tzf` (English / Persian) and `fa.tzf` (dedicated Persian) | int4 `.tzf` models driven through the native C API (`tinyasr.dll` / `.so` / `.dylib`, API v10) via `ctypes`; 16 kHz mono PCM; Silero VAD, `tinypar` paragraphs, `tinylid` spoken-language ID. Upstream: [`dkaraush/tinyasr`](https://github.com/dkaraush/tinyasr), [TelegramMessenger/TinyASR](https://huggingface.co/TelegramMessenger/TinyASR). |
| **Translation — Online (Fast)** *(default)* | Google Translate endpoint → **MyMemory** fallback + **Free Dictionary API** (`api.dictionaryapi.dev`) | No API keys. Dictionary data (phonetic, POS, definitions, examples/audio) is always fetched from the Free Dictionary API; only the Persian translation uses the translators. Results are cached in SQLite so repeats are instant and work offline. |
| **Translation — Offline: Marian EN-FA** | [`omid1989ahmadi/marian-en-fa`](https://huggingface.co/omid1989ahmadi/marian-en-fa) (~240 MB) | Fast local seq2seq model; loaded lazily via Hugging Face `transformers` (`AutoTokenizer` + `AutoModelForSeq2SeqLM`), 4 beams. |
| **Translation — Offline: NLLB-200** | [`facebook/nllb-200-distilled-600M`](https://huggingface.co/facebook/nllb-200-distilled-600M) | Higher accuracy; `eng_Latn` → `pes_Arab` with forced BOS token. Large download (~2.3 GB weights). |
| **Local AI Tutor** | **Ollama** at `http://127.0.0.1:11434` — `phi4-mini` (recommended), `deepseek-r1:1.5b`, any installed model | Streaming `/api/chat` proxied as SSE; `think` handling for reasoning models; automatic CPU fallback on GPU OOM / `0xc0000005` access violations. |
| **Backend** | Python 3.10+ (tested on 3.13), **FastAPI**, Uvicorn, WebSockets, Server-Sent Events, `asyncio.to_thread` | Single process, binds `127.0.0.1`; OpenAPI docs at `/api/docs`. |
| **Media pipeline** | `ffmpeg` / `ffprobe` | Audio extraction, live 16 kHz PCM streaming, direct-URL streaming, WAV fallback, duration probing. |
| **Storage** | **SQLite** (`data/vocab.db`) | Vocabulary notebook + namespaced lookup cache (`online`, `offline:marian-en-fa`, `offline:nllb-200-distilled-600M`). |
| **Desktop shell** | **Electron** `^38.8.6` (Node 18+, tested on 22) | `main.js` spawns Python on a free port; `preload.js` exposes `window.electronAPI` via `contextBridge`; sandboxed renderer. |
| **Frontend** | Vanilla HTML / CSS / JS — **zero build step** | `static/index.html`, `static/css/style.css`, `static/js/app.js` (~4.1k lines), `static/js/i18n.js`; bundled Inter & Vazirmatn variable fonts. |
| **Verification** | Python stdlib test harness + optional Selenium | `smoke_test.py`, `verify_ui.py`, `verify_upgrade.py`, `tests/verify_browser.py`. |

### Translation engines (3 selectable modes)

Choose the engine in the sidebar under **Translation mode**; the choice (and *“Fall back to Online if the offline model fails”*) is persisted in `localStorage`.

| Mode | Label in the UI | What happens |
|---|---|---|
| 1 | **Online (Fast)** | Google Translate + MyMemory fallback + Free Dictionary API. Needs internet for new lookups. |
| 2 | **Offline — Marian EN-FA (~240 MB, Fast)** | Local `omid1989ahmadi/marian-en-fa` translation. Downloads weights once from Hugging Face, then fully offline. |
| 3 | **Offline — NLLB-200 600M (Higher Accuracy)** | Local `facebook/nllb-200-distilled-600M` (`eng_Latn → pes_Arab`). Heavier but more accurate. |

Offline engines load lazily on the first lookup; only one local model is kept in memory at a time (the previous one is unloaded before loading another — important on 6 GB GPUs). CUDA is used when enough free VRAM is available, otherwise CPU. A status badge reports `Checking…`, `Ready` (cached, loads on first lookup), `Loaded on …`, `Not downloaded`, `Missing dependencies` or an error, with a one-click *Switch to Online & retry* action. Each engine has its own cache namespace, so results never mix.

### Local AI tutor (Ollama)

- **Model choice** — `/api/ollama/status` probes `/api/tags`; the picker recommends `phi4-mini` first, then a small non-coder model. `deepseek-r1:1.5b` is fully supported as a lightweight alternative.
- **Streaming** — `POST /api/ollama/ask` runs the Ollama request in a worker thread and relays `start`, `token`, `thinking`, `fallback`, `notice`, `done` / `error` events as SSE, so the answer appears token by token and can be stopped mid-generation.
- **CPU fallback on GPU OOM / access violations** — if Ollama returns a CUDA/out-of-memory error or a `0xc0000005` access violation, the request is retried with `options.num_gpu = 0` and the answer carries a small *“GPU was busy or out of memory — answered on CPU (slower).”* notice (visible in screenshot 03).
- **`think` handling** — for reasoning models (`deepseek-r1*`) the backend sends `"think": false` so the model answers directly instead of exhausting the token budget on hidden reasoning; older Ollama builds that reject the unknown field are detected and the request is retried without it. Any reasoning that still arrives is displayed in a collapsible *Thinking* block.
- **Token-budget discipline** — `temperature: 0.4`, `num_ctx: 1024`, `num_predict: 1024` keeps VRAM modest on 6 GB cards; the system prompt makes the tutor a concise English teacher for Persian speakers, grounded in the movie scene, and correction-first for learner sentences.

---

## Architecture

```mermaid
flowchart LR
    subgraph DESKTOP["Electron desktop shell"]
        UI["PGS-FrameTalk UI<br/>static/index.html · app.js · i18n.js<br/>EN / FA · dark / light"]
        PRE["preload.js bridge (contextIsolation + sandbox)<br/>native file picker · fullscreen IPC"]
        UI <--> PRE
    end

    subgraph SERVER["FastAPI backend · app.py · 127.0.0.1 (free port)"]
        API["REST API<br/>files · batch · lookup · vocab · ollama"]
        WS["WebSocket /ws/live/{file_id}<br/>clock sync · seek reset · partial / cues"]
        SSE["SSE streams<br/>batch progress · AI tutor tokens"]
        JOBS["Batch jobs<br/>full-context second pass"]
        LIVE["Live sessions<br/>TinyASR Session + ffmpeg reader"]
    end

    subgraph LOCAL["Local engines & storage"]
        TINY["TinyASR C library · ctypes (API v10)<br/>en-fa.tzf · fa.tzf · Silero VAD · tinypar · tinylid"]
        FFMPEG["ffmpeg / ffprobe<br/>16 kHz mono PCM · Range streaming"]
        DB[("SQLite data/vocab.db<br/>vocabulary notebook + lookup cache")]
        HF["Hugging Face transformers (optional)<br/>Marian EN-FA · NLLB-200 600M"]
        OLLAMA["Ollama · 127.0.0.1:11434<br/>phi4-mini · deepseek-r1:1.5b"]
    end

    WEB["Online lookup (optional)<br/>Google Translate · MyMemory · Dictionary API"]

    UI -->|"HTTP"| API
    UI <-->|"WebSocket"| WS
    UI <-->|"EventSource / SSE"| SSE
    API --> JOBS
    API --> DB
    API --> HF
    API --> OLLAMA
    API --> WEB
    JOBS --> FFMPEG
    FFMPEG -->|"PCM / WAV"| TINY
    JOBS --> TINY
    WS --> LIVE
    LIVE --> FFMPEG
    FFMPEG -->|"16 kHz PCM"| TINY
    LIVE --> TINY
    TINY -->|"partial words · cues"| LIVE
    LIVE -->|"partial / cues / finished"| WS
    SSE --- JOBS
```

**How a live caption travels**

1. `run_desktop.bat` → Electron `main.js` spawns `python app.py --host 127.0.0.1 --port <free>` and loads the UI from that port (or `run_ui.bat` → your browser opens `http://127.0.0.1:8000`).
2. The user picks a file — Electron registers the real path with `POST /api/local-file` (zero copy); browser uploads go to `POST /api/files` inside `tmp/`. Direct links go to `POST /api/url`.
3. Opening **Live Player** connects `WS /ws/live/{file_id}`. The backend probes the media with `ffprobe`, selects the TinyASR model (`en-fa.tzf` / `fa.tzf`, via `tinylid` when set to *Auto*), and answers `ready`.
4. While the media plays, the page sends `{type:"sync", time, playing}` every 100 ms. The server pulls only the needed 16 kHz PCM from `ffmpeg` (local path, Range-streamed upload, or direct URL), pushes ~0.2 s slices into a TinyASR `Session`, and emits `partial` (streaming words with timestamps) and `cues` (committed segments). A seek resets the session at the new position and keeps earlier cues; end of playback calls `Session.finish()` including the tinypar pass.
5. Clicking a word posts `/api/lookup`. The backend translates the word + context in parallel, fetches dictionary data, and caches everything in SQLite. Nested clicks push more layers in the frontend stack; **Ask AI** calls `/api/ollama/ask` which streams from the local Ollama server.

---

## Installation & Usage

### Prerequisites

| Requirement | Details |
|---|---|
| **OS** | Windows 10/11 (primary; the `.bat` launchers target Windows). The FastAPI backend and Electron shell are otherwise portable; Linux/macOS users can run `python app.py` and `npm start` directly. |
| **Python** | 3.10+ (developed on 3.13) |
| **ffmpeg / ffprobe** | On `PATH`, via `FFMPEG_BIN`, or `C:\bin\ffmpeg.exe` (auto-detected). A full build with H.264/AAC is recommended. |
| **Node.js** | 18+ for the Electron desktop launcher (`npm install` is done on first `run_desktop.bat`) |
| **TinyASR engine** | Cloned and built locally into `tinyasr_repo/` (not vendored in this repo — see step 2). Requires Rust ≥ 1.85 (`edition = "2024"`) and, on Windows, MSVC Build Tools. |
| **Ollama** *(optional)* | For the local AI tutor — [ollama.com](https://ollama.com) |
| **GPU** *(optional)* | CUDA GPU for faster offline translation / Ollama; everything works on CPU. |

### 1 · Get the app

```powershell
git clone https://github.com/phapsa1379/PGS-FrameTalk.git
cd PGS-FrameTalk
```

### 2 · Build the TinyASR engine (one-time)

The TinyASR source, native library and model archives are third-party (GPL-3.0-or-later) and are **not committed** here. The wrapper looks for `tinyasr_repo/target/release/tinyasr.dll` (or `libtinyasr.so` / `libtinyasr.dylib`).

```powershell
# Sparse clone: source + only the English/Persian model archives
git clone --filter=blob:none --sparse https://github.com/dkaraush/tinyasr.git tinyasr_repo
cd tinyasr_repo
git sparse-checkout set Cargo.toml LICENSE README.md include src `
  models/en-fa.tzf.gz models/fa.tzf.gz models/silero_vad.onnx.gz models/tinypar.tpar.gz models/tinylid.bin.gz

# Upstream builds rlib + staticlib only; add cdylib so a shared library is produced
# Cargo.toml -> [lib]
# crate-type = ["rlib", "staticlib", "cdylib"]

cargo build --release --features c-api
cd ..
```

Artifacts land in `tinyasr_repo\target\release\`: `tinyasr.dll` (loaded by `ctypes`; exports 22 symbols of the v10 C API) plus `tinyasr.dll.lib`, `tinyasr.lib`, `tinyasr.pdb`. The compressed `.tzf.gz` / `.onnx.gz` / `.tpar.gz` / `.bin.gz` models are **inflated on demand** by the app into `models/` (`en-fa.tzf`, `fa.tzf`, `silero_vad.onnx`, `tinypar.tpar`, `tinylid.bin`); delete a file there to force re-inflation.

### 3 · Install Python dependencies

```powershell
python -m pip install -r requirements.txt      # core: fastapi, uvicorn, websockets
```

`transcribe.py`, `smoke_test.py` and `tinyasr_wrapper.py` use only the standard library. The heavier offline-translation packages are optional (see below).

### 4 · Launch the desktop app — `run_desktop.bat`

Double-click **`run_desktop.bat`** (or run it from a terminal). On first run it installs Electron locally (`npm install` in `electron/`), then starts the app:

```powershell
.\run_desktop.bat
# equivalent to:
cd electron
npm install      # first run only
npm start        # electron .
```

What happens: Electron picks a free localhost port → spawns `python app.py --host 127.0.0.1 --port <port>` → waits for `/api/temp-status` → opens the native **PGS-FrameTalk** window (1480×940, dark background). Using **Browse files** opens the native file dialog; drag-and-drop also works. On quit the backend process tree is terminated and `tmp/` is emptied.

### 5 · Launch in the browser — `run_ui.bat`

Prefer the browser? Double-click **`run_ui.bat`** (installs the three core pip packages if missing, starts the server and opens `http://127.0.0.1:8000`), or run it manually:

```powershell
python app.py --open                # http://127.0.0.1:8000  (options: --host, --port, --log-level)
```

In browser mode, files upload into `tmp/` and the same live/batch/lookup/vocab flows apply. API docs are at `http://127.0.0.1:8000/api/docs`.

### Optional · Local AI tutor (Ollama)

```powershell
# 1) Install Ollama from https://ollama.com (the app expects http://127.0.0.1:11434)
# 2) Pull a model — phi4-mini is recommended and auto-selected:
ollama pull phi4-mini
#    lightweight alternative (reasoning model; the backend handles its "think" mode):
ollama pull deepseek-r1:1.5b
```

No configuration is needed: the sidebar shows **Ollama (Local AI Tutor)** status and models. Click **Ask AI Tutor** in any lookup popover (or the sparkle button on a vocabulary entry) and pick a chip such as *Explain in context*. If the server is not running the tutor reports **Offline** gracefully; nothing else in the app depends on it. Override the server URL with `TINYASR_OLLAMA_URL` (or `OLLAMA_BASE_URL`).

### Optional · Offline translation engines

```powershell
python -m pip install torch transformers sentencepiece tokenizers
```

Then pick **Offline — Marian EN-FA** (~240 MB) or **Offline — NLLB-200 600M** (higher accuracy, ~2.3 GB weights) in the sidebar. Model weights are downloaded once from Hugging Face on first use and cached in the standard Hugging Face cache. To stay strictly offline/cached-only, set `TINYASR_LOCAL_TRANSLATOR_ALLOW_DOWNLOAD=0` (or `HF_HUB_OFFLINE=1`). For a CPU-only PyTorch wheel use the index URL from [pytorch.org](https://pytorch.org/get-started/locally/).

### A quick tour

1. **Load media** — drop a file, browse, or paste a direct `https://…/video.mp4` link. The file card shows kind, duration, size and language.
2. **Live Player & Subtitles** — press play. Captions appear over the video within a second or two; the live transcript builds on the right. Drag the caption block by its handle, adjust **Font size** / **Backdrop**, try fullscreen (`F`), or click a word to look it up (playback auto-pauses by default).
3. **Explore lookups** — in the popover, click a word inside the context sentence or a definition to open a nested card; use **Back**, the breadcrumb, or `Esc` to step back. **Save word** adds it to the notebook; **Ask AI Tutor** explains it with your local Ollama model. Use **Export transcript** (SRT / TXT) for finalized live captions.
4. **Vocabulary** — browse, search, filter, play pronunciations, delete, or export CSV/JSON (Anki-friendly).
5. **File Export (Batch)** — for offline, full-context results choose language, formats (TXT/SRT/JSON), output folder and advanced options; watch SSE progress and download the outputs when finished.
6. **Temp storage** — the sidebar widget shows current scratch usage with a **Clean now** button.

### Keyboard shortcuts

| Keys | Action |
|---|---|
| `Space` | Play / pause the live player |
| `←` / `→` | Seek back / forward 5 seconds |
| `F` | Fullscreen the player wrapper (video + subtitles) |
| `F11` | Native window fullscreen (Electron desktop app) |
| `Esc` | Close the top lookup popover → tutor panel → fullscreen |

Shortcuts are ignored while typing in an `<input>`, `<textarea>`, `<select>` or contenteditable element.

### Configuration

| Environment variable | Default | Purpose |
|---|---|---|
| `TINYASR_UI_TMP` | `<project>/tmp` | Scratch root for uploads, extracted WAV/PCM and per-run workspaces |
| `TINYASR_DATA_DIR` | `<project>/data` | Directory containing the SQLite database |
| `TINYASR_VOCAB_DB` | `<data>/vocab.db` | Explicit SQLite file path (vocabulary + lookup cache) |
| `TINYASR_LIB` | `tinyasr_repo/target/release/tinyasr.dll` | TinyASR shared library path (also auto-detected next to modules) |
| `FFMPEG_BIN` | auto (`PATH`, `C:\bin\ffmpeg.exe`) | ffmpeg executable |
| `TINYASR_OLLAMA_URL` / `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama server |
| `TINYASR_LOCAL_TRANSLATOR` | `marian-en-fa` | Default offline engine for API callers (`marian-en-fa` or `nllb-200-distilled-600M`) |
| `TINYASR_LOCAL_TRANSLATOR_ALLOW_DOWNLOAD` | `1` | Set `0` to forbid Hugging Face downloads (cached-only offline mode) |
| `TINYASR_PYTHON` / `PYTHON` | auto-detected | Python executable used by Electron to spawn the backend |

The sidebar stores its preferences (`lang`, beam, threads, paragraphs, translation mode/engine/fallback, Ollama model, UI language, theme, overlay size/backdrop/position) in the browser/Electron `localStorage`.

---

## Project Structure

```text
PGS-FrameTalk/
├─ app.py                     # FastAPI backend: REST, SSE batch progress, WebSocket live engine, Ollama proxy
├─ lookup_service.py          # Dictionary + translation + SQLite cache + vocabulary notebook (online / Marian / NLLB)
├─ tinyasr_wrapper.py         # ctypes bindings for the TinyASR C API v10 (kept intact)
├─ transcribe.py              # CLI batch pipeline + shared helpers imported by app.py (kept intact)
├─ requirements.txt           # core deps (fastapi, uvicorn, websockets) + clearly separated optional extras
├─ run_ui.bat                 # one-click browser launcher (http://127.0.0.1:8000)
├─ run_desktop.bat            # one-click Electron desktop launcher
├─ smoke_test.py              # engine / CLI smoke test (stdlib only)
├─ verify_ui.py               # backend + WebSocket UI verification
├─ verify_upgrade.py          # learning & playback upgrade verification (offline mocks)
├─ static/
│  ├─ index.html              # single-page UI (EN / FA, dark / light)
│  ├─ favicon.svg
│  ├─ css/style.css           # theme, layout, fullscreen overlay, popover stack, tutor, vocabulary
│  ├─ js/app.js               # state, player, WebSocket, lookup stack, AI tutor, vocabulary, shortcuts
│  ├─ js/i18n.js              # 380 EN + 380 FA strings (identical key sets)
│  └─ fonts/                  # bundled Inter + Vazirmatn variable fonts (OFL)
├─ electron/
│  ├─ main.js                 # free-port backend spawn, native window, zero-copy picker, tmp wipe on quit
│  ├─ preload.js              # contextBridge API (sandboxed renderer)
│  ├─ package.json            # name "pgs-frametalk", productName "PGS-FrameTalk", electron ^38.8.6
│  └─ package-lock.json
├─ images/
│  ├─ 01-live-player.png      # README screenshots (2× DPR, captured from the Electron app)
│  ├─ 02-lookup-popover.png
│  ├─ 03-ai-tutor.png
│  ├─ 04-vocabulary.png
│  ├─ 05-settings.png
│  └─ README.md               # screenshot notes (legacy 1.png–6.jpg stay local-only and are git-ignored)
├─ tests/
│  ├─ verify_browser.py       # optional real-browser UI test (Selenium + headless Chrome; skips gracefully)
│  ├─ make_fixtures.py        # regenerates the synthetic test media with Edge TTS + ffmpeg
│  └─ fixtures/README.md      # fixture origins (the media files themselves are git-ignored)
├─ README.md
└─ .gitignore

# local-only, never committed:
#   data/vocab.db             SQLite vocabulary notebook + lookup cache
#   models/*.tzf|onnx|tpar    decompressed TinyASR weights (auto-inflated from tinyasr_repo/models/*.gz)
#   tinyasr_repo/             third-party TinyASR clone + Rust build output
#   output/                   generated transcripts (TXT/SRT/JSON)
#   tmp/                      uploads, extracted audio, per-run workspaces
#   electron/node_modules/    Electron binaries
#   tests/fixtures/*.mp4|mkv|mp3|wav   synthetic media (regenerate with tests/make_fixtures.py)
```

### API reference (selected)

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | App name/version, CPU cores, recommended threads, ffmpeg/library/models status, upload limits |
| `POST` | `/api/files` | Upload raw media bytes (≤ 16 GiB) into `tmp/` |
| `POST` | `/api/url` | Register a direct media URL (streaming pages are rejected) |
| `POST` | `/api/local-file` | Register a local path chosen in Electron (zero-copy playback) |
| `GET` | `/api/media/{id}` | Range-capable media streaming; `?audio=1` serves the extracted 16 kHz WAV fallback |
| `POST` | `/api/batch` · `GET /api/batch/{id}/events` | Start a full-context batch job / stream progress via **SSE** |
| `POST` | `/api/batch/{id}/cancel` · `GET /api/batch/{id}/download/{fmt}` | Cancel a job / download TXT, SRT or JSON |
| `WS` | `/ws/live/{file_id}` | Live streaming session: `sync`, `reset`, `partial`, `cues`, `finished` |
| `POST` | `/api/lookup` | Translate + dictionary + context lookup (online or offline mode, SQLite-cached) |
| `GET` | `/api/translate/status?engine=…` | Offline engine availability, load state, device and errors |
| `GET` `POST` | `/api/vocab` · `DELETE /api/vocab/{id}` · `GET /api/vocab/export?format=csv` (or `json`) | Vocabulary notebook CRUD + export |
| `GET` `POST` | `/api/ollama/status` · `/api/ollama/ask` | Probe local Ollama + installed models / stream tutor answers (SSE) |
| `POST` | `/api/temp-clean` · `GET /api/temp-status` | Scratch usage and one-click cleanup |

---

## Verification & Tests

Every script is self-contained (local servers on free ports, temporary workspaces) and prints a pass/fail line per check.

```powershell
python smoke_test.py            # 9 checks  — DLL/ctypes, ffmpeg, models, CLI, silence EN/FA/auto, EN + FA fixtures
python verify_ui.py             # 53 checks — server, assets, uploads, Range streaming, batch SSE, cancel, live WS + seek + RTL
python verify_upgrade.py        # 77 checks — tmp hygiene, lookup cache/fallback, vocab CRUD/export, AI/UI wiring, i18n parity
python tests\verify_browser.py  # optional Selenium checks against a real headless Chrome (skips if no matching driver)
```

Verified locally on Windows / Python 3.13: **`smoke_test.py` 9/9**, **`verify_ui.py` 53/53** (one optional long-file cancellation check is skipped when `test.mp4` is absent), **`verify_upgrade.py` 77/77**.

- `verify_ui.py` boots `app.py` on a free port and exercises uploads, HTTP Range (`206`/`416`/`HEAD`), WAV fallback, selective batch outputs, SSE progress/ETA/speed, downloads, API error paths, and live WebSocket streaming (partials, committed cues, seek reset, finish flush, tinylid Persian detection).
- `verify_upgrade.py` runs fully offline against mock Dictionary / Google / MyMemory / Range servers: lookup cache + fallback, offline-engine stubs, vocabulary CRUD + CSV/JSON export, bilingual error strings, fullscreen wrapper wiring, dynamic RTL/LTR, tokenizer, auto-scroll guard, shortcuts, EN/FA key parity, and a shutdown test that asserts `tmp/` is left empty.
- **Test fixtures are not committed** (media is git-ignored). They are small synthetic files: 3 s silence WAV, English/Persian neural-TTS voice notes, and two short videos muxed with those notes. Regenerate them with:

  ```powershell
  python -m pip install edge-tts
  python tests\make_fixtures.py          # writes tests/fixtures/*  (requires ffmpeg)
  ```

  See [`tests/fixtures/README.md`](tests/fixtures/README.md) for origins and options.

- **Rebuilding TinyASR** after updating the clone: `cd tinyasr_repo && cargo build --release --features c-api` (the `cdylib` entry in `[lib] crate-type` must stay). The wrapper refuses a DLL whose `tinyasr_version()` is not 10.

---

## Privacy & Local-First

- **Everything you play stays on your machine.** Media, extracted audio, subtitles, transcripts and your vocabulary live under `tmp/` and `data/`. There are no accounts, no telemetry, no analytics, no API keys and no cloud speech/LLM services. Speech recognition runs on your CPU through TinyASR.
- **Scratch data is disposable by design.** `run_desktop.bat` / Electron delete the backend process tree and empty `tmp/` on every exit; `run_ui.bat` does the same after the server exits; stale workspaces from crashed runs are removed at startup; cached WAVs are released when a live session closes. The **Temp storage** widget shows and clears usage.
- **Only three optional network touchpoints exist:**
  1. **Online (Fast) lookup** (default) sends the clicked word/phrase and context sentence to the public Google Translate endpoint (MyMemory as fallback) and the looked-up word to the Free Dictionary API. Switch **Translation mode** to *Offline — Marian EN-FA* or *Offline — NLLB-200* for zero-network translation.
  2. **Offline model download** — the first offline lookup fetches the chosen Hugging Face model once; set `TINYASR_LOCAL_TRANSLATOR_ALLOW_DOWNLOAD=0` / `HF_HUB_OFFLINE=1` to forbid downloads.
  3. **Ollama** — the AI tutor talks only to `http://127.0.0.1:11434` on your machine. No request ever leaves localhost for AI answers.
- **Direct media URLs**: if you paste a link, `ffmpeg` reads it directly; nothing else is contacted.
- The local API binds `127.0.0.1` only; output folders and *Open output folder* are restricted to the workspace directory.

---

## Engineering Notes & Limitations

- **Core engine kept intact** — `transcribe.py` and `tinyasr_wrapper.py` are untouched by the UI/learning work; `app.py` reuses the CLI helpers (`ffmpeg` detection, model inflation/selection, text/SRT formatting).
- **Batch vs live segmentation** — batch mode runs TinyASR's full-context second pass and produces paragraph-aware SRT cues; live mode commits phrase-by-phrase from a streaming session, so a sentence can be split across cues (e.g. `Today we are testing … on a` / `real recording.`). Both are honest to the model output.
- **Seek semantics** — the live engine frees the current session and starts a new one at the seek position; earlier cues are kept and re-transcribed ranges replace overlapping ones. Seeking is also what produces the clean single-cue frame in screenshot 01.
- **Progress semantics** — batch progress is decoded position divided by WAV duration (the raw C progress is relative to audio pushed so far, so it is computed). Reported `speedup_realtime` is audio duration ÷ transcription wall time, matching the CLI benchmark.
- **Auto-scroll guard** — manual scroll up pauses transcript auto-scroll and shows *Jump to latest ↓*; new cues no longer yank the view until the user clicks it or scrolls back to the bottom.
- **Security scope** — a single-user local tool: no authentication, `127.0.0.1` binding, path checks for workspace-only output folders, upload cap 16 GiB, Electron renderer sandboxed with a minimal preload bridge, external links opened in the system browser.
- **Platform notes** — the one-click launchers are Windows `.bat` files; the backend runs anywhere Python + ffmpeg + the native TinyASR library run. YouTube/Aparat/Vimeo pages are intentionally unsupported (direct media URLs only). The lookup direction is English → Persian (Persian UI + English learning).
- **Known model behavior** — with beam > 1, TinyASR's beam search can drop low-confidence trailing phrases on synthetic TTS clips (see the CLI docs in the code); real speech may differ. The app reports exactly what the model returns.

---

## Acknowledgements

- **[TinyASR](https://github.com/dkaraush/tinyasr)** by dkaraush and the **TinyASR** models by [TelegramMessenger](https://huggingface.co/TelegramMessenger/TinyASR) — speech recognition engine, Silero VAD, `tinypar`, `tinylid` (TinyASR is GPL-3.0-or-later; its source, binaries and weights are not redistributed in this repository — clone and build them locally).
- **Hugging Face models**: [`omid1989ahmadi/marian-en-fa`](https://huggingface.co/omid1989ahmadi/marian-en-fa) and [`facebook/nllb-200-distilled-600M`](https://huggingface.co/facebook/nllb-200-distilled-600M).
- **[Ollama](https://ollama.com)** for making local LLM serving trivial, and the `phi4-mini` / `deepseek-r1` model authors.
- **[Language Reactor](https://www.languagereactor.com/)** for the dual-subtitle learning inspiration.
- **Free Dictionary API** (`dictionaryapi.dev`), Google Translate public endpoint, MyMemory; **FastAPI**, **Uvicorn**, **Electron**, and the **Inter** & **Vazirmatn** typefaces (SIL OFL).

*No media files are bundled in the repository. The product-tour screenshots (`01`–`05`) use a synthetic solid-colour fixture generated locally; the real-world showcase (`1.png`–`6.jpg`) contains third-party film frames captured from the author's own playback sessions.*
