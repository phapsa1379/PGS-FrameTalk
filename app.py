#!/usr/bin/env python3
"""Local web UI backend for PGS-FrameTalk (TinyASR speech engine).

A lightweight FastAPI server that wraps the existing ``tinyasr_wrapper.py`` ctypes API and
reuses the helpers in ``transcribe.py`` (ffmpeg detection, model selection/inflation, text/SRT
formatting) without changing the existing CLI behaviour.

Two modes are exposed to the browser:

* **Batch transcription (full-context second pass)** - ``POST /api/batch`` starts a background
  job (``Models.new_file``) and progress is streamed with Server-Sent Events
  (``GET /api/batch/{id}/events``). Selected outputs (TXT / SRT / JSON) are written to the
  chosen folder inside the workspace and can be downloaded or opened in Explorer.
* **Live playback & real-time subtitles (streaming)** - ``WS /ws/live/{file_id}`` keeps a
  TinyASR ``Session`` in sync with the HTML5 media player: the page reports the player clock,
  the server feeds the matching 16 kHz PCM to ``Session.push`` and pushes partial/committed
  words + cues back. Seeking resets the session at the new position.

Media files are uploaded to a temporary workspace inside the project's local ``tmp/`` folder
(never the system ``%TEMP%`` on C:), cleaned up automatically when replaced / no longer needed,
and wiped on startup (stale runs) and shutdown. Uploaded media is served with HTTP Range
(206 Partial Content) support so the browser can seek freely.

Direct media URLs (``.mp4``, ``.mp3``, ...) can be played in place and piped straight into
ffmpeg without copying the video to disk; streaming pages (YouTube, Aparat, ...) are rejected.

Additional endpoints:

* ``GET /api/temp-status`` / ``POST /api/temp-clean`` - local temp disk usage and cleanup.
* ``POST /api/url`` - register a direct media URL (Batch + Live modes).
* ``POST /api/local-file`` - register a local file path picked by Electron (zero-copy playback).
* ``POST /api/lookup`` - free dictionary + Persian translation with a SQLite cache; supports
  Online (Google/MyMemory) and Offline (Marian EN→FA or NLLB-200 600M local HuggingFace models).
* ``GET /api/translate/status?engine=...`` - selected offline model status (deps, cached/loaded, device).
* ``GET/POST/DELETE /api/vocab`` + ``GET /api/vocab/export`` - vocabulary notebook (CSV/JSON).

Run:  python app.py  [--host 127.0.0.1] [--port 8000] [--open]
"""

from __future__ import annotations

import argparse
import asyncio
import atexit
import ctypes
import http.client
import json
import mimetypes
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
import wave
import webbrowser
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    import uvicorn
    from fastapi import FastAPI, Query, Request, WebSocket, WebSocketDisconnect
    from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
    from fastapi.staticfiles import StaticFiles
    from pydantic import BaseModel, Field
except ImportError as exc:  # pragma: no cover - friendly message before FastAPI is installed
    sys.stderr.write(
        "Missing web dependencies. Install them with:\n"
        "  python -m pip install -r requirements.txt\n"
        f"({exc})\n"
    )
    raise SystemExit(1)

import lookup_service
import transcribe as T
from tinyasr_wrapper import SAMPLE_RATE, TinyASR, TinyAsrError

APP_NAME = "PGS-FrameTalk"
APP_VERSION = "1.1.0"
STATIC_DIR = BASE_DIR / "static"
MODELS_DIR = BASE_DIR / "models"
REPO_MODELS_DIR = BASE_DIR / "tinyasr_repo" / "models"

# --------------------------------------------------------------------------- #
# Machine defaults
# --------------------------------------------------------------------------- #

CPU_COUNT = os.cpu_count() or 2
RECOMMENDED_THREADS = max(1, min(8, CPU_COUNT // 2))
MAX_THREADS = max(1, min(16, CPU_COUNT))
MAX_BEAM = 8
MAX_UPLOAD_BYTES = 16 * 1024 * 1024 * 1024  # 16 GiB (local tool)
DEFAULT_OUTPUT_DIR = "output/ui"

# Batch feeding: 1 s chunks keep progress/cancel responsive; output is chunk-size independent.
BATCH_CHUNK_SAMPLES = SAMPLE_RATE
# Live streaming: if the player clock jumps ahead further than this, restart the session.
MAX_FORWARD_JUMP_SEC = 2.5
BACK_JUMP_TOLERANCE_SEC = 0.12
# Live: starting a fresh session a few ms into playback still begins at 0 so the first word is kept.
ZERO_SNAP_SEC = 0.5

VIDEO_EXTS = {
    ".mp4", ".m4v", ".mkv", ".webm", ".mov", ".avi", ".wmv", ".flv",
    ".mpg", ".mpeg", ".ts", ".3gp", ".ogv",
}
AUDIO_EXTS = {
    ".mp3", ".wav", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".flac",
    ".wma", ".aiff", ".aif", ".amr", ".mka",
}
ALLOWED_EXTS = VIDEO_EXTS | AUDIO_EXTS

MEDIA_TYPES = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
    ".mkv": "video/x-matroska", ".mov": "video/quicktime", ".avi": "video/x-msvideo",
    ".wmv": "video/x-ms-wmv", ".flv": "video/x-flv", ".mpg": "video/mpeg",
    ".mpeg": "video/mpeg", ".ts": "video/mp2t", ".3gp": "video/3gpp", ".ogv": "video/ogg",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".oga": "audio/ogg",
    ".opus": "audio/ogg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".flac": "audio/flac",
    ".wma": "audio/x-ms-wma", ".aiff": "audio/aiff", ".aif": "audio/aiff",
    ".amr": "audio/amr", ".mka": "audio/x-matroska",
}

TERMINAL_STATUSES = {"done", "error", "cancelled"}
SUPPORTED_LANGS = {"auto", "en", "fa"}
OUTPUT_FORMATS = ("txt", "srt", "json")

# Streaming / video-platform pages are deliberately NOT supported: only direct media URLs
# (a plain .mp4/.mp3/... file) are accepted and piped into the HTML5 player and ffmpeg.
STREAMING_HOSTS = {
    "youtube.com", "youtu.be", "youtube-nocookie.com", "googlevideo.com",
    "aparat.com", "aparat.ir", "vimeo.com", "dailymotion.com", "dai.ly",
    "twitch.tv", "instagram.com", "facebook.com", "fb.watch", "tiktok.com",
    "twitter.com", "x.com", "soundcloud.com", "bitchute.com", "rumble.com",
    "ok.ru", "vk.com", "video.yandex.ru", "rutube.ru", "streamable.com",
    "castbox.fm", "podbean.com", "spotify.com", "music.apple.com", "deezer.com",
}
MAX_URL_LENGTH = 2048


# --------------------------------------------------------------------------- #
# Workspace temp directories (local project tmp/, auto-cleaned)
# --------------------------------------------------------------------------- #
#
# All transient data lives under ``<project>/tmp/run_<pid>_<token>/`` instead of the system
# %TEMP% directory: uploaded media, extracted 16 kHz WAVs and batch-job scratch folders.
# ``TINYASR_UI_TMP`` may redirect the tmp root (used by the verification scripts).
# Each server run owns one ``run_*`` workspace; stale workspaces from dead processes are wiped on
# startup and the current workspace is removed on shutdown.

def _make_tmp_root() -> Path:
    env_root = os.environ.get("TINYASR_UI_TMP")
    if env_root:
        return Path(env_root).expanduser().resolve()
    return (BASE_DIR / "tmp").resolve()


TMP_ROOT = _make_tmp_root()
TMP_ROOT.mkdir(parents=True, exist_ok=True)
RUN_NAME = f"run_{os.getpid()}_{uuid.uuid4().hex[:8]}"
UPLOAD_ROOT = TMP_ROOT / RUN_NAME
MEDIA_DIR = UPLOAD_ROOT / "media"
JOBS_DIR = UPLOAD_ROOT / "jobs"
for _dir in (UPLOAD_ROOT, MEDIA_DIR, JOBS_DIR):
    _dir.mkdir(parents=True, exist_ok=True)


def _pid_alive(pid: int) -> bool:
    """Best-effort check whether *pid* is still running (never signals/kills the process)."""
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        try:
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not handle:
                return False
            try:
                code = ctypes.c_ulong()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return False
                return code.value == STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _workspace_pid(name: str) -> Optional[int]:
    """Extract the owning PID from ``run_<pid>_<token>`` / legacy ``tinyasr_ui_<pid>`` names."""
    m = re.match(r"^(?:run|tinyasr_ui)_(\d+)(?:_|$)", name)
    return int(m.group(1)) if m else None


def _rmtree_retry(path: Path, attempts: int = 14, delay: float = 0.08) -> bool:
    """Delete a directory/file tree, retrying briefly on Windows ``PermissionError`` locks."""
    path = Path(path)
    if not path.exists():
        return True
    for attempt in range(max(1, attempts)):
        try:
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=False)
            else:
                path.unlink()
            return True
        except FileNotFoundError:
            return True
        except OSError:
            # Windows: a reader (wave/ffmpeg/antivirus) may still hold a handle for a few ms.
            if attempt >= attempts - 1:
                break
            time.sleep(delay)
    # Last resort: best-effort rmtree and report whether it is gone.
    try:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        elif path.exists():
            path.unlink()
    except OSError:
        pass
    return not path.exists()


def _schedule_rmtree_retry(path: Path, delay: float = 0.4, attempts: int = 20) -> None:
    """Background retry for folders that were still locked when the request returned."""
    path = Path(path)

    def _worker() -> None:
        for _ in range(attempts):
            if not path.exists():
                return
            if _rmtree_retry(path, attempts=2, delay=0.05):
                return
            time.sleep(delay)

    threading.Thread(target=_worker, name="tmp-cleanup-retry", daemon=True).start()


def _wipe_tmp_root(keep_names: Optional[set[str]] = None, origin: str = "startup") -> int:
    """Unconditionally remove every entry inside ``tmp/`` except *keep_names* (the current run).

    This guarantees a crash, forced-close or leftover folder from an older build never lingers
    in the local temp root. Each item is removed with short Windows lock retries.
    """
    keep = set(keep_names or ())
    removed = 0
    freed = 0
    try:
        entries = list(TMP_ROOT.iterdir())
    except OSError:
        return 0
    for entry in entries:
        if entry.name in keep:
            continue
        try:
            size = _dir_size(entry) if entry.is_dir() else entry.stat().st_size
            if entry.is_dir() and not entry.is_symlink():
                ok = _rmtree_retry(entry, attempts=12, delay=0.08)
                if not ok:
                    ok = not entry.exists()
            else:
                try:
                    entry.unlink()
                    ok = True
                except OSError:
                    ok = not entry.exists()
            if ok or not entry.exists():
                removed += 1
                freed += size
        except OSError:
            continue
    if removed:
        print(
            f"[tmp] {origin} cleanup: removed {removed} leftover item(s), freed {freed / (1024 * 1024):.2f} MB",
            flush=True,
        )
    return removed


def _cleanup_stale_workspaces() -> int:
    """Startup: wipe ALL old subfolders/files inside tmp/ except the current run workspace."""
    return _wipe_tmp_root({RUN_NAME}, "startup")

def _dir_size(path: Path) -> int:
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for fname in files:
                try:
                    total += os.path.getsize(os.path.join(root, fname))
                except OSError:
                    pass
    except OSError:
        pass
    return total


# --------------------------------------------------------------------------- #
# Tracked external processes (ffmpeg/ffprobe) so they can be cancelled/killed
# --------------------------------------------------------------------------- #

_PROC_LOCK = threading.Lock()
_ACTIVE_PROCS: dict[int, dict[str, Any]] = {}


def _terminate_proc(proc: Any) -> None:
    try:
        if proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=1.0)
            return
        except Exception:  # noqa: BLE001
            pass
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
        try:
            proc.wait(timeout=1.0)
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        pass


def _run_cmd_tracked(
    cmd: list[str],
    *,
    file_id: Optional[str] = None,
    job_id: Optional[str] = None,
    timeout: Optional[float] = None,
) -> tuple[int, str, str]:
    """Run a subprocess while tracking it so session-close/shutdown can kill it."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )
    entry = {"proc": proc, "file_id": file_id, "job_id": job_id}
    with _PROC_LOCK:
        _ACTIVE_PROCS[int(proc.pid)] = entry
    try:
        if timeout is not None:
            try:
                out, err = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                _terminate_proc(proc)
                out, err = proc.communicate()
                return -1, out or "", err or ""
        else:
            out, err = proc.communicate()
        return int(proc.returncode or 0), out or "", err or ""
    finally:
        with _PROC_LOCK:
            _ACTIVE_PROCS.pop(int(proc.pid), None)


def _kill_active_procs(
    *,
    file_id: Optional[str] = None,
    job_id: Optional[str] = None,
) -> int:
    """Terminate tracked ffmpeg/ffprobe processes matching *file_id* or *job_id*."""
    with _PROC_LOCK:
        entries = list(_ACTIVE_PROCS.values())
    killed = 0
    for entry in entries:
        if file_id is None and job_id is None:
            match = True
        else:
            match = False
            if file_id is not None and entry.get("file_id") == file_id:
                match = True
            if job_id is not None and entry.get("job_id") == job_id:
                match = True
        if match:
            _terminate_proc(entry.get("proc"))
            killed += 1
    return killed


_CLEANUP_LOCK = threading.RLock()


def _cleanup_workspace() -> None:
    """Wipe this run's temp workspace (idempotent; safe to call from lifespan + atexit)."""
    with _CLEANUP_LOCK:
        if not _rmtree_retry(UPLOAD_ROOT, attempts=14, delay=0.1):
            _schedule_rmtree_retry(UPLOAD_ROOT)


def _cancel_all_jobs_only() -> None:
    with JOBS_LOCK:
        jobs = list(JOBS.values())
    for job in jobs:
        try:
            if job.status in ("queued", "running"):
                job.cancel_event.set()
        except Exception:  # noqa: BLE001
            pass


def _shutdown_cleanup() -> None:
    """Clean shutdown hook: stop work, remove this run's workspace and stale leftovers."""
    with _CLEANUP_LOCK:
        # 1) ask jobs to stop and kill any external ffmpeg/ffprobe child processes.
        try:
            _cancel_all_jobs_only()
        except Exception:  # noqa: BLE001
            pass
        try:
            _kill_active_procs()
        except Exception:  # noqa: BLE001
            pass
        # 2) give running job threads a brief chance to close their scratch WAV handles.
        try:
            with JOBS_LOCK:
                threads = [job.thread for job in JOBS.values() if job.thread is not None and job.thread.is_alive()]
            deadline = time.time() + 2.0
            for th in threads:
                remaining = deadline - time.time()
                if remaining <= 0:
                    break
                th.join(timeout=min(0.5, remaining))
        except Exception:  # noqa: BLE001
            pass
        # 3) wipe this run's workspace (retrying on transient Windows locks).
        _cleanup_workspace()
        # 4) guarantee tmp/ is completely empty on shutdown (no leftover folders/files).
        try:
            _wipe_tmp_root(set(), "shutdown")
        except Exception:  # noqa: BLE001
            pass


# Windows console close/logoff/shutdown events do not always run atexit/uvicorn shutdown.
_WIN_CONSOLE_HANDLER = None


def _install_windows_console_handler() -> None:
    global _WIN_CONSOLE_HANDLER
    if os.name != "nt" or _WIN_CONSOLE_HANDLER is not None:
        return
    try:
        HANDLER = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_uint)

        def _handler(event: int) -> bool:
            # CTRL_C_EVENT=0, CTRL_BREAK_EVENT=1, CTRL_CLOSE_EVENT=2, CTRL_LOGOFF_EVENT=5, CTRL_SHUTDOWN_EVENT=6
            if event in (2, 5, 6, 1):
                try:
                    _shutdown_cleanup()
                except Exception:  # noqa: BLE001
                    pass
            return False  # let the default handler terminate the process

        _WIN_CONSOLE_HANDLER = HANDLER(_handler)
        ctypes.windll.kernel32.SetConsoleCtrlHandler(_WIN_CONSOLE_HANDLER, True)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        _WIN_CONSOLE_HANDLER = None


atexit.register(_shutdown_cleanup)
_install_windows_console_handler()
# Clean stale workspaces from crashed / killed runs right away (also re-run in lifespan startup).
_cleanup_stale_workspaces()


# --------------------------------------------------------------------------- #
# Lazy singletons / helpers
# --------------------------------------------------------------------------- #

_tiny_lock = threading.Lock()
_tiny_instance: Optional[TinyASR] = None
_tiny_error: Optional[str] = None
_tiny_checked = False

_ffmpeg_lock = threading.Lock()
_ffmpeg_path: Optional[str] = None


def get_tiny() -> TinyASR:
    """Load the shared library once; TinyASR only holds the CDLL (safe to share)."""
    global _tiny_instance, _tiny_error, _tiny_checked
    if _tiny_instance is not None:
        return _tiny_instance
    with _tiny_lock:
        if _tiny_instance is None:
            try:
                _tiny_instance = TinyASR()
                _tiny_error = None
            except Exception as exc:  # noqa: BLE001 - surfaced by /api/health and jobs
                _tiny_error = str(exc)
                raise
        _tiny_checked = True
        return _tiny_instance


def ffmpeg_path() -> str:
    global _ffmpeg_path
    if _ffmpeg_path:
        return _ffmpeg_path
    with _ffmpeg_lock:
        if not _ffmpeg_path:
            _ffmpeg_path = T.find_ffmpeg()
    return _ffmpeg_path


def find_ffprobe(ffmpeg: str) -> Optional[str]:
    candidates: list[str] = []
    env_bin = os.environ.get("FFPROBE_BIN")
    if env_bin:
        candidates.append(env_bin)
    name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
    candidates.append(str(Path(ffmpeg).with_name(name)))
    which = shutil.which("ffprobe")
    if which:
        candidates.append(which)
    if os.name == "nt":
        candidates.extend([r"C:\bin\ffprobe.exe", r"C:\ffmpeg\bin\ffprobe.exe"])
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def probe_media(path: "Path | str", ffmpeg: str, owner_id: Optional[str] = None) -> dict[str, Any]:
    """Best-effort ffprobe metadata for a local path or direct URL; never raises."""
    out: dict[str, Any] = {"duration": None, "has_video": None, "has_audio": None, "format": None}
    ffprobe = find_ffprobe(ffmpeg)
    if not ffprobe:
        return out
    try:
        rc, stdout, _stderr = _run_cmd_tracked(
            [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            file_id=owner_id,
            timeout=30.0,
        )
        if rc != 0:
            return out
        data = json.loads(stdout or "{}")
    except Exception:  # noqa: BLE001
        return out
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    has_video = any(
        s.get("codec_type") == "video" and not ((s.get("disposition") or {}).get("attached_pic"))
        for s in streams
    )
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    duration: Optional[float] = None
    for candidate in [fmt.get("duration")] + [s.get("duration") for s in streams if s.get("codec_type") == "audio"]:
        try:
            if candidate not in (None, "N/A"):
                duration = float(candidate)
                if duration > 0:
                    break
        except (TypeError, ValueError):
            continue
    out.update(
        duration=round(duration, 3) if duration else None,
        has_video=has_video,
        has_audio=has_audio,
        format=fmt.get("format_name"),
    )
    return out


def api_error(status: int, code: str, message: str = "") -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def resolve_threads(raw: int) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 0
    if value <= 0:
        return RECOMMENDED_THREADS
    return max(1, min(64, value))


def normalize_lang(raw: Any) -> str:
    try:
        lang = T.normalize_lang(str(raw or "auto"))
    except Exception:  # noqa: BLE001
        return "auto"
    return lang if lang in SUPPORTED_LANGS else "auto"


def normalize_formats(raw: Any) -> list[str]:
    if not isinstance(raw, (list, tuple)):
        return []
    seen: list[str] = []
    for item in raw:
        fmt = str(item).strip().lower().lstrip(".")
        if fmt in OUTPUT_FORMATS and fmt not in seen:
            seen.append(fmt)
    return [fmt for fmt in OUTPUT_FORMATS if fmt in seen]


def safe_basename(filename: str) -> str:
    stem = Path(filename).stem or "transcript"
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" .")
    return stem or "transcript"


def resolve_output_dir(raw: Any) -> Path:
    text = str(raw or "").strip() or DEFAULT_OUTPUT_DIR
    p = Path(text).expanduser()
    if not p.is_absolute():
        p = BASE_DIR / p
    p = p.resolve()
    base = BASE_DIR.resolve()
    try:
        p.relative_to(base)
    except ValueError as exc:
        raise ValueError("output_dir_outside_workspace") from exc
    return p


def rel_to_workspace(path: Path) -> str:
    try:
        return path.resolve().relative_to(BASE_DIR.resolve()).as_posix()
    except ValueError:
        return str(path)


def parse_range_header(header: str, size: int) -> Optional[tuple[int, int]]:
    """Parse a single-range 'bytes=' header. Returns (start, end) inclusive or None if unsatisfiable."""
    if not header:
        return None
    m = re.match(r"^\s*bytes\s*=\s*(\d*)\s*-\s*(\d*)\s*(?:,.*)?$", header)
    if not m:
        return None
    start_s, end_s = m.group(1), m.group(2)
    if start_s == "" and end_s == "":
        return None
    if start_s == "":
        # suffix range: last N bytes
        try:
            suffix = int(end_s)
        except ValueError:
            return None
        if suffix <= 0:
            return None
        start = max(0, size - suffix)
        end = size - 1
    else:
        try:
            start = int(start_s)
            end = int(end_s) if end_s else size - 1
        except ValueError:
            return None
        end = min(end, size - 1)
    if start < 0 or start >= size or end < start:
        return None
    return start, end


def ranged_response(path: Path, request: Request, media_type: str, extra_headers: Optional[dict[str, str]] = None) -> Response:
    """Serve a file inline with HTTP Range / 206 Partial Content support."""
    try:
        size = path.stat().st_size
    except OSError:
        return api_error(404, "file_not_found", "media file is missing")
    base_headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}
    if extra_headers:
        base_headers.update(extra_headers)
    range_header = request.headers.get("range")
    is_head = request.method.upper() == "HEAD"
    # Multi-range requests (rare for media) are answered with the full representation, as RFC 9110 allows.
    if not range_header or "," in range_header:
        headers = dict(base_headers)
        headers["Content-Length"] = str(size)
        if is_head:
            return Response(status_code=200, media_type=media_type, headers=headers)
        return FileResponse(path, media_type=media_type, headers=base_headers)

    parsed = parse_range_header(range_header, size)
    if parsed is None:
        headers = dict(base_headers)
        headers["Content-Range"] = f"bytes */{size}"
        return Response(status_code=416, headers=headers)
    start, end = parsed
    length = end - start + 1
    headers = dict(base_headers)
    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    headers["Content-Length"] = str(length)
    if is_head:
        return Response(status_code=206, media_type=media_type, headers=headers)

    def iterator():
        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                data = fh.read(min(256 * 1024, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    return StreamingResponse(iterator(), status_code=206, media_type=media_type, headers=headers)


# --------------------------------------------------------------------------- #
# Uploaded media registry
# --------------------------------------------------------------------------- #

@dataclass
class MediaFile:
    id: str
    name: str
    path: Path
    size: int
    ext: str
    kind: str  # "video" | "audio"
    media_type: str
    duration: Optional[float] = None
    has_video: Optional[bool] = None
    has_audio: Optional[bool] = None
    source: str = "upload"  # "upload" | "url" | "local" (Electron native picker, zero copy)
    url: Optional[str] = None  # direct remote URL when source == "url"
    created: float = field(default_factory=time.time)
    wav_path: Optional[Path] = None
    wav_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def is_url(self) -> bool:
        return self.source == "url" and bool(self.url)

    @property
    def input_ref(self) -> str:
        """What ffmpeg/ffprobe should read: a local file path or the direct URL."""
        return str(self.url) if self.is_url else str(self.path)

    def available(self) -> bool:
        return self.is_url or self.path.is_file()

    def folder(self) -> Path:
        return MEDIA_DIR / self.id

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "ext": self.ext,
            "kind": self.kind,
            "size": self.size,
            "duration": self.duration,
            "has_video": self.has_video,
            "has_audio": self.has_audio,
            "media_type": self.media_type,
            "source": self.source if self.is_url or self.source == "local" else "upload",
            "remote": self.is_url,
            "local": self.source == "local",
            # Uploads stream from the temp workspace; URLs and Electron-picked local files play in place.
            "url": self.url if self.is_url else f"/api/media/{self.id}",
            "audio_url": f"/api/media/{self.id}?audio=1",
        }


FILES: dict[str, MediaFile] = {}
FILES_LOCK = threading.RLock()
# Number of live WebSocket sessions currently attached to each media id (guards early deletion).
LIVE_USERS: dict[str, int] = {}
# Live engine instances per media id: force-close their open WAV handles before deleting on Windows.
LIVE_ENGINES_LOCK = threading.Lock()
LIVE_ENGINES: dict[str, set[Any]] = {}


def _release_live_handles(file_id: str) -> None:
    with LIVE_ENGINES_LOCK:
        engines = list(LIVE_ENGINES.get(file_id, ()))
    for engine in engines:
        try:
            engine.release_file_handle()
        except Exception:  # noqa: BLE001
            pass


def _extract_audio_tracked(
    ffmpeg: str,
    input_ref: "Path | str",
    wav_path: Path,
    *,
    file_id: Optional[str] = None,
    job_id: Optional[str] = None,
    check_cancel: Optional[Any] = None,
) -> None:
    """Same ffmpeg extraction as transcribe.extract_audio, but cancellable/killable on close."""
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel", "error",
        "-nostdin",
        "-y",
        "-i", str(input_ref),
        "-map", "0:a:0",
        "-vn", "-sn", "-dn",
        "-ac", "1",
        "-ar", str(SAMPLE_RATE),
        "-c:a", "pcm_s16le",
        "-f", "wav",
        str(wav_path),
    ]
    rc, stdout, stderr = _run_cmd_tracked(cmd, file_id=file_id, job_id=job_id)
    if check_cancel is not None:
        check_cancel()
    if rc != 0 or not wav_path.is_file() or wav_path.stat().st_size == 0:
        detail = (stderr or stdout or "").strip()
        raise RuntimeError(
            f"ffmpeg failed to extract audio from '{input_ref}' (exit code {rc}): "
            f"{detail[-1500:] or 'no details'}"
        )


def ensure_wav(media: MediaFile) -> Path:
    """Extract (once, cached in the media's temp folder) a 16 kHz mono WAV for playback/live."""
    with media.wav_lock:
        if media.wav_path and media.wav_path.is_file():
            return media.wav_path
        ffmpeg = ffmpeg_path()
        folder = media.folder()
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "audio_16k.wav"
        part = folder / f"audio_{uuid.uuid4().hex[:6]}.part.wav"
        try:
            # For URL media ffmpeg reads the remote stream directly; no video copy touches the disk.
            _extract_audio_tracked(ffmpeg, media.input_ref, part, file_id=media.id)
            info = T.wav_info(part)
            os.replace(part, target)
        finally:
            try:
                if part.exists():
                    part.unlink()
            except OSError:
                pass
        media.wav_path = target
        if media.duration is None and info["rate"] > 0:
            media.duration = round(info["nframes"] / float(info["rate"]), 3)
        return target


# -- media lifecycle / temp cleanup helpers --------------------------------- #

def _active_job_ids_for(file_id: str) -> int:
    with JOBS_LOCK:
        return sum(
            1 for job in JOBS.values()
            if job.params.file_id == file_id and job.status in ("queued", "running")
        )


def _live_users(file_id: str) -> int:
    with FILES_LOCK:
        return int(LIVE_USERS.get(file_id, 0))


def _file_in_use(file_id: str) -> bool:
    return _active_job_ids_for(file_id) > 0 or _live_users(file_id) > 0


def _drop_media_artifacts(media: MediaFile) -> None:
    """Delete the media's temp folder (uploaded source + extracted WAV) from disk."""
    with media.wav_lock:
        media.wav_path = None
        folder = media.folder()
        if not _rmtree_retry(folder):
            _schedule_rmtree_retry(folder)


def _release_media_wav(media: MediaFile, force: bool = False) -> bool:
    """Delete the cached 16 kHz WAV if nothing uses it right now (keeps uploads playable)."""
    if not force and _file_in_use(media.id):
        return False
    with media.wav_lock:
        if not force and _file_in_use(media.id):
            return False
        wav = media.wav_path
        if wav is not None:
            try:
                if wav.exists():
                    wav.unlink()
            except OSError:
                return False
        media.wav_path = None
        # Remove the per-file folder when it no longer contains anything (URL media never has a
        # local source file, so the folder disappears completely after the WAV is released).
        folder = media.folder()
        try:
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        except OSError:
            pass
        return True


def _cancel_jobs_for_file(file_id: str) -> list[Job]:
    """Ask every queued/running job using *file_id* to stop and kill its ffmpeg children."""
    cancelled: list[Job] = []
    with JOBS_LOCK:
        candidates = [
            job for job in JOBS.values()
            if job.params.file_id == file_id and job.status in ("queued", "running")
        ]
    for job in candidates:
        try:
            job.cancel_event.set()
        except Exception:  # noqa: BLE001
            pass
        try:
            _kill_active_procs(job_id=job.id)
        except Exception:  # noqa: BLE001
            pass
        cancelled.append(job)
    try:
        _kill_active_procs(file_id=file_id)
    except Exception:  # noqa: BLE001
        pass
    return cancelled


def _remove_media_entry(file_id: str, force: bool = False) -> bool:
    """Unregister a media file and delete its temp folder. Refuses while a job/session uses it.

    With ``force=True`` (session close / replacing the active media) any running job/ffmpeg that
    still references the file is cancelled/killed first, then the folder is removed with retries.
    """
    if force:
        _cancel_jobs_for_file(file_id)
    with FILES_LOCK:
        media = FILES.get(file_id)
        if media is None:
            if force:
                # Even if already unregistered, release handles and make sure no folder is left.
                _cancel_jobs_for_file(file_id)
                _kill_active_procs(file_id=file_id)
                LIVE_USERS.pop(file_id, None)
                _release_live_handles(file_id)
                folder = MEDIA_DIR / file_id
                if folder.exists():
                    _rmtree_retry(folder)
                    if folder.exists():
                        _schedule_rmtree_retry(folder)
            return False
        if not force and _file_in_use(file_id):
            return False
        FILES.pop(file_id, None)
    if force:
        LIVE_USERS.pop(file_id, None)
        _kill_active_procs(file_id=file_id)
        _release_live_handles(file_id)
    _drop_media_artifacts(media)
    return True


def _purge_session_media(keep: set[str]) -> dict[str, Any]:
    """Page-close / replace hook: cancel jobs + ffmpeg and delete every non-kept media folder."""
    removed: list[str] = []
    waited_jobs: list[Job] = []
    with FILES_LOCK:
        ids = [fid for fid in list(FILES.keys()) if fid not in keep]
    for fid in ids:
        waited_jobs.extend(_cancel_jobs_for_file(fid))
        if _remove_media_entry(fid, force=True):
            removed.append(fid)
    # Also kill any in-flight extraction/probe tied to target ids even if they were unregistered.
    for fid in ids:
        _kill_active_procs(file_id=fid)
    # Give cancelled job threads a brief moment to release their scratch WAV handles.
    deadline = time.time() + 1.5
    for job in waited_jobs:
        th = job.thread
        if th is None:
            continue
        remaining = deadline - time.time()
        if remaining <= 0:
            break
        try:
            th.join(timeout=min(0.5, remaining))
        except Exception:  # noqa: BLE001
            pass
    # Remove any orphan folders/files inside MEDIA_DIR that no kept media owns.
    with FILES_LOCK:
        valid_ids = set(FILES.keys()) | keep
    for _attempt in range(4):
        leftovers = False
        try:
            for entry in list(MEDIA_DIR.iterdir()):
                if entry.name in valid_ids:
                    continue
                if entry.is_dir():
                    if not _rmtree_retry(entry, attempts=3, delay=0.06):
                        leftovers = True
                else:
                    try:
                        entry.unlink()
                    except OSError:
                        leftovers = True
        except OSError:
            break
        if not leftovers:
            break
        time.sleep(0.08)
    # Remove job scratch folders that no still-running kept job needs.
    with JOBS_LOCK:
        active_job_dirs = {
            job.tmp_dir.name for job in JOBS.values()
            if job.status in ("queued", "running") and job.tmp_dir is not None
            and job.params.file_id in keep
        }
    for _attempt in range(3):
        leftovers = False
        try:
            for entry in list(JOBS_DIR.iterdir()):
                if entry.name in active_job_dirs:
                    continue
                if entry.is_dir():
                    if not _rmtree_retry(entry, attempts=3, delay=0.06):
                        leftovers = True
                else:
                    try:
                        entry.unlink()
                    except OSError:
                        leftovers = True
        except OSError:
            break
        if not leftovers:
            break
        time.sleep(0.08)
    return {"ok": True, "removed": removed}


def temp_status() -> dict[str, Any]:
    """Disk usage of the local temp root (in bytes) plus a few counters for the UI."""
    media_bytes = _dir_size(MEDIA_DIR)
    jobs_bytes = _dir_size(JOBS_DIR)
    total_bytes = _dir_size(TMP_ROOT)
    workspace_bytes = _dir_size(UPLOAD_ROOT)
    with FILES_LOCK:
        media_count = len(FILES)
    with JOBS_LOCK:
        active_jobs = sum(1 for job in JOBS.values() if job.status in ("queued", "running"))
    return {
        "path": str(TMP_ROOT),
        "workspace": str(UPLOAD_ROOT),
        "local": TMP_ROOT == (BASE_DIR / "tmp").resolve(),
        "total_bytes": total_bytes,
        "workspace_bytes": workspace_bytes,
        "media_bytes": media_bytes,
        "jobs_bytes": jobs_bytes,
        "media_count": media_count,
        "active_jobs": active_jobs,
        "active_live": sum(LIVE_USERS.values()),
    }


def clean_temp_workspace(keep_ids: Optional[set[str]] = None) -> dict[str, Any]:
    """Delete idle media, orphaned files and stale workspaces. Returns freed bytes + status."""
    keep = set(keep_ids or set())
    before = _dir_size(TMP_ROOT)
    # 1) Registered media that is not kept and not currently in use.
    with FILES_LOCK:
        candidates = [m.id for m in FILES.values() if m.id not in keep]
    for fid in candidates:
        _remove_media_entry(fid, force=False)
    # 2) Orphan files/folders inside MEDIA_DIR that no registered media owns.
    with FILES_LOCK:
        valid_ids = set(FILES.keys())
    try:
        for entry in list(MEDIA_DIR.iterdir()):
            if entry.name not in valid_ids and not _file_in_use(entry.name):
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    try:
                        entry.unlink()
                    except OSError:
                        pass
    except OSError:
        pass
    # 3) Job scratch folders that do not belong to a queued/running job.
    with JOBS_LOCK:
        active_job_dirs = {
            job.tmp_dir.name for job in JOBS.values()
            if job.status in ("queued", "running") and job.tmp_dir is not None
        }
    try:
        for entry in list(JOBS_DIR.iterdir()):
            if entry.name not in active_job_dirs:
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    try:
                        entry.unlink()
                    except OSError:
                        pass
    except OSError:
        pass
    # 4) Stale workspaces from dead runs.
    _cleanup_stale_workspaces()
    status = temp_status()
    freed = max(0, before - int(status["total_bytes"]))
    return {"ok": True, "freed_bytes": freed, "status": status}


# --------------------------------------------------------------------------- #
# Batch jobs
# --------------------------------------------------------------------------- #

class JobCancelled(Exception):
    pass


class BatchParams(BaseModel):
    file_id: str
    lang: str = "auto"
    formats: list[str] = Field(default_factory=lambda: ["txt", "srt", "json"])
    beam: int = 4
    threads: int = 0
    paragraphs: bool = True
    output_dir: str = DEFAULT_OUTPUT_DIR


class Job:
    def __init__(self, job_id: str, params: BatchParams, media: MediaFile) -> None:
        self.id = job_id
        self.params = params
        self.media_name = media.name
        self.lock = threading.RLock()
        self.version = 0
        self.status = "queued"
        self.stage = "queued"
        self.progress = 0.0
        self.position = 0.0
        self.duration: Optional[float] = media.duration
        self.words_count = 0
        self.preview_text = ""
        self.language: Optional[str] = None
        self.requested_language = params.lang
        self.language_source: Optional[str] = None
        self.lid: Optional[dict[str, Any]] = None
        self.model: Optional[str] = None
        self.model_languages: list[str] = []
        self.elapsed = 0.0
        self.eta: Optional[float] = None
        self.speed: Optional[float] = None
        self.finish_sec: Optional[float] = None
        self.error: Optional[str] = None
        self.error_type: Optional[str] = None
        self.result: Optional[dict[str, Any]] = None
        self.output_dir: Path = resolve_output_dir(params.output_dir)
        self.formats: list[str] = normalize_formats(params.formats)
        self.created_at = time.time()
        self.started_at: Optional[float] = None
        self.finished_at: Optional[float] = None
        self.cancel_event = threading.Event()
        self._started_perf: Optional[float] = None
        self.infer_started: Optional[float] = None
        self.thread: Optional[threading.Thread] = None
        self.tmp_dir: Optional[Path] = None

    # -- state updates ------------------------------------------------------ #

    def update(self, **values: Any) -> None:
        with self.lock:
            for key, value in values.items():
                setattr(self, key, value)
            self.version += 1

    def check_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise JobCancelled()

    def append_preview(self, piece: list[dict[str, Any]]) -> None:
        out = self.preview_text
        added = 0
        for w in piece:
            if T._is_break_word(w):
                continue
            text = str(w.get("text", "")).replace("\r", " ").replace("\n", " ").strip()
            if not text:
                continue
            if not out:
                out = text
            elif w.get("join"):
                out += text
            else:
                out += " " + text
            added += 1
        self.preview_text = out
        self.words_count += added

    # -- snapshots ---------------------------------------------------------- #

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            running = self.status in ("queued", "running")
            now = time.perf_counter()
            elapsed = self.elapsed
            eta = self.eta
            speed = self.speed
            progress = self.progress
            if running and self._started_perf is not None:
                elapsed = now - self._started_perf
                if self.stage == "transcribing" and self.infer_started is not None and self.duration:
                    infer_elapsed = max(1e-6, now - self.infer_started)
                    if self.position > 0.05:
                        live_speed = self.position / infer_elapsed
                        remaining = max(0.0, self.duration - self.position)
                        speed = live_speed
                        eta = remaining / live_speed if live_speed > 0 else None
            return {
                "id": self.id,
                "version": self.version,
                "status": self.status,
                "stage": self.stage,
                "progress": round(max(0.0, min(1.0, progress)), 4),
                "position": round(self.position, 2) if self.position else 0.0,
                "duration": round(self.duration, 3) if self.duration else None,
                "words_count": self.words_count,
                "preview": self.preview_text[-360:] if self.preview_text else "",
                "language": self.language,
                "requested_language": self.requested_language,
                "language_source": self.language_source,
                "lid": self.lid,
                "model": self.model,
                "model_languages": self.model_languages,
                "elapsed": round(max(0.0, elapsed), 2),
                "eta": round(eta, 1) if (eta is not None and running) else (0.0 if self.status == "done" else None),
                "speed": round(speed, 1) if (speed is not None and speed > 0) else None,
                "finish_sec": self.finish_sec,
                "error": self.error,
                "error_type": self.error_type,
                "cancel_requested": self.cancel_event.is_set(),
                "output_dir": rel_to_workspace(self.output_dir),
                "output_dir_abs": str(self.output_dir),
                "formats": list(self.formats),
                "params": {
                    "file_id": self.params.file_id,
                    "lang": self.params.lang,
                    "beam": self.params.beam,
                    "threads": resolve_threads(self.params.threads),
                    "paragraphs": self.params.paragraphs,
                    "formats": list(self.formats),
                    "output_dir": rel_to_workspace(self.output_dir),
                },
                "created_at": self.created_at,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "file_name": self.media_name,
            }


JOBS: dict[str, Job] = {}
JOBS_LOCK = threading.Lock()


def _run_batch_job(job: Job) -> None:
    """Background worker: extract -> LID -> load model -> full-context transcription."""
    t_start = time.perf_counter()
    job._started_perf = t_start
    job.started_at = time.time()
    job.update(status="running", stage="extracting", progress=0.02)

    # Job scratch files live inside the local project tmp/ workspace, never system %TEMP%.
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="job_", dir=str(JOBS_DIR)))
    job.tmp_dir = tmp_dir
    file_tr = None
    models = None
    lid = None
    media: Optional[MediaFile] = None
    try:
        job.check_cancelled()
        with FILES_LOCK:
            media = FILES.get(job.params.file_id)
        if media is None or not media.available():
            raise RuntimeError("uploaded file is no longer available; please upload it again")
        ffmpeg = ffmpeg_path()
        requested = normalize_lang(job.params.lang)
        threads = resolve_threads(job.params.threads)
        beam = max(1, min(MAX_BEAM, int(job.params.beam)))

        # 1) ffmpeg -> temporary 16 kHz mono WAV (removed in finally).
        #    For direct URL media ffmpeg reads the URL directly (no video copy on disk).
        wav_path = tmp_dir / "audio_16k.wav"
        t_extract = time.perf_counter()
        _extract_audio_tracked(
            ffmpeg, media.input_ref, wav_path,
            file_id=media.id, job_id=job.id, check_cancel=job.check_cancelled,
        )
        extract_sec = time.perf_counter() - t_extract
        job.check_cancelled()
        info = T.wav_info(wav_path)
        duration = info["nframes"] / float(info["rate"])
        if duration <= 0:
            raise RuntimeError("the audio track is empty (0 seconds)")
        job.update(duration=round(duration, 3), progress=0.04, stage="preparing")

        vad_path = T.ensure_model_file(MODELS_DIR, REPO_MODELS_DIR, "silero_vad.onnx")
        para_path = (
            T.ensure_model_file(MODELS_DIR, REPO_MODELS_DIR, "tinypar.tpar")
            if job.params.paragraphs else None
        )
        tzfs = T.ensure_asr_models(MODELS_DIR, REPO_MODELS_DIR)
        tiny = get_tiny()

        # 2) tinylid when --lang auto
        lid_info: Optional[dict[str, Any]] = None
        detected: Optional[tuple[str, float]] = None
        lid_candidates: list[str] = []
        lid_sec = 0.0
        language_source = "specified"
        if requested == "auto":
            job.update(stage="detecting", progress=0.06)
            job.check_cancelled()
            t_lid = time.perf_counter()
            for path in tzfs:
                for hint in T.model_hint_languages(path):
                    if hint not in lid_candidates:
                        lid_candidates.append(hint)
            if lid_candidates:
                lid_path = T.ensure_model_file(MODELS_DIR, REPO_MODELS_DIR, "tinylid.bin")
                lid = tiny.load_lid(lid_path, vad_path, threads=threads)
                head = T.read_wav_head(wav_path, T.LID_MAX_SAMPLES)
                detected = lid.detect(head, lid_candidates) if len(head) > 0 else None
                lid.free()
                lid = None
            lid_sec = time.perf_counter() - t_lid
            job.check_cancelled()
            if detected is not None:
                target_lang = detected[0]
                language_source = "tinylid"
            else:
                if any("en" in T.model_hint_languages(p) for p in tzfs):
                    target_lang = "en"
                else:
                    hints = T.model_hint_languages(tzfs[0])
                    target_lang = hints[0] if hints else "en"
                language_source = "tinylid_fallback"
            lid_info = {
                "used": detected is not None and language_source == "tinylid",
                "enabled": True,
                "candidates": lid_candidates,
                "detected_language": detected[0] if detected else None,
                "probability": round(detected[1], 4) if detected else None,
                "no_speech_or_unusable": detected is None,
                "time_sec": round(lid_sec, 4),
            }
        else:
            target_lang = requested

        # 3) Model selection / loading (reuses transcribe.pick_model_for_language)
        job.update(stage="loading", progress=0.08)
        job.check_cancelled()
        model_path, models, model_langs, resolved_lang, load_sec = T.pick_model_for_language(
            tiny, tzfs, target_lang, vad_path, para_path, threads, MODELS_DIR, REPO_MODELS_DIR
        )
        job.check_cancelled()
        job.update(
            stage="transcribing",
            progress=0.10,
            language=resolved_lang,
            language_source=language_source,
            lid=lid_info,
            model=model_path.name,
            model_languages=list(model_langs),
        )

        # 4) Full-context second-pass transcription with progress + cancellation
        words: list[dict[str, Any]] = []
        t_infer = time.perf_counter()
        job.infer_started = t_infer
        file_tr = models.new_file(resolved_lang, beam=beam)

        def publish_progress() -> None:
            try:
                pos = float(file_tr.position)
            except Exception:  # noqa: BLE001
                pos = 0.0
            pos = max(0.0, min(duration, pos))
            frac = 0.10 + 0.90 * (pos / duration if duration > 0 else 0.0)
            with job.lock:
                job.progress = max(job.progress, min(1.0, frac))
                job.position = pos
                job.version += 1

        with wave.open(str(wav_path), "rb") as wf:
            remaining = wf.getnframes()
            while remaining > 0:
                job.check_cancelled()
                n = min(BATCH_CHUNK_SAMPLES, remaining)
                raw = wf.readframes(n)
                got = len(raw) // 2
                if got <= 0:
                    break
                remaining -= got
                file_tr.push(T._pcm16_bytes_to_f32(raw))
                while True:
                    job.check_cancelled()
                    piece = file_tr.next()
                    if piece is None:
                        break
                    if piece:
                        words.extend(piece)
                        job.append_preview(piece)
                publish_progress()
            job.check_cancelled()
            file_tr.finish()
            while True:
                piece = file_tr.next()
                if piece is None:
                    break
                if piece:
                    words.extend(piece)
                    job.append_preview(piece)
        file_lang = file_tr.lang
        infer_sec = time.perf_counter() - t_infer
        file_tr.free()
        file_tr = None
        models.free()
        models = None
        if file_lang:
            resolved_lang = file_lang
        job.check_cancelled()

        # 5) Build outputs (TXT / SRT / JSON) - only the user-selected ones are written.
        text, paragraphs = T.format_text(words)
        cues = T.build_srt_cues(words)
        srt_text = T.format_srt(cues)
        word_items = [w for w in words if not T._is_break_word(w)]
        break_items = [w for w in words if T._is_break_word(w)]
        speedup = (duration / infer_sec) if infer_sec > 0 else 0.0
        output_dir = job.output_dir
        output_dir.mkdir(parents=True, exist_ok=True)
        basename = safe_basename(media.name)
        formats = job.formats
        payload: dict[str, Any] = {
            "metadata": {},
            "text": text,
            "paragraphs": paragraphs,
            "words": words,
            "segments": cues,
        }
        metadata: dict[str, Any] = {
            "input": media.url if media.is_url else str(media.path),
            "input_name": media.name,
            "source": "url" if media.is_url else "upload",
            "basename": basename,
            "language": resolved_lang,
            "requested_language": requested,
            "language_source": language_source,
            "lid": lid_info,
            "model": model_path.name,
            "model_path": str(model_path),
            "model_languages": list(model_langs),
            "beam": beam,
            "paragraphs_enabled": para_path is not None,
            "threads": threads,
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
            "formats": list(formats),
            "outputs": {fmt: str(output_dir / f"{basename}.{fmt}") for fmt in formats},
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        payload["metadata"] = metadata

        previews: dict[str, str] = {}
        if "txt" in formats:
            content = text + "\n" if text else ""
            (output_dir / f"{basename}.txt").write_text(content, encoding="utf-8", newline="\n")
            previews["txt"] = content
        if "srt" in formats:
            (output_dir / f"{basename}.srt").write_text(srt_text, encoding="utf-8", newline="\n")
            previews["srt"] = srt_text
        if "json" in formats:
            content = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
            (output_dir / f"{basename}.json").write_text(content, encoding="utf-8", newline="\n")
            previews["json"] = content

        files: dict[str, dict[str, Any]] = {}
        for fmt in formats:
            path = output_dir / f"{basename}.{fmt}"
            files[fmt] = {
                "name": path.name,
                "path": str(path),
                "size": path.stat().st_size if path.exists() else 0,
                "download": f"/api/batch/{job.id}/download/{fmt}",
            }
        total_wall = time.perf_counter() - t_start
        if "total" in metadata["timings_sec"]:
            metadata["timings_sec"]["total"] = round(total_wall, 4)
        result = {
            "metadata": metadata,
            "text": text,
            "paragraphs": paragraphs,
            "segments": cues,
            "formats": list(formats),
            "files": files,
            "previews": previews,
        }
        job.finished_at = time.time()
        job.update(
            status="done",
            stage="done",
            progress=1.0,
            position=round(duration, 2),
            elapsed=round(total_wall, 3),
            eta=0.0,
            speed=round(speedup, 2),
            finish_sec=round(infer_sec, 4),
            language=resolved_lang,
            result=result,
        )
    except JobCancelled:
        job.finished_at = time.time()
        job.update(
            status="cancelled",
            stage="cancelled",
            elapsed=round(time.perf_counter() - t_start, 3),
            eta=None,
        )
    except Exception as exc:  # noqa: BLE001 - reported to the client
        job.finished_at = time.time()
        job.update(
            status="error",
            stage="error",
            error=str(exc) or type(exc).__name__,
            error_type=type(exc).__name__,
            elapsed=round(time.perf_counter() - t_start, 3),
            eta=None,
        )
    finally:
        for handle_name in ("file_tr", "models", "lid"):
            handle = locals().get(handle_name)
            if handle is not None:
                try:
                    handle.free()
                except Exception:  # noqa: BLE001
                    pass
        # Remove the job's scratch folder right away, then drop any cached WAV that is no longer
        # needed for playback (released on live-session close / replacement / shutdown).
        if not _rmtree_retry(tmp_dir):
            _schedule_rmtree_retry(tmp_dir)
        job.tmp_dir = None
        if media is not None:
            try:
                _release_media_wav(media)
            except Exception:  # noqa: BLE001
                pass


def start_batch_job(params: BatchParams) -> Job:
    with FILES_LOCK:
        media = FILES.get(params.file_id)
    if media is None or not media.available():
        raise LookupError("file_not_found")
    with JOBS_LOCK:
        for existing in JOBS.values():
            if existing.status in ("queued", "running") and existing.params.file_id == params.file_id:
                raise RuntimeError("active_job_exists")
    job = Job(uuid.uuid4().hex[:12], params, media)
    with JOBS_LOCK:
        JOBS[job.id] = job
    thread = threading.Thread(target=_run_batch_job, args=(job,), name=f"tinyasr-job-{job.id}", daemon=True)
    job.thread = thread
    thread.start()
    return job


# --------------------------------------------------------------------------- #
# Live streaming engine (TinyASR Session driven by the player clock)
# --------------------------------------------------------------------------- #

def _offset_words(words: list[dict[str, Any]], base: float) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for w in words:
        d = dict(w)
        d["start"] = round(float(w.get("start", 0.0)) + base, 3)
        d["end"] = round(float(w.get("end", 0.0)) + base, 3)
        out.append(d)
    return out


def _cues_overlap(a: dict[str, Any], b: dict[str, Any]) -> bool:
    a_start, a_end = float(a["start"]), float(a["end"])
    b_start, b_end = float(b["start"]), float(b["end"])
    if abs(a_start - b_start) < 0.25:
        return True
    return (min(a_end, b_end) - max(a_start, b_start)) > 0.12


class _LivePcmStream:
    """A running ``ffmpeg ... -f s16le pipe:1`` child with a bounded PCM read buffer.

    A background reader thread drains ffmpeg's stdout into a small (bounded) bytearray and
    signals a Condition; the live engine consumes PCM only as the player clock advances.
    This keeps memory flat even for multi-hour videos and allows stall/error reporting
    without ever blocking a WebSocket worker indefinitely.
    """

    def __init__(self, cmd: list[str], file_id: Optional[str]) -> None:
        self.cond = threading.Condition()
        self.buffer = bytearray()
        self.eof = False
        self.error: Optional[str] = None
        self.stderr_tail: list[str] = []
        self.stop_event = threading.Event()
        self.max_buffer_bytes = SAMPLE_RATE * 2 * 3  # ~3 seconds of 16 kHz mono s16le PCM
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        self.proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            creationflags=creationflags,
        )
        self.pid = int(self.proc.pid)
        with _PROC_LOCK:
            _ACTIVE_PROCS[self.pid] = {"proc": self.proc, "file_id": file_id, "job_id": None}
        self._reader = threading.Thread(target=self._read_stdout, name="live-ffmpeg-out", daemon=True)
        self._err_reader = threading.Thread(target=self._drain_stderr, name="live-ffmpeg-err", daemon=True)
        self._reader.start()
        self._err_reader.start()

    def _drain_stderr(self) -> None:
        try:
            stream = self.proc.stderr
            if stream is None:
                return
            while True:
                line = stream.readline()
                if not line:
                    break
                text = line.decode("utf-8", "replace").strip()
                if text:
                    self.stderr_tail.append(text)
                    if len(self.stderr_tail) > 20:
                        del self.stderr_tail[:-20]
        except Exception:  # noqa: BLE001
            pass

    def _read_stdout(self) -> None:
        try:
            stream = self.proc.stdout
            if stream is None:
                return
            while not self.stop_event.is_set():
                with self.cond:
                    while not self.stop_event.is_set() and len(self.buffer) >= self.max_buffer_bytes:
                        self.cond.wait(timeout=0.1)
                if self.stop_event.is_set():
                    break
                chunk = stream.read(4096)
                if not chunk:
                    with self.cond:
                        self.eof = True
                        self.cond.notify_all()
                    break
                with self.cond:
                    if self.stop_event.is_set():
                        break
                    self.buffer.extend(chunk)
                    self.cond.notify_all()
        except Exception as exc:  # noqa: BLE001
            if not self.stop_event.is_set():
                with self.cond:
                    self.error = str(exc) or type(exc).__name__
                    self.eof = True
                    self.cond.notify_all()
        finally:
            with self.cond:
                self.eof = True
                self.cond.notify_all()

    def error_detail(self) -> str:
        if self.stderr_tail:
            return " | ".join(self.stderr_tail[-4:])[:600]
        if self.error:
            return self.error
        rc = self.proc.poll()
        return f"ffmpeg exited with code {rc}" if rc not in (None, 0) else "ffmpeg stream ended unexpectedly"

    def take(self, needed_bytes: int, timeout: float) -> tuple[bytes, bool, Optional[int]]:
        """Return up to *needed_bytes* (frame-aligned), waiting at most *timeout* for data."""
        deadline = time.monotonic() + max(0.02, timeout)
        with self.cond:
            while True:
                if len(self.buffer) >= needed_bytes or self.eof or self.stop_event.is_set():
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self.cond.wait(timeout=min(0.1, remaining))
            take = min(len(self.buffer), max(0, int(needed_bytes)))
            take -= take % 2
            raw = bytes(self.buffer[:take]) if take > 0 else b""
            if take > 0:
                del self.buffer[:take]
                self.cond.notify_all()
            rc = self.proc.poll()
            if self.eof and rc is None:
                try:
                    rc = self.proc.wait(timeout=0.15)
                except Exception:  # noqa: BLE001
                    rc = self.proc.poll()
            timed_out = (len(raw) < needed_bytes) and (not self.eof) and (not self.stop_event.is_set())
            return raw, timed_out, rc

    def stop(self) -> None:
        self.stop_event.set()
        with self.cond:
            self.cond.notify_all()
        proc = self.proc
        if proc is not None:
            _terminate_proc(proc)
        for thread in (self._reader, self._err_reader):
            try:
                thread.join(timeout=0.5)
            except Exception:  # noqa: BLE001
                pass
        for pipe in (getattr(proc, "stdout", None), getattr(proc, "stderr", None)):
            try:
                if pipe is not None:
                    pipe.close()
            except Exception:  # noqa: BLE001
                pass
        with _PROC_LOCK:
            entry = _ACTIVE_PROCS.get(self.pid)
            if entry is not None and entry.get("proc") is proc:
                _ACTIVE_PROCS.pop(self.pid, None)


class LiveEngine:
    """Synchronous live streaming engine; methods are called one at a time from a worker thread.

    Audio is produced on demand by a running ``ffmpeg -ss <position> -i <media> -vn -ac 1
    -ar 16000 -f s16le pipe:1`` child process and pushed directly into TinyASR sessions.
    Long videos are never pre-extracted to a WAV, so a 2-hour video starts/seeks just as fast
    as a short clip. (Short clips <= 120 s keep a small cached fallback WAV for the audio-only
    fallback player; it is released when the live session closes.)
    """

    PUSH_CHUNK_SAMPLES = SAMPLE_RATE // 5  # feed TinyASR in ~0.2 s slices
    STREAM_READ_TIMEOUT_SEC = 4.0
    SHORT_CLIP_CACHE_WAV_MAX_SEC = 120.0

    def __init__(self, media: MediaFile, lang: str, beam: int, threads: int, paragraphs: bool) -> None:
        self.media = media
        self.requested = normalize_lang(lang)
        self.beam = max(1, min(MAX_BEAM, int(beam)))
        self.threads = resolve_threads(threads)
        self.paragraphs = bool(paragraphs)
        self.models: Optional[Any] = None
        self.tiny: Optional[TinyASR] = None
        self.model_name: Optional[str] = None
        self.model_langs: list[str] = []
        self.language: Optional[str] = None
        self.language_source = "specified"
        self.lid_info: Optional[dict[str, Any]] = None
        self.total_frames = 0
        self.duration = 0.0
        self.prepared = False
        self.session: Optional[Any] = None
        self.session_id = 0
        self.base = 0.0
        self.cursor_sample = 0
        self.session_words: list[dict[str, Any]] = []
        self.session_cues: dict[int, list[dict[str, Any]]] = {}
        self.cues: list[dict[str, Any]] = []
        self.partial: tuple[list[dict[str, Any]], list[dict[str, Any]]] = ([], [])
        # ffmpeg PCM stream state
        self._stream_lock = threading.RLock()
        self.stream: Optional[_LivePcmStream] = None
        self._stream_start_error: Optional[str] = None
        self._stream_error_reported = False
        self._stream_stall_reported = False
        self._deleted = False
        self._delete_error_reported = False

    # -- setup -------------------------------------------------------------- #

    def _extract_lid_head(self) -> Any:
        """Read only the first ~30 s of 16 kHz PCM through ffmpeg for tinylid (no WAV)."""
        ffmpeg = ffmpeg_path()
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-i", str(self.media.input_ref),
            "-map", "0:a:0", "-vn", "-sn", "-dn",
            "-ac", "1", "-ar", str(SAMPLE_RATE),
            "-f", "s16le", "pipe:1",
        ]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        proc: Optional[subprocess.Popen[bytes]] = None
        data = bytearray()
        need = T.LID_MAX_SAMPLES * 2
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
                creationflags=creationflags,
            )
            with _PROC_LOCK:
                _ACTIVE_PROCS[int(proc.pid)] = {"proc": proc, "file_id": self.media.id, "job_id": None}
            assert proc.stdout is not None
            while len(data) < need:
                try:
                    chunk = proc.stdout.read(min(65536, need - len(data)))
                except Exception:  # noqa: BLE001
                    break
                if not chunk:
                    break
                data.extend(chunk)
        except Exception:  # noqa: BLE001 - LID is best-effort; fall back to default language
            pass
        finally:
            if proc is not None:
                _terminate_proc(proc)
                try:
                    if proc.stdout is not None:
                        proc.stdout.close()
                except Exception:  # noqa: BLE001
                    pass
                with _PROC_LOCK:
                    entry = _ACTIVE_PROCS.get(int(proc.pid))
                    if entry is not None and entry.get("proc") is proc:
                        _ACTIVE_PROCS.pop(int(proc.pid), None)
        if not data:
            return T._pcm16_bytes_to_f32(b"")
        even_len = len(data) - (len(data) % 2)
        return T._pcm16_bytes_to_f32(bytes(data[:even_len]))

    def prepare(self) -> dict[str, Any]:
        t0 = time.perf_counter()
        self.tiny = get_tiny()
        # Duration comes from ffprobe metadata (upload/URL probe), never from extracting audio.
        duration = float(self.media.duration or 0.0)
        if duration <= 0:
            try:
                probe = probe_media(self.media.input_ref, ffmpeg_path(), owner_id=self.media.id)
                duration = float(probe.get("duration") or 0.0)
                if duration > 0:
                    self.media.duration = duration
            except Exception:  # noqa: BLE001
                duration = 0.0
        self.duration = max(0.0, duration)
        self.total_frames = int(round(self.duration * SAMPLE_RATE)) if self.duration > 0 else 0
        # Only short clips get the small fallback WAV cache; long videos are never pre-extracted.
        if 0 < self.duration <= self.SHORT_CLIP_CACHE_WAV_MAX_SEC:
            try:
                ensure_wav(self.media)
            except Exception:  # noqa: BLE001 - cache is optional; streaming works regardless
                pass
        with LIVE_ENGINES_LOCK:
            LIVE_ENGINES.setdefault(self.media.id, set()).add(self)
        vad_path = T.ensure_model_file(MODELS_DIR, REPO_MODELS_DIR, "silero_vad.onnx")
        para_path = (
            T.ensure_model_file(MODELS_DIR, REPO_MODELS_DIR, "tinypar.tpar")
            if self.paragraphs else None
        )
        tzfs = T.ensure_asr_models(MODELS_DIR, REPO_MODELS_DIR)
        detected: Optional[tuple[str, float]] = None
        lid_candidates: list[str] = []
        if self.requested == "auto":
            for path in tzfs:
                for hint in T.model_hint_languages(path):
                    if hint not in lid_candidates:
                        lid_candidates.append(hint)
            if lid_candidates:
                lid_path = T.ensure_model_file(MODELS_DIR, REPO_MODELS_DIR, "tinylid.bin")
                lid = self.tiny.load_lid(lid_path, vad_path, threads=self.threads)
                try:
                    head = self._extract_lid_head()
                    detected = lid.detect(head, lid_candidates) if len(head) > 0 else None
                finally:
                    lid.free()
            if detected is not None:
                target_lang = detected[0]
                self.language_source = "tinylid"
            else:
                if any("en" in T.model_hint_languages(p) for p in tzfs):
                    target_lang = "en"
                else:
                    hints = T.model_hint_languages(tzfs[0])
                    target_lang = hints[0] if hints else "en"
                self.language_source = "tinylid_fallback"
            self.lid_info = {
                "used": detected is not None,
                "candidates": lid_candidates,
                "detected_language": detected[0] if detected else None,
                "probability": round(detected[1], 4) if detected else None,
            }
        else:
            target_lang = self.requested
        model_path, models, model_langs, resolved_lang, load_sec = T.pick_model_for_language(
            self.tiny, tzfs, target_lang, vad_path, para_path, self.threads, MODELS_DIR, REPO_MODELS_DIR
        )
        self.models = models
        self.model_name = model_path.name
        self.model_langs = list(model_langs)
        self.language = resolved_lang
        self.prepared = True
        return {
            "duration": round(self.duration, 3),
            "language": self.language,
            "requested_language": self.requested,
            "language_source": self.language_source,
            "lid": self.lid_info,
            "model": self.model_name,
            "model_languages": self.model_langs,
            "beam": self.beam,
            "threads": self.threads,
            "paragraphs": self.paragraphs,
            "prepare_sec": round(time.perf_counter() - t0, 3),
            "media": self.media.public(),
        }

    # -- ffmpeg PCM stream -------------------------------------------------- #

    def _stream_cmd(self, start_sample: int) -> list[str]:
        seek_sec = max(0.0, start_sample / float(SAMPLE_RATE))
        # Fast INPUT seek (-ss before -i): ffmpeg jumps to the target timestamp in milliseconds
        # even for a 2h50m video and streams raw 16 kHz mono PCM to stdout.
        return [
            ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin",
            "-ss", f"{seek_sec:.3f}",
            "-i", str(self.media.input_ref),
            "-vn", "-sn", "-dn", "-map", "0:a:0",
            "-ac", "1", "-ar", str(SAMPLE_RATE),
            "-f", "s16le", "pipe:1",
        ]

    def _start_stream(self, start_sample: int) -> Optional[str]:
        self._stop_stream()
        start_sample = max(0, int(start_sample))
        self._stream_error_reported = False
        self._stream_stall_reported = False
        self._stream_start_error = None
        try:
            stream = _LivePcmStream(self._stream_cmd(start_sample), self.media.id)
            with self._stream_lock:
                self.stream = stream
            return None
        except Exception as exc:  # noqa: BLE001
            self._stream_start_error = str(exc) or type(exc).__name__
            self.stream = None
            return self._stream_start_error

    def _stop_stream(self) -> None:
        with self._stream_lock:
            stream = self.stream
            self.stream = None
        if stream is not None:
            try:
                stream.stop()
            except Exception:  # noqa: BLE001
                pass

    # -- session management ------------------------------------------------- #

    def _free_session(self) -> None:
        if self.session is not None:
            try:
                self.session.free()
            except Exception:  # noqa: BLE001
                pass
            self.session = None

    def _new_session(self, start_sample: int) -> dict[str, Any]:
        self._free_session()
        assert self.models is not None and self.language is not None
        start_sample = max(0, int(start_sample))
        if self.total_frames > 0:
            start_sample = min(start_sample, self.total_frames)
        self.session_id += 1
        self.base = start_sample / float(SAMPLE_RATE)
        self.cursor_sample = start_sample
        self.session_words = []
        self.session_cues[self.session_id] = []
        self.partial = ([], [])
        self.session = self.models.new_session(self.language, beam=self.beam, low_cpu=False)
        self._start_stream(start_sample)
        return {"type": "session", "id": self.session_id, "base": round(self.base, 3)}

    def _merge_cues(self) -> None:
        merged: list[tuple[int, dict[str, Any]]] = []
        for sid, cues in self.session_cues.items():
            if sid == self.session_id:
                continue
            for cue in cues:
                merged.append((sid, cue))
        for cue in self.session_cues.get(self.session_id, []):
            merged = [(sid, other) for (sid, other) in merged if not _cues_overlap(other, cue)]
            merged.append((self.session_id, cue))
        merged.sort(key=lambda item: (item[1]["start"], item[1]["end"]))
        self.cues = [
            {"index": i + 1, "start": cue["start"], "end": cue["end"], "text": cue["text"]}
            for i, (_, cue) in enumerate(merged)
        ]

    def _cues_message(self, reason: str) -> dict[str, Any]:
        cues = T.build_srt_cues(self.session_words)
        self.session_cues[self.session_id] = cues
        self._merge_cues()
        return {
            "type": "cues", "cues": self.cues, "reason": reason, "session": self.session_id,
            "language": self.language,
        }

    def _process_events(self, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        msgs: list[dict[str, Any]] = []
        for ev in events or []:
            typ = ev.get("type")
            if typ == "commit":
                ws = _offset_words(ev.get("words", []), self.base)
                self.session_words.extend(ws)
                msgs.append(self._cues_message("commit"))
            elif typ == "replace":
                # At finish with tinypar: full-context paragraph formatting replaces the session's words.
                self.session_words = _offset_words(ev.get("words", []), self.base)
                msgs.append(self._cues_message("replace"))
            elif typ == "partial":
                open_w = _offset_words(ev.get("open", []), self.base)
                tail_w = _offset_words(ev.get("tail", []), self.base)
                self.partial = (open_w, tail_w)
                msgs.append({
                    "type": "partial", "open": open_w, "tail": tail_w,
                    "base": round(self.base, 3), "language": self.language,
                })
            # eou events are informational only
        return msgs

    def release_file_handle(self) -> None:
        """Stop the streaming ffmpeg child and release its media handle (force-delete on Windows)."""
        self._deleted = True
        self._stop_stream()

    def _push_stream_pcm(self, raw: bytes) -> list[dict[str, Any]]:
        got = len(raw) // 2
        if got <= 0 or self.session is None:
            return []
        self.cursor_sample += got
        samples = T._pcm16_bytes_to_f32(raw[: got * 2])
        events = self.session.push(samples)
        return self._process_events(events)

    # -- commands from the WebSocket ---------------------------------------- #

    def _stream_failure_message(self, stream: _LivePcmStream, rc: Optional[int]) -> dict[str, Any]:
        return {
            "type": "error",
            "code": "live_ffmpeg_error",
            "message": stream.error_detail(),
            "returncode": rc,
        }

    def advance_to(self, t: float, allow_forward_catchup: bool = False) -> list[dict[str, Any]]:
        """Feed audio up to player time *t* (seconds) from the streaming ffmpeg child.

        ``allow_forward_catchup`` is set when the client clock advanced in small continuous
        steps (normal playback) and the server simply fell behind - catch up from the cursor
        instead of discarding the session on a spurious forward-jump reset.
        """
        if not self.prepared:
            return []
        msgs: list[dict[str, Any]] = []
        if self._deleted:
            if not self._delete_error_reported:
                self._delete_error_reported = True
                msgs.append({"type": "error", "code": "live_stream_error", "message": "media was removed"})
            return msgs
        raw_t = max(0.0, float(t))
        if self.duration > 0:
            raw_t = min(raw_t, self.duration)
        target = int(round(raw_t * SAMPLE_RATE))
        if self.total_frames > 0:
            target = max(0, min(target, self.total_frames))
        forward_jump = target > self.cursor_sample + int(MAX_FORWARD_JUMP_SEC * SAMPLE_RATE)
        if self.session is None:
            start = 0 if target <= int(ZERO_SNAP_SEC * SAMPLE_RATE) else target
            msgs.append(self._new_session(start))
            if self._stream_start_error:
                if not self._stream_error_reported:
                    self._stream_error_reported = True
                    msgs.append({
                        "type": "error", "code": "live_ffmpeg_error",
                        "message": self._stream_start_error,
                    })
                return msgs
        elif target < self.cursor_sample - int(BACK_JUMP_TOLERANCE_SEC * SAMPLE_RATE) or (
            forward_jump and not allow_forward_catchup
        ):
            msgs.append({"type": "reset", "time": round(target / float(SAMPLE_RATE), 3), "reason": "seek"})
            msgs.append(self._new_session(target))
            if self._stream_start_error:
                if not self._stream_error_reported:
                    self._stream_error_reported = True
                    msgs.append({
                        "type": "error", "code": "live_ffmpeg_error",
                        "message": self._stream_start_error,
                    })
                return msgs
        remaining = target - self.cursor_sample
        if remaining <= 0:
            return msgs
        stream = self.stream
        if stream is None:
            # Stream was killed unexpectedly (or a previous start failed): restart from cursor.
            err = self._start_stream(self.cursor_sample)
            if err:
                if not self._stream_error_reported:
                    self._stream_error_reported = True
                    msgs.append({"type": "error", "code": "live_ffmpeg_error", "message": err})
                return msgs
            stream = self.stream
        if stream is None:
            return msgs
        deadline = time.monotonic() + self.STREAM_READ_TIMEOUT_SEC
        while remaining > 0:
            if self._deleted:
                break
            if self.stream is not stream:
                break
            want_bytes = min(remaining, self.PUSH_CHUNK_SAMPLES) * 2
            timeout = max(0.03, deadline - time.monotonic())
            raw, timed_out, rc = stream.take(want_bytes, timeout)
            if raw:
                self._stream_stall_reported = False
                try:
                    msgs.extend(self._push_stream_pcm(raw))
                except Exception as exc:  # noqa: BLE001
                    msgs.append({"type": "error", "code": "live_error", "message": str(exc) or type(exc).__name__})
                    return msgs
                remaining = target - self.cursor_sample
                if remaining <= 0:
                    break
                if time.monotonic() >= deadline:
                    # We made progress but ran out of our per-sync wait budget; the next sync
                    # (100 ms later) continues from the new cursor.
                    break
                continue
            # No PCM returned this iteration: inspect stream state for an error / stall / EOF.
            if stream.eof or stream.error:
                rc_now = rc
                if rc_now is None:
                    try:
                        rc_now = stream.proc.wait(timeout=0.2)
                    except Exception:  # noqa: BLE001
                        rc_now = stream.proc.poll()
                if stream.error:
                    if not self._stream_error_reported:
                        self._stream_error_reported = True
                        msgs.append({"type": "error", "code": "live_stream_error", "message": stream.error})
                elif rc_now not in (None, 0):
                    if not self._stream_error_reported:
                        self._stream_error_reported = True
                        msgs.append(self._stream_failure_message(stream, rc_now))
                elif remaining > 0 and not self._stream_stall_reported:
                    # Clean EOF before the expected player position (short/odd media).
                    self._stream_stall_reported = True
                    msgs.append({
                        "type": "warning", "code": "live_stream_ended",
                        "message": "audio stream ended before the player position",
                    })
                break
            if timed_out:
                if not self._stream_stall_reported:
                    self._stream_stall_reported = True
                    msgs.append({
                        "type": "warning", "code": "live_stream_stalled",
                        "message": "waiting for audio from ffmpeg",
                    })
                break
            # No data yet but not timed out (e.g. eof set concurrently): loop once more with remaining time.
            if time.monotonic() >= deadline:
                break
        return msgs

    def reset_to(self, t: float) -> list[dict[str, Any]]:
        """Explicit seek: kill ffmpeg, drop the current session; next advance starts fresh."""
        self._free_session()
        self._stop_stream()
        self.partial = ([], [])
        raw_t = max(0.0, float(t))
        if self.duration > 0:
            raw_t = min(raw_t, self.duration)
        return [{"type": "reset", "time": round(raw_t, 3), "reason": "seek"}]

    def finish(self) -> list[dict[str, Any]]:
        """End of playback: flush the session so every remaining word is finalized."""
        if not self.prepared:
            return []
        msgs: list[dict[str, Any]] = []
        if self.session is not None:
            try:
                events = self.session.finish()
                msgs.extend(self._process_events(events))
            finally:
                self._free_session()
        self._stop_stream()
        msgs.append({
            "type": "finished", "cues": self.cues, "duration": round(self.duration, 3),
            "language": self.language,
        })
        return msgs

    def close(self) -> None:
        self._free_session()
        self._stop_stream()
        with LIVE_ENGINES_LOCK:
            bucket = LIVE_ENGINES.get(self.media.id)
            if bucket is not None:
                bucket.discard(self)
                if not bucket:
                    LIVE_ENGINES.pop(self.media.id, None)
        if self.models is not None:
            try:
                self.models.free()
            except Exception:  # noqa: BLE001
                pass
            self.models = None


# --------------------------------------------------------------------------- #
# FastAPI application
# --------------------------------------------------------------------------- #

@asynccontextmanager
async def lifespan(_: FastAPI):
    # Startup: make sure the local tmp/ folders exist, wipe stale workspaces from dead runs and
    # initialise the vocabulary database.
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    for folder in (MEDIA_DIR, JOBS_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_workspaces()
    try:
        lookup_service.ensure_db()
    except Exception:  # noqa: BLE001 - vocabulary DB problems must never block the UI
        pass
    try:
        yield
    finally:
        # Shutdown (Ctrl+C / clean server exit): wipe this run's temp workspace.
        _shutdown_cleanup()


app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=lifespan, docs_url="/api/docs", redoc_url=None)
app.router.add_event_handler("shutdown", _shutdown_cleanup)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    icon = STATIC_DIR / "favicon.svg"
    if icon.is_file():
        return FileResponse(icon, media_type="image/svg+xml")
    return Response(status_code=204)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    global _tiny_checked
    if not _tiny_checked:
        try:
            get_tiny()
        except Exception:  # noqa: BLE001
            pass
    ffmpeg_ok = True
    ffmpeg_err = None
    ffmpeg_resolved = None
    try:
        ffmpeg_resolved = ffmpeg_path()
    except Exception as exc:  # noqa: BLE001
        ffmpeg_ok = False
        ffmpeg_err = str(exc)
    try:
        model_names = sorted(p.name for p in MODELS_DIR.glob("*.tzf"))
    except OSError:
        model_names = []
    return {
        "ok": ffmpeg_ok and _tiny_instance is not None,
        "app": APP_NAME,
        "version": APP_VERSION,
        "cpu_count": CPU_COUNT,
        "recommended_threads": RECOMMENDED_THREADS,
        "max_threads": MAX_THREADS,
        "ffmpeg": ffmpeg_ok,
        "ffmpeg_error": ffmpeg_err,
        "ffprobe": bool(ffmpeg_resolved and find_ffprobe(ffmpeg_resolved)),
        "library": str(_tiny_instance.lib_path) if _tiny_instance is not None else None,
        "library_error": _tiny_error,
        "models": model_names,
        "languages": ["auto", "en", "fa"],
        "formats": list(OUTPUT_FORMATS),
        "beams": [1, 2, 4],
        "defaults": {
            "lang": "auto",
            "formats": list(OUTPUT_FORMATS),
            "beam": 4,
            "threads": RECOMMENDED_THREADS,
            "paragraphs": True,
            "output_dir": DEFAULT_OUTPUT_DIR,
        },
        "video_ext": sorted(VIDEO_EXTS),
        "audio_ext": sorted(AUDIO_EXTS),
        "max_upload_bytes": MAX_UPLOAD_BYTES,
        "tmp_root": str(TMP_ROOT),
        "direct_url": True,
        "streaming_hosts": sorted(STREAMING_HOSTS),
    }


# -- temp storage endpoints -------------------------------------------------- #

@app.get("/api/temp-status")
async def get_temp_status() -> dict[str, Any]:
    return temp_status()


class TempCleanParams(BaseModel):
    keep_file_id: Optional[str] = None
    keep_file_ids: list[str] = Field(default_factory=list)


@app.post("/api/temp-clean")
async def clean_temp(payload: Optional[TempCleanParams] = None) -> Any:
    keep: set[str] = set()
    if payload is not None:
        if payload.keep_file_id:
            keep.add(payload.keep_file_id)
        keep.update(str(x) for x in payload.keep_file_ids)
    try:
        return await asyncio.to_thread(clean_temp_workspace, keep)
    except Exception as exc:  # noqa: BLE001
        return api_error(500, "temp_clean_failed", str(exc))


# -- uploads / media -------------------------------------------------------- #

@app.post("/api/files")
async def upload_file(
    request: Request,
    name: str = Query(..., min_length=1),
    replace: Optional[str] = Query(None),
) -> Any:
    display_name = Path(name.replace("\\", "/")).name.strip() or "media"
    ext = Path(display_name).suffix.lower()
    if ext not in ALLOWED_EXTS:
        # Drain the body first: closing the connection mid-upload would hide this JSON error
        # behind a connection reset on Windows.
        try:
            async for _ in request.stream():
                pass
        except Exception:  # noqa: BLE001
            pass
        return api_error(400, "unsupported_format", ext or display_name)
    file_id = uuid.uuid4().hex[:12]
    folder = MEDIA_DIR / file_id
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"original{ext}"
    size = 0
    too_large = False
    try:
        with open(dest, "wb") as fh:
            async for chunk in request.stream():
                if not chunk:
                    continue
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    too_large = True  # keep draining so the client receives the 413 cleanly
                    continue
                if not too_large:
                    fh.write(chunk)
    except Exception as exc:  # noqa: BLE001
        shutil.rmtree(folder, ignore_errors=True)
        return api_error(500, "upload_failed", str(exc))
    if too_large:
        shutil.rmtree(folder, ignore_errors=True)
        return api_error(413, "upload_too_large", "")
    if size == 0:
        shutil.rmtree(folder, ignore_errors=True)
        return api_error(400, "empty_file", display_name)

    probe: dict[str, Any] = {"duration": None, "has_video": None, "has_audio": None}
    try:
        probe = await asyncio.to_thread(probe_media, dest, ffmpeg_path())
    except Exception:  # noqa: BLE001 - probe is best-effort (ffmpeg may be missing here)
        pass
    if probe.get("has_audio") is False:
        shutil.rmtree(folder, ignore_errors=True)
        return api_error(400, "no_audio_stream", display_name)
    if probe.get("has_video") is True:
        kind = "video"
    elif probe.get("has_video") is False:
        kind = "audio"
    else:
        kind = "video" if ext in VIDEO_EXTS else "audio"
    media = MediaFile(
        id=file_id,
        name=display_name,
        path=dest,
        size=size,
        ext=ext,
        kind=kind,
        media_type=MEDIA_TYPES.get(ext) or mimetypes.guess_type(display_name)[0] or "application/octet-stream",
        duration=probe.get("duration"),
        has_video=probe.get("has_video"),
        has_audio=probe.get("has_audio"),
    )
    with FILES_LOCK:
        FILES[file_id] = media
    # Replacing the active media: immediately drop the previous media's temp folder (and its
    # WAV/video files), cancelling any job/ffmpeg still referencing it.
    if replace and replace != file_id:
        try:
            await asyncio.to_thread(_remove_media_entry, replace, True)
        except Exception:  # noqa: BLE001 - cleanup must never fail the upload
            pass
    return JSONResponse(status_code=201, content={"file": media.public()})


class UrlParams(BaseModel):
    url: str
    replace: Optional[str] = None


def _validate_direct_url(raw: str) -> tuple[Optional[str], Optional[tuple[str, str]]]:
    """Validate a direct media URL. Returns ``(clean_url, None)`` or ``(None, (code, detail))``."""
    text = str(raw or "").strip()
    if not text or len(text) > MAX_URL_LENGTH or any(ord(c) < 32 for c in text):
        return None, ("invalid_url", "")
    if "://" not in text:
        text = "https://" + text
    try:
        parsed = urllib.parse.urlparse(text)
        host = (parsed.hostname or "").lower().rstrip(".")
        _ = parsed.port  # raises ValueError for malformed ports
    except ValueError:
        return None, ("invalid_url", "")
    if (
        parsed.scheme not in ("http", "https")
        or not host
        or not re.fullmatch(r"[a-z0-9._:\-\[\]]+", host)
        or ".." in host
    ):
        return None, ("invalid_url", "")
    if any(host == blocked or host.endswith("." + blocked) for blocked in STREAMING_HOSTS):
        return None, ("streaming_platform_unsupported", host)
    path = urllib.parse.unquote(parsed.path or "")
    ext = Path(path).suffix.lower()
    if ext not in ALLOWED_EXTS:
        return None, ("url_not_direct", host + (path[:80] if path else ""))
    clean = urllib.parse.urlunparse(parsed._replace(fragment=""))
    return clean, None


@app.post("/api/url")
async def create_url_media(payload: UrlParams) -> Any:
    """Register a direct video/audio URL (played in place; ffmpeg streams it, no video copy)."""
    url, err = _validate_direct_url(payload.url)
    if err or not url:
        code, detail = err or ("invalid_url", "")
        return api_error(400, code, detail)
    parsed = urllib.parse.urlparse(url)
    path_name = Path(urllib.parse.unquote(parsed.path or "")).name.strip()
    ext = Path(path_name).suffix.lower()
    display_name = (path_name or f"{(parsed.hostname or 'media')}{ext}")[:160]
    probe: dict[str, Any] = {"duration": None, "has_video": None, "has_audio": None}
    try:
        probe = await asyncio.to_thread(probe_media, url, ffmpeg_path())
    except Exception:  # noqa: BLE001 - probe is best-effort; ffmpeg will report real errors later
        pass
    if probe.get("has_audio") is False:
        return api_error(400, "no_audio_stream", display_name)
    if probe.get("has_video") is True:
        kind = "video"
    elif probe.get("has_video") is False:
        kind = "audio"
    else:
        kind = "video" if ext in VIDEO_EXTS else "audio"
    file_id = uuid.uuid4().hex[:12]
    media = MediaFile(
        id=file_id,
        name=display_name,
        path=MEDIA_DIR / file_id,  # folder is only created if a WAV is extracted
        size=0,
        ext=ext,
        kind=kind,
        media_type=MEDIA_TYPES.get(ext) or mimetypes.guess_type(display_name)[0] or "application/octet-stream",
        duration=probe.get("duration"),
        has_video=probe.get("has_video"),
        has_audio=probe.get("has_audio"),
        source="url",
        url=url,
    )
    with FILES_LOCK:
        FILES[file_id] = media
    if payload.replace and payload.replace != file_id:
        try:
            await asyncio.to_thread(_remove_media_entry, payload.replace, True)
        except Exception:  # noqa: BLE001 - cleanup must never fail a URL load
            pass
    return JSONResponse(status_code=201, content={"file": media.public()})


class LocalFileParams(BaseModel):
    path: str
    replace: Optional[str] = None


@app.post("/api/local-file")
async def create_local_file(payload: LocalFileParams) -> Any:
    """Register a local file picked by the Electron native dialog (played/streamed in place)."""
    raw = str(payload.path or "").strip().strip('"')
    if not raw or "\x00" in raw:
        return api_error(400, "invalid_local_path", "")
    try:
        source_path = Path(raw).expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        return api_error(404, "file_not_found", raw)
    if not source_path.is_file():
        return api_error(400, "invalid_local_path", raw)
    ext = source_path.suffix.lower()
    if ext not in ALLOWED_EXTS:
        return api_error(400, "unsupported_format", ext or source_path.name)
    try:
        size = source_path.stat().st_size
    except OSError:
        return api_error(404, "file_not_found", raw)
    if size <= 0:
        return api_error(400, "empty_file", source_path.name)
    probe: dict[str, Any] = {"duration": None, "has_video": None, "has_audio": None}
    try:
        probe = await asyncio.to_thread(probe_media, source_path, ffmpeg_path())
    except Exception:  # noqa: BLE001 - probe is best-effort; ffmpeg will report real errors later
        pass
    if probe.get("has_audio") is False:
        return api_error(400, "no_audio_stream", source_path.name)
    if probe.get("has_video") is True:
        kind = "video"
    elif probe.get("has_video") is False:
        kind = "audio"
    else:
        kind = "video" if ext in VIDEO_EXTS else "audio"
    file_id = uuid.uuid4().hex[:12]
    media = MediaFile(
        id=file_id,
        name=source_path.name[:200],
        path=source_path,  # original file on disk, never copied into tmp/
        size=size,
        ext=ext,
        kind=kind,
        media_type=MEDIA_TYPES.get(ext) or mimetypes.guess_type(source_path.name)[0] or "application/octet-stream",
        duration=probe.get("duration"),
        has_video=probe.get("has_video"),
        has_audio=probe.get("has_audio"),
        source="local",
    )
    with FILES_LOCK:
        FILES[file_id] = media
    if payload.replace and payload.replace != file_id:
        try:
            await asyncio.to_thread(_remove_media_entry, payload.replace, True)
        except Exception:  # noqa: BLE001 - cleanup must never fail a local-file load
            pass
    return JSONResponse(status_code=201, content={"file": media.public()})


@app.get("/api/files/{file_id}")
async def get_file(file_id: str) -> Any:
    with FILES_LOCK:
        media = FILES.get(file_id)
    if media is None:
        return api_error(404, "file_not_found")
    if media.wav_path is None and media.duration is None and media.available():
        try:
            media.duration = probe_media(media.input_ref, ffmpeg_path()).get("duration")
        except Exception:  # noqa: BLE001
            pass
    return {"file": media.public()}


@app.delete("/api/files/{file_id}")
async def delete_file(file_id: str) -> Any:
    """Remove a media file and its temp folder. Refused while a job or live session uses it."""
    with FILES_LOCK:
        media = FILES.get(file_id)
        if media is None:
            return api_error(404, "file_not_found")
        if _file_in_use(file_id):
            return api_error(409, "file_in_use", "")
        FILES.pop(file_id, None)
    _drop_media_artifacts(media)
    return {"ok": True}


@app.delete("/api/media/{file_id}")
async def delete_media(file_id: str, force: int = 0) -> Any:
    """Delete a media file's temp folder.

    ``?force=1`` (used by the trash button) cancels any running job/ffmpeg/live stream for the
    media, releases its open handles, and force-deletes the folder with short Windows retries.
    """
    if not force:
        with FILES_LOCK:
            media = FILES.get(file_id)
            if media is None:
                return api_error(404, "file_not_found")
            if _file_in_use(file_id):
                return api_error(409, "file_in_use", "")
        await asyncio.to_thread(_remove_media_entry, file_id, False)
        return {"ok": True}

    def _force_remove() -> dict[str, Any]:
        folder = MEDIA_DIR / file_id
        existed = (file_id in FILES) or folder.exists()
        removed = _remove_media_entry(file_id, force=True)
        # Double-check the folder itself (e.g. folder left behind without a registry entry).
        if folder.exists():
            _rmtree_retry(folder, attempts=20, delay=0.06)
        if folder.exists():
            _schedule_rmtree_retry(folder, delay=0.2, attempts=30)
        return {
            "ok": True,
            "removed": bool(removed),
            "existed": bool(existed),
            "folder_exists": folder.exists(),
        }

    try:
        return await asyncio.to_thread(_force_remove)
    except Exception as exc:  # noqa: BLE001
        return api_error(500, "media_delete_failed", str(exc))


@app.post("/api/session/close")
@app.post("/api/files/purge")
async def purge_session_media(request: Request) -> Any:
    """Page-close / purge hook: cancel running work and delete every media temp folder right away."""
    keep: set[str] = set()
    try:
        raw = await request.body()
        if raw:
            body = json.loads(raw.decode("utf-8", "replace"))
            if isinstance(body, dict):
                if isinstance(body.get("keep"), list):
                    keep = {str(x) for x in body["keep"]}
                if body.get("keep_file_id"):
                    keep.add(str(body["keep_file_id"]))
    except Exception:  # noqa: BLE001 - sendBeacon body is optional
        pass
    try:
        result = await asyncio.to_thread(_purge_session_media, keep)
    except Exception as exc:  # noqa: BLE001
        return api_error(500, "session_close_failed", str(exc))
    return result


@app.api_route("/api/media/{file_id}", methods=["GET", "HEAD"])
async def get_media(file_id: str, request: Request, audio: int = 0) -> Response:
    with FILES_LOCK:
        media = FILES.get(file_id)
    if media is None or not media.available():
        return api_error(404, "file_not_found")
    if audio:
        # Browser-friendly fallback: the extracted 16 kHz mono WAV (plays/seeks everywhere).
        # For URL media ffmpeg reads the remote URL directly into this WAV (no video copy).
        try:
            wav_path = await asyncio.to_thread(ensure_wav, media)
        except Exception as exc:  # noqa: BLE001
            return api_error(500, "audio_extract_failed", str(exc))
        return ranged_response(wav_path, request, "audio/wav")
    if media.is_url:
        return RedirectResponse(url=media.url or "/", status_code=307)
    return ranged_response(media.path, request, media.media_type)


# -- batch endpoints -------------------------------------------------------- #

@app.post("/api/batch")
async def create_batch(params: BatchParams) -> Any:
    formats = normalize_formats(params.formats)
    if not formats:
        return api_error(400, "no_formats_selected", "")
    try:
        output_dir = resolve_output_dir(params.output_dir)
    except ValueError:
        return api_error(400, "output_dir_outside_workspace", str(params.output_dir))
    if not (1 <= int(params.beam) <= MAX_BEAM):
        return api_error(400, "bad_beam", str(params.beam))
    cleaned = BatchParams(
        file_id=params.file_id,
        lang=normalize_lang(params.lang),
        formats=formats,
        beam=int(params.beam),
        threads=resolve_threads(params.threads),
        paragraphs=bool(params.paragraphs),
        output_dir=rel_to_workspace(output_dir),
    )
    try:
        job = start_batch_job(cleaned)
    except LookupError:
        return api_error(404, "file_not_found")
    except RuntimeError as exc:
        if str(exc) == "active_job_exists":
            return api_error(409, "active_job_exists", "")
        return api_error(500, "job_start_failed", str(exc))
    except Exception as exc:  # noqa: BLE001
        return api_error(500, "job_start_failed", str(exc))
    return JSONResponse(status_code=202, content={"job": job.snapshot()})


@app.get("/api/batch/{job_id}")
async def get_batch(job_id: str) -> Any:
    job = JOBS.get(job_id)
    if job is None:
        return api_error(404, "job_not_found")
    return {"job": job.snapshot(), "result": job.result if job.status == "done" else None}


@app.get("/api/batch/{job_id}/events")
async def batch_events(job_id: str, request: Request) -> Any:
    job = JOBS.get(job_id)
    if job is None:
        return api_error(404, "job_not_found")

    async def event_stream():
        last_version = -1
        last_sent = 0.0
        while True:
            if await request.is_disconnected():
                break
            snap = job.snapshot()
            now = time.monotonic()
            terminal = snap["status"] in TERMINAL_STATUSES
            if snap["version"] != last_version or (now - last_sent) >= 0.2:
                last_version = snap["version"]
                last_sent = now
                yield f"event: progress\ndata: {json.dumps(snap, ensure_ascii=False)}\n\n"
            if terminal:
                yield f"event: end\ndata: {json.dumps({'status': snap['status']})}\n\n"
                break
            await asyncio.sleep(0.1)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.post("/api/batch/{job_id}/cancel")
async def cancel_batch(job_id: str) -> Any:
    job = JOBS.get(job_id)
    if job is None:
        return api_error(404, "job_not_found")
    if job.status in TERMINAL_STATUSES:
        return {"job": job.snapshot(), "already_finished": True}
    job.cancel_event.set()
    job.update()  # bump version so SSE pushes the "cancelling" state promptly
    return {"job": job.snapshot()}


@app.get("/api/batch/{job_id}/download/{fmt}")
async def download_batch(job_id: str, fmt: str) -> Any:
    job = JOBS.get(job_id)
    if job is None:
        return api_error(404, "job_not_found")
    fmt = fmt.lower().lstrip(".")
    if job.status != "done" or job.result is None:
        return api_error(409, "job_not_done")
    info = job.result.get("files", {}).get(fmt)
    if not info:
        return api_error(404, "format_not_generated", fmt)
    path = Path(info["path"])
    if not path.is_file():
        return api_error(404, "file_not_found", info["name"])
    media_type = {"txt": "text/plain; charset=utf-8", "srt": "application/x-subrip; charset=utf-8", "json": "application/json"}.get(fmt, "application/octet-stream")
    return FileResponse(path, media_type=media_type, filename=info["name"])


@app.post("/api/open-folder")
async def open_folder(payload: dict[str, Any]) -> Any:
    raw = str(payload.get("path") or DEFAULT_OUTPUT_DIR).strip()
    try:
        folder = resolve_output_dir(raw)
    except ValueError:
        return api_error(400, "output_dir_outside_workspace", raw)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return api_error(500, "open_folder_failed", str(exc))
    try:
        if os.name == "nt":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(folder)])
        else:
            subprocess.Popen(["xdg-open", str(folder)])
    except Exception as exc:  # noqa: BLE001
        return api_error(500, "open_folder_failed", str(exc))
    return {"ok": True, "path": str(folder)}


# -- vocabulary lookup + notebook (no AI APIs) ------------------------------ #

class LookupParams(BaseModel):
    query: str
    context: Optional[str] = None
    context_time: Optional[str] = None
    source: Optional[str] = None
    translation_mode: Optional[str] = None
    translation_engine: Optional[str] = None
    allow_online_fallback: Optional[bool] = None


@app.post("/api/lookup")
async def lookup_word(params: LookupParams) -> Any:
    """Free dictionary + Persian translation (Online or Offline local model), SQLite cached."""
    query = (params.query or "").strip()
    if not query:
        return api_error(400, "empty_query", "")
    if len(query) > lookup_service.MAX_QUERY_LEN:
        return api_error(400, "query_too_long", str(lookup_service.MAX_QUERY_LEN))
    raw_mode = str(params.translation_mode or "online").strip().lower()
    if raw_mode in ("online", "online_fast"):
        mode = "online"
    elif raw_mode in ("offline", "local"):
        mode = "offline"
    else:
        return api_error(400, "invalid_translation_mode", raw_mode)
    engine: Optional[str] = None
    if params.translation_engine is not None and str(params.translation_engine).strip():
        engine = str(params.translation_engine).strip()
        if engine not in lookup_service.LOCAL_TRANSLATORS:
            return api_error(400, "invalid_translation_engine", engine)
    try:
        result = await asyncio.to_thread(
            lookup_service.lookup,
            query,
            params.context,
            params.context_time,
            params.source,
            translation_mode=mode,
            allow_online_fallback=bool(params.allow_online_fallback),
            local_engine=engine,
        )
    except ValueError as exc:
        code = str(exc) if str(exc) in ("empty_query", "query_too_long") else "lookup_failed"
        return api_error(400, code, "")
    except Exception as exc:  # noqa: BLE001
        return api_error(500, "lookup_failed", str(exc))
    return result


@app.get("/api/translate/status")
async def translate_status(engine: Optional[str] = None) -> Any:
    """Describe the selected offline translator without loading/downloading the model."""
    selected = str(engine or "").strip() or None
    if selected is not None and selected not in lookup_service.LOCAL_TRANSLATORS:
        return api_error(400, "invalid_translation_engine", selected)
    try:
        return await asyncio.to_thread(lookup_service.local_translator_status, selected)
    except Exception as exc:  # noqa: BLE001
        return api_error(500, "translate_status_failed", str(exc))


class VocabParams(BaseModel):
    word: str
    translation: str = ""
    part_of_speech: str = ""
    phonetic: str = ""
    audio_url: str = ""
    context_en: str = ""
    context_fa: str = ""
    context_time: str = ""
    examples: list[dict[str, Any]] = Field(default_factory=list)
    source: str = ""


@app.post("/api/vocab")
async def create_vocab(params: VocabParams) -> Any:
    try:
        entry, created = await asyncio.to_thread(lookup_service.save_vocab, params.model_dump())
    except ValueError as exc:
        code = str(exc) if str(exc) == "empty_word" else "vocab_save_failed"
        return api_error(400, code, "")
    except Exception as exc:  # noqa: BLE001
        return api_error(500, "vocab_save_failed", str(exc))
    return JSONResponse(status_code=201 if created else 200, content={"entry": entry, "duplicate": not created})


@app.get("/api/vocab")
async def list_vocab(
    q: str = "",
    filter: str = "all",
    limit: int = 200,
    offset: int = 0,
) -> Any:
    try:
        data = await asyncio.to_thread(
            lookup_service.list_vocab, q, filter, max(1, min(1000, int(limit))), max(0, int(offset))
        )
    except Exception as exc:  # noqa: BLE001
        return api_error(500, "vocab_load_failed", str(exc))
    return data


@app.get("/api/vocab/export")
async def export_vocab(format: str = "csv") -> Any:
    fmt = (format or "csv").lower()
    if fmt not in ("csv", "json"):
        return api_error(400, "vocab_export_failed", "format must be csv or json")
    try:
        filename, media_type, blob = await asyncio.to_thread(lookup_service.export_vocab, fmt)
    except Exception as exc:  # noqa: BLE001
        return api_error(500, "vocab_export_failed", str(exc))
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
    }
    return Response(content=blob, media_type=media_type, headers=headers)


@app.delete("/api/vocab/{entry_id}")
async def delete_vocab(entry_id: int) -> Any:
    try:
        removed = await asyncio.to_thread(lookup_service.delete_vocab, entry_id)
    except Exception as exc:  # noqa: BLE001
        return api_error(500, "vocab_delete_failed", str(exc))
    if not removed:
        return api_error(404, "vocab_not_found", str(entry_id))
    return {"ok": True}


# -- local Ollama integration (English AI tutor; no cloud AI APIs) ----------- #

def _ollama_base_url() -> str:
    raw = (
        os.environ.get("TINYASR_OLLAMA_URL")
        or os.environ.get("OLLAMA_BASE_URL")
        or "http://127.0.0.1:11434"
    )
    return str(raw).strip().rstrip("/") or "http://127.0.0.1:11434"


def _ollama_parts() -> tuple[str, str, int, str]:
    parsed = urllib.parse.urlparse(_ollama_base_url())
    scheme = "https" if (parsed.scheme or "http").lower() == "https" else "http"
    host = parsed.hostname or "127.0.0.1"
    try:
        port = parsed.port or (443 if scheme == "https" else 11434)
    except ValueError:
        port = 443 if scheme == "https" else 11434
    prefix = (parsed.path or "").rstrip("/")
    return scheme, host, port, prefix


def _ollama_connection(timeout: float) -> http.client.HTTPConnection:
    scheme, host, port, _prefix = _ollama_parts()
    if scheme == "https":
        return http.client.HTTPSConnection(host, port, timeout=timeout)
    return http.client.HTTPConnection(host, port, timeout=timeout)


_CODER_MODEL_RE = re.compile(r"(coder|codellama|codegemma|codestral|starcoder|codeqwen|deepseek-coder|dolphincoder)", re.I)
_PARAM_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*b\b", re.I)


def _model_base(name: str) -> str:
    return str(name or "").split(":", 1)[0].strip().lower()


def _model_size_b(name: str) -> float:
    m = _PARAM_SIZE_RE.search(str(name or ""))
    try:
        return float(m.group(1)) if m else 1e9
    except ValueError:
        return 1e9


def _pick_recommended_model(models: list[str]) -> str:
    if not models:
        return ""
    # 1) phi4-mini is the preferred fast general English tutor.
    for name in models:
        if _model_base(name) == "phi4-mini" or "phi4-mini" in str(name).lower():
            return name
    # 2) Otherwise prefer a small non-coder model.
    non_coder = [m for m in models if not _CODER_MODEL_RE.search(str(m))]
    pool = non_coder or list(models)
    mini = [m for m in pool if "mini" in str(m).lower()]
    if mini:
        return mini[0]
    # Prefer the smallest parameter count we can parse (fall back to list order).
    return sorted(pool, key=lambda m: (_model_size_b(m), pool.index(m)))[0]


def probe_ollama(timeout: float = 1.5) -> dict[str, Any]:
    """Probe the local Ollama server with a short timeout; never raises."""
    base_url = _ollama_base_url()
    conn: Optional[http.client.HTTPConnection] = None
    try:
        _scheme, _host, _port, prefix = _ollama_parts()
        conn = _ollama_connection(timeout)
        conn.request("GET", prefix + "/api/tags", headers={"Accept": "application/json"})
        resp = conn.getresponse()
        raw = resp.read()
        if resp.status != 200:
            return {
                "available": False, "models": [], "recommended": "", "base_url": base_url,
                "error": f"HTTP {resp.status}",
            }
        data = json.loads(raw.decode("utf-8", "replace") or "{}")
        models: list[str] = []
        for item in data.get("models") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("model") or "").strip()
            if name and name not in models:
                models.append(name)
        return {
            "available": True,
            "models": models,
            "recommended": _pick_recommended_model(models),
            "base_url": base_url,
        }
    except Exception as exc:  # noqa: BLE001 - Ollama offline must never break the app
        return {
            "available": False, "models": [], "recommended": "", "base_url": base_url,
            "error": type(exc).__name__,
        }
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass


@app.get("/api/ollama/status")
async def ollama_status() -> dict[str, Any]:
    """Connection status + installed local models (short 1.5 s probe, offline-safe)."""
    return await asyncio.to_thread(probe_ollama, 1.5)


class OllamaAskParams(BaseModel):
    model: Optional[str] = None
    word_or_phrase: str = ""
    context_sentence: str = ""
    question: str = ""
    mode: str = "chat"
    history: list[dict[str, Any]] = Field(default_factory=list)


_OLLAMA_SYSTEM_PROMPT = (
    "You are a concise, practical English teacher helping a Persian-speaking learner who is "
    "watching an English movie with subtitles. Teach English only (never write the explanation in "
    "Persian; the learner uses a separate dictionary for Persian translation).\n"
    "Rules:\n"
    "1. Focus on the requested word or phrase AS USED IN THE MOVIE SENTENCE. Explain its meaning in "
    "this exact scene, not just a generic dictionary definition.\n"
    "2. Explain grammar and usage nuances that matter here: part of speech, common patterns, "
    "collocations, register (formal/informal/slang), and pitfalls or common mistakes.\n"
    "3. Give short, natural everyday examples when asked.\n"
    "4. If the learner writes their own English sentence or question, politely correct any English "
    "mistakes first (show the corrected version), then answer what they meant to ask.\n"
    "5. Be well-structured but compact: short paragraphs or a few bullets, no long essays, no filler. "
    "Use plain text with simple markdown (bold, backticks, short lists).\n"
    "6. If the input is unclear, make a sensible interpretation from the movie context and say so "
    "briefly. Stay strictly on English learning."
)


def _clean_text(value: Any, limit: int) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ").strip()
    return text[:limit]


def _build_tutor_user_prompt(params: OllamaAskParams) -> str:
    word = _clean_text(params.word_or_phrase, 200)
    context = _clean_text(params.context_sentence, 700)
    question = str(params.question or "").strip()[:2000]
    mode = str(params.mode or "chat").strip().lower()
    lines: list[str] = []
    if word:
        lines.append(f"Word/phrase: {word}")
    if context:
        lines.append(f"Movie sentence (context): {context}")
    if mode == "explain_context":
        lines.append(
            f"Task: Explain what \"{word or 'the expression'}\" means in this exact movie sentence. "
            "Cover the meaning in this scene, why it is used here, and the nuance a learner might miss. "
            "Keep it concise (about 4-7 short lines or bullets)."
        )
    elif mode == "grammar":
        lines.append(
            f"Task: Explain the grammar and usage of \"{word or 'the expression'}\" as used in the "
            "movie sentence. Include its part of speech, common patterns/collocations, register, and "
            "common learner mistakes or pitfalls. Keep it concise and practical."
        )
    elif mode == "examples":
        lines.append(
            f"Task: Give 3 natural, everyday example sentences using \"{word or 'the expression'}\" "
            "in the same sense as the movie sentence. Number them 1-3 and keep each example short."
        )
    elif mode == "check_sentence":
        if question:
            lines.append(
                f"The learner wrote this sentence using \"{word or 'the expression'}\": {question}\n"
                "Task: Politely correct any English mistakes. First give the corrected sentence, then "
                "briefly explain the most important fixes. If the sentence is already correct, say so "
                "and suggest one small improvement if useful."
            )
        else:
            lines.append(
                f"Task: Ask the learner to write their own sentence using \"{word or 'the expression'}\", "
                "in one short sentence, and say you will correct it."
            )
    else:
        lines.append(f"Learner's question: {question or 'Help me understand this expression in context.'}")
        lines.append(
            "Task: Answer the learner's question directly as a concise, practical English teacher, "
            "using the movie sentence for context. If their question has English mistakes, correct them "
            "politely first."
        )
    return "\n".join(lines)


class _ThinkSplitter:
    """Split streamed content into normal answer text and `` thinking...</think>`` reasoning."""

    OPEN_TAG = "<think>"
    CLOSE_TAG = "</think>"

    def __init__(self) -> None:
        self.in_think = False
        self.buf = ""
        self.content_parts: list[str] = []
        self.thinking_parts: list[str] = []

    @property
    def content(self) -> str:
        return "".join(self.content_parts)

    @property
    def thinking(self) -> str:
        return "".join(self.thinking_parts)

    def _emit(self, kind: str, text: str) -> Optional[tuple[str, str]]:
        if not text:
            return None
        if kind == "thinking":
            self.thinking_parts.append(text)
        else:
            self.content_parts.append(text)
        return kind, text

    @staticmethod
    def _partial_suffix_len(text: str, tag: str) -> int:
        max_len = min(len(text), len(tag) - 1)
        for n in range(max_len, 0, -1):
            if text.endswith(tag[:n]):
                return n
        return 0

    def feed(self, chunk: str) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        self.buf += chunk
        while self.buf:
            if not self.in_think:
                idx = self.buf.find(self.OPEN_TAG)
                if idx >= 0:
                    pre = self.buf[:idx]
                    item = self._emit("token", pre)
                    if item:
                        out.append(item)
                    self.buf = self.buf[idx + len(self.OPEN_TAG):]
                    self.in_think = True
                    continue
                keep = self._partial_suffix_len(self.buf, self.OPEN_TAG)
                if keep:
                    pre = self.buf[:-keep]
                    self.buf = self.buf[-keep:]
                else:
                    pre = self.buf
                    self.buf = ""
                item = self._emit("token", pre)
                if item:
                    out.append(item)
                break
            else:
                idx = self.buf.find(self.CLOSE_TAG)
                if idx >= 0:
                    pre = self.buf[:idx]
                    item = self._emit("thinking", pre)
                    if item:
                        out.append(item)
                    self.buf = self.buf[idx + len(self.CLOSE_TAG):]
                    self.in_think = False
                    continue
                keep = self._partial_suffix_len(self.buf, self.CLOSE_TAG)
                if keep:
                    pre = self.buf[:-keep]
                    self.buf = self.buf[-keep:]
                else:
                    pre = self.buf
                    self.buf = ""
                item = self._emit("thinking", pre)
                if item:
                    out.append(item)
                break
        return out

    def flush(self) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        if self.buf:
            item = self._emit("thinking" if self.in_think else "token", self.buf)
            self.buf = ""
            if item:
                out.append(item)
        return out


_OLLAMA_OOM_RE = re.compile(
    r"(out of memory|out-of-memory|oom|cuda|0xc0000005|vram|memory allocation|"
    r"insufficient memory|llama-server process has terminated)",
    re.I,
)


def _is_ollama_oom_error(status: int, detail: str) -> bool:
    """True for the GPU OOM / CUDA / access-violation 500s that should retry on CPU."""
    if status not in (0, 500):
        return False
    return bool(_OLLAMA_OOM_RE.search(detail or ""))


_OLLAMA_UNKNOWN_FIELD_RE = re.compile(
    r"(unknown field|unknown_field|unrecognized|unexpected|unsupported|not supported|"
    r"does not support|not support|extra field|invalid.*(?:field|request|json|option)|"
    r"failed to unmarshal|json:\s*cannot unmarshal)",
    re.I,
)


def _is_reasoning_model(model: str) -> bool:
    return "deepseek-r1" in str(model or "").lower()


def _ollama_rejects_think(status: int, detail: str, request_body: dict[str, Any]) -> bool:
    if "think" not in request_body:
        return False
    if status not in (400, 422, 500):
        return False
    text = detail or ""
    if not _OLLAMA_UNKNOWN_FIELD_RE.search(text):
        return False
    # Unknown-field errors mention the rejected think field (or the JSON decoder complains).
    return "think" in text.lower() or bool(re.search(r"(unknown field|unrecognized|unmarshal|extra field)", text, re.I))


def _ollama_stream_worker(
    body: dict[str, Any],
    model: str,
    loop: asyncio.AbstractEventLoop,
    queue: "asyncio.Queue[Optional[dict[str, Any]]]",
    stop_event: threading.Event,
    holder: dict[str, Any],
) -> None:
    def push(item: Optional[dict[str, Any]]) -> None:
        if stop_event.is_set() and item is not None:
            return
        try:
            loop.call_soon_threadsafe(queue.put_nowait, item)
        except Exception:  # noqa: BLE001 - event loop closed (client gone)
            pass

    def close_conn(conn: Optional[http.client.HTTPConnection]) -> None:
        if conn is None:
            return
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass

    cpu_fallback = False
    removed_think = "think" not in body
    attempts = 0
    try:
        while attempts < 4 and not stop_event.is_set():
            attempts += 1
            request_body = json.loads(json.dumps(body, ensure_ascii=False))
            if removed_think:
                request_body.pop("think", None)
            if cpu_fallback:
                options = dict(request_body.get("options") or {})
                options["num_gpu"] = 0
                request_body["options"] = options
            conn: Optional[http.client.HTTPConnection] = None
            retry_request = False
            try:
                _scheme, _host, _port, prefix = _ollama_parts()
                conn = _ollama_connection(timeout=300.0)
                holder["conn"] = conn
                raw_body = json.dumps(request_body, ensure_ascii=False).encode("utf-8")
                conn.request(
                    "POST",
                    prefix + "/api/chat",
                    body=raw_body,
                    headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
                )
                resp = conn.getresponse()
                if resp.status != 200:
                    detail = resp.read().decode("utf-8", "replace")[:600]
                    if (
                        "think" in request_body and not removed_think
                        and attempts < 4 and not stop_event.is_set()
                        and _ollama_rejects_think(resp.status, detail, request_body)
                    ):
                        # Older Ollama builds may not know the top-level "think" field.
                        removed_think = True
                        retry_request = True
                        close_conn(conn)
                        try:
                            holder.pop("conn", None)
                        except Exception:  # noqa: BLE001
                            pass
                        continue
                    can_retry_oom = (
                        not cpu_fallback and attempts < 4 and not stop_event.is_set()
                        and _is_ollama_oom_error(resp.status, detail)
                    )
                    if can_retry_oom:
                        close_conn(conn)
                        try:
                            holder.pop("conn", None)
                        except Exception:  # noqa: BLE001
                            pass
                        cpu_fallback = True
                        push({
                            "type": "fallback", "cpu": True,
                            "message": f"Ollama GPU error ({detail or 'HTTP 500'}); retrying on CPU",
                        })
                        continue
                    push({"type": "error", "message": f"Ollama HTTP {resp.status}: {detail or 'request failed'}"})
                    return
                splitter = _ThinkSplitter()
                field_thinking_parts: list[str] = []
                attempt_emitted = False
                while not stop_event.is_set():
                    line = resp.readline()
                    if not line:
                        break
                    text = line.decode("utf-8", "replace").strip()
                    if not text:
                        continue
                    try:
                        obj = json.loads(text)
                    except Exception:  # noqa: BLE001
                        continue
                    if not isinstance(obj, dict):
                        continue
                    if obj.get("error"):
                        err_text = str(obj.get("error"))[:600]
                        if (
                            not attempt_emitted and "think" in request_body and not removed_think
                            and attempts < 4 and not stop_event.is_set()
                            and _ollama_rejects_think(400, err_text, request_body)
                        ):
                            removed_think = True
                            retry_request = True
                            close_conn(conn)
                            try:
                                holder.pop("conn", None)
                            except Exception:  # noqa: BLE001
                                pass
                            break
                        can_retry_oom = (
                            not cpu_fallback and not attempt_emitted and attempts < 4
                            and not stop_event.is_set() and _is_ollama_oom_error(500, err_text)
                        )
                        if can_retry_oom:
                            retry_request = True
                            cpu_fallback = True
                            close_conn(conn)
                            try:
                                holder.pop("conn", None)
                            except Exception:  # noqa: BLE001
                                pass
                            push({
                                "type": "fallback", "cpu": True,
                                "message": f"Ollama GPU error ({err_text}); retrying on CPU",
                            })
                            break
                        push({"type": "error", "message": err_text})
                        return
                    msg = obj.get("message") or {}
                    if isinstance(msg, dict):
                        thinking = msg.get("thinking")
                        if isinstance(thinking, str) and thinking:
                            attempt_emitted = True
                            field_thinking_parts.append(thinking)
                            push({"type": "thinking", "delta": thinking})
                        content = msg.get("content")
                        if isinstance(content, str) and content:
                            for kind, delta in splitter.feed(content):
                                attempt_emitted = True
                                push({"type": kind, "delta": delta})
                    if obj.get("done"):
                        unclosed_think = splitter.in_think
                        for kind, delta in splitter.flush():
                            push({"type": kind, "delta": delta})
                        final_content = splitter.content
                        all_thinking = "".join(field_thinking_parts) + splitter.thinking
                        rescued = False
                        if not final_content.strip() and all_thinking.strip():
                            # The model exhausted its budget inside reasoning (or ended without an
                            # answer): show that text as the answer + a clear notice instead of an
                            # empty collapsed "Thinking" box.
                            rescued = True
                            final_content = all_thinking.strip()
                            all_thinking = ""
                            push({"type": "token", "delta": final_content})
                            push({
                                "type": "notice", "code": "think_only",
                                "message": "The model ended without a final answer; showing its reasoning text instead.",
                            })
                        push({
                            "type": "done",
                            "model": obj.get("model") or model,
                            "done_reason": obj.get("done_reason"),
                            "content": final_content,
                            "thinking": all_thinking,
                            "unclosed_think": bool(rescued or unclosed_think),
                            "think_only": rescued,
                            "cpu_fallback": cpu_fallback,
                        })
                        return
                if retry_request:
                    continue
                if not stop_event.is_set():
                    push({"type": "error", "message": "Ollama stream ended unexpectedly"})
                return
            except Exception as exc:  # noqa: BLE001
                if not stop_event.is_set():
                    push({"type": "error", "message": str(exc) or type(exc).__name__})
                return
            finally:
                if conn is not None:
                    close_conn(conn)
                try:
                    if holder.get("conn") is conn:
                        holder.pop("conn", None)
                except Exception:  # noqa: BLE001
                    pass
    finally:
        if not stop_event.is_set():
            push(None)

def _sse_line(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@app.post("/api/ollama/ask")
async def ollama_ask(params: OllamaAskParams, request: Request) -> Any:
    """Stream a concise English-tutor answer from local Ollama via SSE."""
    word = _clean_text(params.word_or_phrase, 200)
    context = _clean_text(params.context_sentence, 700)
    question = str(params.question or "").strip()[:2000]
    mode = str(params.mode or "chat").strip().lower()
    if mode not in ("chat", "explain_context", "grammar", "examples", "check_sentence"):
        mode = "chat"
    if not word and not question and mode == "chat":
        return api_error(400, "ollama_bad_request", "word_or_phrase or question is required")
    clean_params = OllamaAskParams(
        model=params.model, word_or_phrase=word, context_sentence=context,
        question=question, mode=mode, history=params.history,
    )
    status = await asyncio.to_thread(probe_ollama, 1.5)
    if not status.get("available"):
        return api_error(503, "ollama_offline", str(status.get("error") or "Ollama is not reachable"))
    models = list(status.get("models") or [])
    requested_model = str(params.model or "").strip()
    model = requested_model or str(status.get("recommended") or "") or (models[0] if models else "")
    if not model:
        return api_error(400, "ollama_no_model", "No Ollama model is installed")
    if models and model not in models:
        # Allow matching without the implicit :latest tag; otherwise fall back to a model that exists.
        matches = [m for m in models if m == f"{model}:latest" or _model_base(m) == _model_base(model)]
        if matches:
            model = matches[0]
        elif requested_model:
            return api_error(400, "ollama_no_model", f"Model '{model}' is not installed")
        else:
            model = models[0]

    messages: list[dict[str, str]] = [{"role": "system", "content": _OLLAMA_SYSTEM_PROMPT}]
    history = params.history if isinstance(params.history, list) else []
    for item in history[-12:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip().lower()
        if role not in ("user", "assistant"):
            continue
        content = str(item.get("content") or "").strip()
        if not content:
            continue
        messages.append({"role": role, "content": content[:4000]})
    messages.append({"role": "user", "content": _build_tutor_user_prompt(clean_params)})

    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": True,
        # Conservative VRAM footprint for 6 GB GPUs (~4.5 GB usable): short context, and enough
        # answer budget for reasoning models not to run out mid-answer.
        "options": {"temperature": 0.4, "num_ctx": 1024, "num_predict": 1024},
    }
    if _is_reasoning_model(model):
        # Ollama 0.9+: answer directly instead of spending the token budget inside reasoning.
        # Older servers reject this unknown field; the stream worker retries without it.
        body["think"] = False

    async def event_stream():
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Optional[dict[str, Any]]] = asyncio.Queue()
        stop_event = threading.Event()
        holder: dict[str, Any] = {}
        worker = threading.Thread(
            target=_ollama_stream_worker,
            args=(body, model, loop, queue, stop_event, holder),
            name="ollama-chat",
            daemon=True,
        )
        yield _sse_line({"type": "start", "model": model, "mode": mode})
        worker.start()
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=0.25)
                except asyncio.TimeoutError:
                    continue
                if item is None:
                    break
                yield _sse_line(item)
                if item.get("type") in ("done", "error"):
                    break
        finally:
            stop_event.set()
            conn = holder.get("conn")
            if conn is not None:
                # Shut the socket down first so a worker blocked in readline() wakes up and exits.
                sock = getattr(conn, "sock", None)
                if sock is not None:
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    conn.close()
                except Exception:  # noqa: BLE001
                    pass

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# -- live websocket --------------------------------------------------------- #

@app.websocket("/ws/live/{file_id}")
async def live_websocket(
    websocket: WebSocket,
    file_id: str,
    lang: str = "auto",
    beam: int = 4,
    threads: int = 0,
    para: int = 1,
) -> None:
    await websocket.accept()
    with FILES_LOCK:
        media = FILES.get(file_id)
    if media is None or not media.available():
        await websocket.send_json({"type": "error", "code": "file_not_found", "message": "uploaded file not found"})
        await websocket.close()
        return

    engine = LiveEngine(
        media,
        lang=normalize_lang(lang),
        beam=max(1, min(MAX_BEAM, int(beam))),
        threads=resolve_threads(threads),
        paragraphs=bool(para),
    )
    with FILES_LOCK:
        LIVE_USERS[file_id] = LIVE_USERS.get(file_id, 0) + 1
    closed = False
    wake = asyncio.Event()
    recv_task: Optional[asyncio.Task[Any]] = None

    async def safe_send(payload: dict[str, Any]) -> None:
        nonlocal closed
        if closed:
            return
        try:
            await websocket.send_json(payload)
        except Exception:  # noqa: BLE001 - client went away
            closed = True

    try:
        await safe_send({"type": "status", "stage": "preparing"})
        try:
            ready = await asyncio.to_thread(engine.prepare)
        except Exception as exc:  # noqa: BLE001
            await safe_send({"type": "error", "code": "live_prepare_failed", "message": str(exc) or type(exc).__name__})
            try:
                await asyncio.to_thread(engine.close)
            except Exception:  # noqa: BLE001
                pass
            try:
                await websocket.close()
            except Exception:  # noqa: BLE001
                pass
            return
        await safe_send({"type": "ready", **ready})

        state: dict[str, Any] = {
            "time": 0.0, "playing": False, "epoch": 0, "seek": False, "ended": False,
            "catchup": False, "prev_time": None,
        }

        async def receiver() -> None:
            nonlocal closed
            try:
                while True:
                    msg = await websocket.receive_json()
                    if not isinstance(msg, dict):
                        continue
                    typ = msg.get("type")
                    if typ in ("sync", "seek"):
                        try:
                            t = float(msg.get("time", 0.0))
                        except (TypeError, ValueError):
                            t = 0.0
                        clamped_t = max(0.0, min(t, engine.duration or t))
                        prev_t = state.get("prev_time")
                        jump = prev_t is not None and (
                            clamped_t > prev_t + MAX_FORWARD_JUMP_SEC
                            or clamped_t < prev_t - BACK_JUMP_TOLERANCE_SEC
                        )
                        # A continuous sync stream means normal playback (even if the server is
                        # lagging behind); a sudden jump is a seek and must reset the session.
                        state["catchup"] = typ == "sync" and not jump
                        state["prev_time"] = clamped_t
                        state["time"] = clamped_t
                        state["playing"] = bool(msg.get("playing", False))
                        if typ == "seek":
                            # Remember the requested seek position: rapidly following sync messages may
                            # advance state["time"], but the reset must happen at the seeked time.
                            state["seek"] = True
                            state["seek_time"] = state["time"]
                            state["catchup"] = False
                        state["epoch"] += 1
                        wake.set()
                    elif typ == "ended":
                        state["time"] = engine.duration
                        state["playing"] = False
                        state["ended"] = True
                        state["catchup"] = False
                        state["epoch"] += 1
                        wake.set()
                    elif typ == "pause":
                        state["playing"] = False
                        state["epoch"] += 1
                        wake.set()
            except WebSocketDisconnect:
                closed = True
            except Exception:  # noqa: BLE001
                closed = True
            finally:
                closed = True
                wake.set()

        recv_task = asyncio.create_task(receiver())
        processed = -1
        while not closed:
            await wake.wait()
            wake.clear()
            while not closed and state["epoch"] != processed:
                processed = state["epoch"]
                t = state["time"]
                playing = state["playing"]
                is_seek = bool(state["seek"])
                seek_t = float(state.get("seek_time", t))
                state["seek"] = False
                is_ended = bool(state["ended"])
                state["ended"] = False
                catchup = bool(state.get("catchup"))
                try:
                    if is_ended:
                        msgs = await asyncio.to_thread(engine.finish)
                    elif is_seek:
                        msgs = await asyncio.to_thread(engine.reset_to, seek_t)
                        # Recreate the TinyASR session and start streaming ffmpeg from the seek
                        # position immediately (does not wait for the next sync tick).
                        if playing:
                            msgs = [dict(m) for m in msgs] + [dict(m) for m in await asyncio.to_thread(engine.advance_to, seek_t, True)]
                    elif playing:
                        msgs = await asyncio.to_thread(engine.advance_to, t, catchup)
                    else:
                        msgs = []
                except Exception as exc:  # noqa: BLE001
                    msgs = [{"type": "error", "code": "live_error", "message": str(exc) or type(exc).__name__}]
                for m in msgs:
                    await safe_send(m)
                    if closed:
                        break
    except WebSocketDisconnect:
        closed = True
    except Exception:  # noqa: BLE001
        closed = True
    finally:
        closed = True
        wake.set()
        if recv_task is not None:
            recv_task.cancel()
            try:
                await recv_task
            except Exception:  # noqa: BLE001
                pass
        try:
            await asyncio.to_thread(engine.close)
        except Exception:  # noqa: BLE001
            pass
        # Session closed: forget the live user and delete the cached WAV when nothing else needs
        # it (the next live session / batch job re-extracts it on demand).
        with FILES_LOCK:
            remaining = LIVE_USERS.get(file_id, 0) - 1
            if remaining > 0:
                LIVE_USERS[file_id] = remaining
            else:
                LIVE_USERS.pop(file_id, None)
        try:
            await asyncio.to_thread(_release_media_wav, media)
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- #
# CLI entry point
# --------------------------------------------------------------------------- #

def _open_browser_later(url: str, delay: float = 1.2) -> None:
    def _open() -> None:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
    threading.Timer(delay, _open).start()


class _StudioServer(uvicorn.Server):
    """Uvicorn server that also wipes the temp workspace on SIGINT / SIGTERM / SIGBREAK."""

    def install_signal_handlers(self) -> None:  # type: ignore[override]
        try:
            super().install_signal_handlers()
        except Exception:  # noqa: BLE001
            pass
        for sig_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
            sig = getattr(signal, sig_name, None)
            if sig is None:
                continue
            try:
                previous = signal.getsignal(sig)
            except Exception:  # noqa: BLE001
                continue
            if not callable(previous):
                continue

            def _make_handler(prev):
                def _handler(signum, frame):
                    try:
                        _shutdown_cleanup()
                    except Exception:  # noqa: BLE001
                        pass
                    try:
                        return prev(signum, frame)
                    except Exception:  # noqa: BLE001
                        return None
                return _handler

            try:
                signal.signal(sig, _make_handler(previous))
            except Exception:  # noqa: BLE001
                pass


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description=f"{APP_NAME} - local-first bilingual video player, live subtitles & AI tutor (TinyASR engine)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1, local only)")
    parser.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
    parser.add_argument("--open", action="store_true", help="Open the browser after the server starts")
    parser.add_argument("--log-level", default="info", help="uvicorn log level (default: info)")
    args = parser.parse_args(argv)
    url = f"http://{args.host}:{args.port}"
    print(f"\n  {APP_NAME} {APP_VERSION}")
    print(f"  Local URL : {url}")
    print(f"  Threads   : recommended {RECOMMENDED_THREADS} (CPU cores: {CPU_COUNT})")
    print("  Press Ctrl+C to stop.\n")
    _install_windows_console_handler()
    if args.open:
        _open_browser_later(f"{url}/")
    try:
        config = uvicorn.Config(app, host=args.host, port=args.port, log_level=args.log_level, access_log=False)
        server = _StudioServer(config)
        server.run()
    finally:
        _shutdown_cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
