#!/usr/bin/env python3
"""Offline-friendly vocabulary lookup + SQLite notebook for PGS-FrameTalk.

No cloud AI / LLM APIs are used:

* Single English words are looked up in the free Dictionary API (dictionaryapi.dev) for phonetic
  text, a pronunciation audio URL, parts of speech, definitions and up to two real examples.
* English -> Persian translations (the selected word/phrase, the context sentence and the
  dictionary examples) can run in two modes:
  - **online** (default): the public Google Translate web endpoint (unofficial, no key) with
    MyMemory as a fallback;
  - **offline**: a pluggable local HuggingFace seq2seq model (``transformers``) loaded lazily on
    first use and kept on CUDA when free VRAM allows, otherwise on CPU. The active engine is
    configured in :data:`LOCAL_TRANSLATORS` / :data:`ACTIVE_LOCAL_ENGINE`.
* Every successful result is cached in ``data/vocab.db`` (SQLite) so repeated lookups are instant
  and keep working offline. Online and local translations use separate cache namespaces (the
  existing online keys are unchanged). Saved vocabulary lives in the same database.

All network calls use only the Python standard library (urllib) and fail soft: a timeout or a
missing dictionary entry never raises out of :func:`lookup`; offline translator failures are
reported as structured error codes in the response.
"""

from __future__ import annotations

import csv
import gc
import hashlib
import html
import importlib.util
import io
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("TINYASR_DATA_DIR") or (BASE_DIR / "data"))
VOCAB_DB = Path(os.environ.get("TINYASR_VOCAB_DB") or (DATA_DIR / "vocab.db"))

# Pluggable public endpoints (override with env vars for tests / self-hosted mirrors).
DICTIONARY_API = os.environ.get("TINYASR_DICTIONARY_API", "https://api.dictionaryapi.dev/api/v2/entries/en/")
GOOGLE_TRANSLATE_URL = os.environ.get("TINYASR_GOOGLE_TRANSLATE_URL", "https://translate.googleapis.com/translate_a/single")
MYMEMORY_URL = os.environ.get("TINYASR_MYMEMORY_URL", "https://api.mymemory.translated.net/get")
REQUEST_TIMEOUT = float(os.environ.get("TINYASR_LOOKUP_TIMEOUT", "6"))
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 PGSFrameTalk/1.1"
)

MAX_QUERY_LEN = 300
MAX_CONTEXT_LEN = 800
MAX_EXAMPLES = 2

_WORD_RE = re.compile(r"^[a-z][a-z'’\-]*$")
_WS_RE = re.compile(r"\s+")
_DB_LOCK = threading.RLock()
_initialized_paths: set[str] = set()

CSV_COLUMNS = [
    "Word",
    "Translation",
    "Part of Speech",
    "Phonetic",
    "Context Sentence",
    "Context Translation",
    "Timestamp",
    "Example Sentence(s)",
    "Example Translation(s)",
    "Audio URL",
    "Source",
    "Date Added",
]


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_space(value: Any) -> str:
    """Collapse all whitespace runs (including newlines) into single spaces and trim."""
    return _WS_RE.sub(" ", str(value or "")).strip()


def normalize_key(value: Any) -> str:
    """Normalised lookup key: lowercase, collapsed whitespace, outer quotes/punctuation trimmed."""
    text = normalize_space(value).lower()
    text = text.strip(" \t\"'“”‘’.,;:!?…")
    return text


def db_path() -> Path:
    return Path(VOCAB_DB)


def ensure_db() -> None:
    path = db_path()
    key = str(path)
    if key in _initialized_paths and path.exists():
        return
    with _DB_LOCK:
        if key in _initialized_paths and path.exists():
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=10)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS lookup_cache (
                    key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS vocab (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    word TEXT NOT NULL,
                    normalized TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'word',
                    translation TEXT NOT NULL DEFAULT '',
                    part_of_speech TEXT NOT NULL DEFAULT '',
                    phonetic TEXT NOT NULL DEFAULT '',
                    audio_url TEXT NOT NULL DEFAULT '',
                    context_en TEXT NOT NULL DEFAULT '',
                    context_fa TEXT NOT NULL DEFAULT '',
                    context_time TEXT NOT NULL DEFAULT '',
                    examples TEXT NOT NULL DEFAULT '[]',
                    source TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_vocab_unique
                    ON vocab(normalized, context_en, context_time);
                CREATE INDEX IF NOT EXISTS idx_vocab_created ON vocab(created_at);
                """
            )
            conn.commit()
        finally:
            conn.close()
        _initialized_paths.add(key)


def _connect() -> sqlite3.Connection:
    ensure_db()
    conn = sqlite3.connect(str(db_path()), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


# --------------------------------------------------------------------------- #
# Cache
# --------------------------------------------------------------------------- #

def cache_get(key: str) -> Any:
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute("SELECT payload FROM lookup_cache WHERE key = ?", (key,)).fetchone()
        finally:
            conn.close()
    if row is None:
        return None
    try:
        return json.loads(row["payload"])
    except (TypeError, ValueError):
        return None


def cache_set(key: str, payload: Any) -> None:
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO lookup_cache(key, payload, updated_at) VALUES(?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at",
                (key, json.dumps(payload, ensure_ascii=False), _now()),
            )
            conn.commit()
        finally:
            conn.close()


def cache_clear() -> int:
    with _DB_LOCK:
        conn = _connect()
        try:
            cur = conn.execute("DELETE FROM lookup_cache")
            conn.commit()
            return int(cur.rowcount or 0)
        finally:
            conn.close()


# --------------------------------------------------------------------------- #
# Free online dictionary + translator (no API keys, no LLMs)
# --------------------------------------------------------------------------- #

def _http_get(url: str, timeout: Optional[float] = None) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout or REQUEST_TIMEOUT) as resp:
        raw = resp.read(2 * 1024 * 1024)
        charset = resp.headers.get_content_charset() or "utf-8"
        return raw.decode(charset, "replace")


def _google_translate(text: str, timeout: float) -> Optional[str]:
    query = urllib.parse.quote(text, safe="")
    url = f"{GOOGLE_TRANSLATE_URL}?client=gtx&sl=en&tl=fa&dt=t&q={query}"
    data = json.loads(_http_get(url, timeout))
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        return None
    parts: list[str] = []
    for seg in data[0]:
        if isinstance(seg, list) and seg and isinstance(seg[0], str):
            parts.append(seg[0])
    out = "".join(parts).strip()
    return out or None


def _mymemory_translate(text: str, timeout: float) -> Optional[str]:
    query = urllib.parse.urlencode({"q": text, "langpair": "en|fa"})
    data = json.loads(_http_get(f"{MYMEMORY_URL}?{query}", timeout))
    if not isinstance(data, dict):
        return None
    status = str(data.get("responseStatus", "200"))
    if status not in ("200", "None"):
        return None
    rd = data.get("responseData") or {}
    out = html.unescape(str(rd.get("translatedText") or "")).strip()
    if not out or out.upper().startswith("MYMEMORY WARNING") or "QUOTA" in out.upper():
        return None
    return out


def translate_text(text: str, timeout: Optional[float] = None) -> tuple[Optional[str], Optional[str]]:
    """Translate English *text* to Persian. Returns ``(translation, provider)`` or ``(None, None)``."""
    text = normalize_space(text)
    if not text:
        return None, None
    t = float(timeout or REQUEST_TIMEOUT)
    for name, fn in (("google", _google_translate), ("mymemory", _mymemory_translate)):
        try:
            out = fn(text, t)
        except Exception:  # noqa: BLE001 - network errors are expected while offline
            out = None
        if out:
            return out, name
    return None, None


# --------------------------------------------------------------------------- #
# Pluggable local (offline) translator: HuggingFace seq2seq models
# --------------------------------------------------------------------------- #
#
# Switching engines later takes one line: set ACTIVE_LOCAL_ENGINE to another key below (or
# point the chosen entry's "model_id" at a different HuggingFace seq2seq checkpoint). The model
# is imported/loaded lazily on first use, moved to CUDA when enough free VRAM exists, otherwise
# kept on CPU. The online translator above and the dictionary API are untouched.

LOCAL_TRANSLATORS: dict[str, dict[str, Any]] = {
    "marian-en-fa": {
        "label": "Marian EN→FA",
        "model_id": "omid1989ahmadi/marian-en-fa",  # ~242 MB, fast on CPU too
        "family": "marian",
        "src_lang": "en",
        "tgt_lang": "fa",
        "max_input_tokens": 118,
        "max_new_tokens": 120,
        "num_beams": 4,
        "min_cuda_free_mb": 1200,
        "requirements": ("torch", "transformers", "sentencepiece"),
    },
    "nllb-200-distilled-600M": {
        "label": "NLLB-200 distilled 600M",
        "model_id": "facebook/nllb-200-distilled-600M",
        "family": "nllb",
        "src_lang": "eng_Latn",
        "tgt_lang": "pes_Arab",
        "max_input_tokens": 380,
        "max_new_tokens": 400,
        "num_beams": 4,
        "min_cuda_free_mb": 4500,
        "requirements": ("torch", "transformers", "sentencepiece", "tokenizers"),
    },
}
# One-line engine swap: change the key here (env override: TINYASR_LOCAL_TRANSLATOR), e.g.
#   ACTIVE_LOCAL_ENGINE = "nllb-200-distilled-600M"
ACTIVE_LOCAL_ENGINE = os.environ.get("TINYASR_LOCAL_TRANSLATOR", "marian-en-fa")
# Downloads the model once from HuggingFace on first use when allowed. Set
# TINYASR_LOCAL_TRANSLATOR_ALLOW_DOWNLOAD=0 (or HF_HUB_OFFLINE=1) for strict offline/cached-only.
LOCAL_DOWNLOAD_ALLOWED_DEFAULT = True

_LOCAL_LOCK = threading.RLock()
_LOCAL_INFER_LOCK = threading.Lock()
_LOCAL_STATE: dict[str, Any] = {
    "engine": None,
    "loaded": False,
    "tokenizer": None,
    "model": None,
    "device": None,
    "error_code": None,
    "error": "",
    "load_seconds": None,
}


class LocalTranslatorError(RuntimeError):
    """Structured failure for the local (offline) translation backend."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message or code


def normalize_translation_mode(value: Any) -> str:
    """Normalise a translation-mode value to ``"online"`` or ``"offline"``."""
    text = str(value or "").strip().lower()
    return "offline" if text in ("offline", "local") else "online"


def _local_download_allowed() -> bool:
    flag = os.environ.get("TINYASR_LOCAL_TRANSLATOR_ALLOW_DOWNLOAD")
    if flag is not None:
        return flag.strip().lower() not in ("0", "false", "no", "off")
    for var in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE"):
        if os.environ.get(var, "").strip().lower() in ("1", "true", "yes", "on"):
            return False
    return LOCAL_DOWNLOAD_ALLOWED_DEFAULT


def _local_engine(engine_key: Optional[str] = None) -> tuple[str, dict[str, Any]]:
    key = str(engine_key or ACTIVE_LOCAL_ENGINE or "marian-en-fa").strip()
    cfg = LOCAL_TRANSLATORS.get(key)
    if not isinstance(cfg, dict):
        raise LocalTranslatorError("local_engine_invalid", f"Unknown local translation engine: {key}")
    return key, cfg


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:  # noqa: BLE001 - broken/partial installs must not crash status checks
        return False


def _model_is_cached(model_id: str) -> bool:
    """Best-effort check whether the HuggingFace snapshot needed for *model_id* is cached locally."""
    try:
        from huggingface_hub import try_to_load_from_cache
    except Exception:  # noqa: BLE001
        return False
    try:
        for filename in ("config.json", "tokenizer_config.json"):
            path = try_to_load_from_cache(model_id, filename)
            if not isinstance(path, str) or not os.path.isfile(path):
                return False
        for weights_name in (
            "model.safetensors", "pytorch_model.bin",
            "model.safetensors.index.json", "pytorch_model.bin.index.json",
        ):
            weights = try_to_load_from_cache(model_id, weights_name)
            if isinstance(weights, str) and os.path.isfile(weights):
                return True
        return False
    except Exception:  # noqa: BLE001
        return False


def _choose_local_device(torch: Any, cfg: dict[str, Any]) -> str:
    """Use CUDA when available and enough free VRAM remains for the model; otherwise CPU."""
    forced = os.environ.get("TINYASR_LOCAL_TRANSLATOR_DEVICE", "").strip().lower()
    if forced == "cpu":
        return "cpu"
    try:
        if not torch.cuda.is_available():
            return "cpu"
    except Exception:  # noqa: BLE001
        return "cpu"
    if forced == "cuda":
        return "cuda"
    try:
        free_bytes, _total = torch.cuda.mem_get_info()
    except Exception:  # noqa: BLE001
        try:
            free_bytes = int(torch.cuda.get_device_properties(0).total_memory)
        except Exception:  # noqa: BLE001
            return "cpu"
    min_free = int(cfg.get("min_cuda_free_mb", 1200)) * 1024 * 1024
    return "cuda" if int(free_bytes) >= min_free else "cpu"


def _classify_local_load_error(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}".lower()
    markers = (
        "localentrynotfound", "not found in cache", "local_files_only", "offline mode",
        "couldn't connect", "connectionerror", "connection error", "max retries exceeded",
        "name or service not known", "getaddrinfo failed", "nodename nor servname",
        "temporary failure in name resolution", "timed out", "timeout", "huggingface.co",
        "proxyerror", "sslerror", "network is unreachable", "failed to establish a new connection",
    )
    if any(marker in text for marker in markers):
        return "local_model_not_downloaded"
    return "local_model_load_failed"


def _unload_local_model_locked() -> None:
    """Drop the loaded model so switching engines never keeps both in RAM/VRAM."""
    old_model = _LOCAL_STATE.get("model")
    had_model = old_model is not None or bool(_LOCAL_STATE.get("loaded"))
    _LOCAL_STATE.update(loaded=False, tokenizer=None, model=None, device=None)
    if not had_model:
        return
    del old_model
    gc.collect()
    torch_mod = sys.modules.get("torch")
    if torch_mod is not None:
        try:
            if torch_mod.cuda.is_available():
                torch_mod.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass


def _load_local_model(engine_key: Optional[str] = None) -> tuple[Any, Any, str, str]:
    """Lazily load the requested model (thread-safe). Returns ``(tokenizer, model, device, key)``.

    Only one local model is kept resident: switching engines unloads the previous model first.
    """
    key, cfg = _local_engine(engine_key)
    with _LOCAL_LOCK:
        if _LOCAL_STATE["loaded"] and _LOCAL_STATE["engine"] == key:
            return _LOCAL_STATE["tokenizer"], _LOCAL_STATE["model"], str(_LOCAL_STATE["device"]), key
        if _LOCAL_STATE["engine"] != key:
            # Unload the other engine before pulling this one into memory (important on 6 GB GPUs).
            _unload_local_model_locked()
            _LOCAL_STATE.update(engine=key, error_code=None, error="", load_seconds=None)
        else:
            _LOCAL_STATE.update(loaded=False, tokenizer=None, model=None, device=None, error_code=None, error="")
        model_id = str(cfg.get("model_id") or "")
        if not model_id:
            err = LocalTranslatorError("local_engine_invalid", f"Engine {key!r} has no model_id")
            _LOCAL_STATE.update(error_code=err.code, error=err.message, loaded=False, engine=key)
            raise err
        requirements = tuple(cfg.get("requirements") or ("torch", "transformers"))
        missing = [name for name in requirements if not _has_module(name)]
        if missing:
            detail = (
                "Missing optional Python packages for offline translation: "
                + ", ".join(missing)
                + ". Install with: python -m pip install torch transformers sentencepiece"
            )
            err = LocalTranslatorError("local_deps_missing", detail)
            _LOCAL_STATE.update(error_code=err.code, error=err.message, loaded=False, engine=key)
            raise err
        allow_download = _local_download_allowed()
        if not allow_download and not _model_is_cached(model_id):
            detail = f"Model {model_id} is not in the local HuggingFace cache and downloads are disabled."
            err = LocalTranslatorError("local_model_not_downloaded", detail)
            _LOCAL_STATE.update(error_code=err.code, error=err.message, loaded=False, engine=key)
            raise err
        t0 = time.perf_counter()
        try:
            import torch
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

            load_kwargs: dict[str, Any] = {}
            if not allow_download:
                load_kwargs["local_files_only"] = True
            family = str(cfg.get("family") or "marian").lower()
            tokenizer_kwargs = dict(load_kwargs)
            if family == "nllb":
                tokenizer_kwargs["src_lang"] = str(cfg.get("src_lang") or "eng_Latn")
            try:
                tokenizer = AutoTokenizer.from_pretrained(model_id, **tokenizer_kwargs)
            except TypeError:
                # Older tokenizer signatures may not accept src_lang in from_pretrained.
                tokenizer = AutoTokenizer.from_pretrained(model_id, **load_kwargs)
            if family == "nllb" and hasattr(tokenizer, "src_lang"):
                tokenizer.src_lang = str(cfg.get("src_lang") or "eng_Latn")
            model = AutoModelForSeq2SeqLM.from_pretrained(model_id, **load_kwargs)
            device = _choose_local_device(torch, cfg)
            try:
                model.to(device)
            except Exception:  # noqa: BLE001 - e.g. CUDA OOM: fall back to CPU
                if device == "cpu":
                    raise
                try:
                    torch.cuda.empty_cache()
                except Exception:  # noqa: BLE001
                    pass
                device = "cpu"
                model.to(device)
            model.eval()
        except LocalTranslatorError:
            raise
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI as a structured error
            code = _classify_local_load_error(exc)
            detail = f"{type(exc).__name__}: {exc}"
            if code == "local_model_not_downloaded":
                detail = (
                    f"Model {model_id} is not downloaded yet and could not be fetched from HuggingFace "
                    f"({type(exc).__name__}: {exc})"
                )
            err = LocalTranslatorError(code, detail[:1000])
            _LOCAL_STATE.update(
                engine=key, loaded=False, tokenizer=None, model=None, device=None,
                error_code=code, error=err.message,
            )
            raise err from exc
        _LOCAL_STATE.update(
            engine=key, loaded=True, tokenizer=tokenizer, model=model, device=device,
            error_code=None, error="", load_seconds=round(time.perf_counter() - t0, 2),
        )
        return tokenizer, model, device, key


def _local_engines_public() -> list[dict[str, Any]]:
    return [
        {
            "key": key,
            "label": cfg.get("label") or key,
            "model_id": cfg.get("model_id") or "",
            "family": cfg.get("family") or "seq2seq",
            "active": key == ACTIVE_LOCAL_ENGINE,
        }
        for key, cfg in LOCAL_TRANSLATORS.items()
    ]


def local_translator_status(engine_key: Optional[str] = None) -> dict[str, Any]:
    """Describe the offline translator without loading or downloading the model."""
    try:
        key, cfg = _local_engine(engine_key)
    except LocalTranslatorError as exc:
        return {
            "ok": False,
            "status": "error",
            "engine": str(engine_key or ACTIVE_LOCAL_ENGINE),
            "label": "",
            "model_id": "",
            "family": "",
            "mode": "offline",
            "requirements": [],
            "dependencies": {},
            "missing_dependencies": [],
            "deps_ok": False,
            "downloaded": False,
            "loaded": False,
            "device": None,
            "device_kind": None,
            "allow_download": _local_download_allowed(),
            "load_seconds": None,
            "error_code": exc.code,
            "error": exc.message,
            "engines": _local_engines_public(),
        }
    model_id = str(cfg.get("model_id") or "")
    requirements = list(cfg.get("requirements") or ("torch", "transformers"))
    deps = {name: _has_module(name) for name in requirements}
    missing = [name for name, ok in deps.items() if not ok]
    deps_ok = not missing
    downloaded = _model_is_cached(model_id) if model_id else False
    allow_download = _local_download_allowed()
    with _LOCAL_LOCK:
        same_engine = _LOCAL_STATE["engine"] == key
        loaded = bool(_LOCAL_STATE["loaded"] and same_engine)
        device = _LOCAL_STATE["device"] if loaded else None
        load_seconds = _LOCAL_STATE["load_seconds"] if loaded else None
        last_error_code = None if loaded or not same_engine else _LOCAL_STATE["error_code"]
        last_error = "" if loaded or not same_engine else str(_LOCAL_STATE["error"] or "")
    error_code: Optional[str] = None
    if loaded:
        status = "loaded"
    elif not deps_ok:
        status = "deps_missing"
        error_code = "local_deps_missing"
    elif last_error_code == "local_model_not_downloaded" and downloaded:
        # The weights arrived after the failed attempt; the next lookup will retry loading them.
        status = "ready"
    elif last_error_code:
        status = "not_downloaded" if last_error_code == "local_model_not_downloaded" else "error"
        error_code = last_error_code
    elif not downloaded and not allow_download:
        status = "not_downloaded"
        error_code = "local_model_not_downloaded"
    elif not downloaded:
        status = "not_downloaded"
    else:
        status = "ready"
    return {
        "ok": bool(deps_ok and not error_code),
        "status": status,
        "engine": key,
        "label": cfg.get("label") or key,
        "model_id": model_id,
        "family": cfg.get("family") or "seq2seq",
        "mode": "offline",
        "requirements": requirements,
        "dependencies": deps,
        "missing_dependencies": missing,
        "deps_ok": deps_ok,
        "downloaded": downloaded,
        "loaded": loaded,
        "device": device,
        "device_kind": ("gpu" if str(device).startswith("cuda") else "cpu") if device else None,
        "allow_download": allow_download,
        "load_seconds": load_seconds,
        "error_code": error_code,
        "error": last_error if error_code else "",
        "engines": _local_engines_public(),
    }


def _too_many_tokens(tokenizer: Any, text: str, max_tokens: int) -> bool:
    try:
        ids = tokenizer(text, add_special_tokens=False).get("input_ids") or []
        return len(ids) > max_tokens
    except Exception:  # noqa: BLE001 - fall back to a rough character heuristic
        return len(text) > max_tokens * 6


def _split_local_chunks(text: str, tokenizer: Any, max_tokens: int) -> list[str]:
    """Split long English text into model-sized chunks (sentence-aware, never exceeding max_tokens)."""
    text = normalize_space(text)
    if not text:
        return []
    if not _too_many_tokens(tokenizer, text, max_tokens):
        return [text]
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…۔؟])\s+", text) if s.strip()] or [text]
    chunks: list[str] = []
    current = ""

    def append_words(candidate: str) -> None:
        nonlocal current
        for word in candidate.split():
            trial = f"{current} {word}".strip()
            if not _too_many_tokens(tokenizer, trial, max_tokens):
                current = trial
                continue
            if current:
                chunks.append(current)
                current = ""
            if not _too_many_tokens(tokenizer, word, max_tokens):
                current = word
            else:
                piece = ""
                for ch in word:
                    if piece and _too_many_tokens(tokenizer, piece + ch, max_tokens):
                        chunks.append(piece)
                        piece = ch
                    else:
                        piece += ch
                current = piece

    for sentence in sentences:
        if _too_many_tokens(tokenizer, sentence, max_tokens):
            if current:
                chunks.append(current)
                current = ""
            append_words(sentence)
        else:
            trial = f"{current} {sentence}".strip()
            if current and _too_many_tokens(tokenizer, trial, max_tokens):
                chunks.append(current)
                current = sentence
            else:
                current = trial
    if current:
        chunks.append(current)
    return chunks or [text]


def translate_local(text: str, engine_key: Optional[str] = None) -> tuple[Optional[str], Optional[str]]:
    """Translate English -> Persian with the configured local HuggingFace model.

    Returns ``(translation, "local")`` and raises :class:`LocalTranslatorError` on load/inference
    failures. The model is loaded lazily and inference is serialised for thread safety.
    """
    text = normalize_space(text)
    if not text:
        return None, None
    tokenizer, model, device, key = _load_local_model(engine_key)
    _, cfg = _local_engine(key)
    max_input = int(cfg.get("max_input_tokens", 118))
    max_new = int(cfg.get("max_new_tokens", 120))
    num_beams = max(1, int(cfg.get("num_beams", 4)))
    family = str(cfg.get("family") or "marian").lower()
    try:
        import torch
    except Exception as exc:  # noqa: BLE001
        raise LocalTranslatorError("local_deps_missing", f"torch is not importable: {exc}") from exc
    outputs: list[str] = []
    with _LOCAL_INFER_LOCK:
        # Tokenizer calls stay inside the lock too (some tokenizers are not thread-safe).
        chunks = _split_local_chunks(text, tokenizer, max_input)
        for chunk in chunks:
            try:
                if family == "nllb" and hasattr(tokenizer, "src_lang"):
                    tokenizer.src_lang = str(cfg.get("src_lang") or "eng_Latn")
                encoded = tokenizer(chunk, return_tensors="pt", truncation=True, max_length=max_input)
                if hasattr(encoded, "to"):
                    encoded = encoded.to(device)
                gen_kwargs: dict[str, Any] = {"max_new_tokens": max_new, "num_beams": num_beams}
                if family == "nllb":
                    tgt_code = str(cfg.get("tgt_lang") or "pes_Arab")
                    forced = None
                    try:
                        forced = tokenizer.convert_tokens_to_ids(tgt_code)
                    except Exception:  # noqa: BLE001
                        forced = None
                    if (forced is None or forced == getattr(tokenizer, "unk_token_id", None)) and hasattr(tokenizer, "lang_code_to_id"):
                        forced = (getattr(tokenizer, "lang_code_to_id", {}) or {}).get(tgt_code)
                    if forced is None and hasattr(tokenizer, "convert_tokens_to_ids"):
                        forced = tokenizer.convert_tokens_to_ids(tgt_code)
                    if forced is not None:
                        gen_kwargs["forced_bos_token_id"] = int(forced)
                with torch.no_grad():
                    generated = model.generate(**encoded, **gen_kwargs)
                decoded = normalize_space(tokenizer.decode(generated[0], skip_special_tokens=True))
                if decoded:
                    outputs.append(decoded)
            except Exception as exc:  # noqa: BLE001
                detail = f"{type(exc).__name__}: {exc}"
                raise LocalTranslatorError("local_inference_failed", detail[:1000]) from exc
    translation = normalize_space(" ".join(outputs))
    return (translation or None), "local"


def _cache_namespace(mode: str = "online", engine_key: Optional[str] = None) -> str:
    """Cache namespace: ``online``, ``offline:marian-en-fa`` or ``offline:nllb-200-distilled-600M``."""
    if normalize_translation_mode(mode) == "offline":
        key = str(engine_key or ACTIVE_LOCAL_ENGINE or "marian-en-fa").strip()
        return f"offline:{key}"
    return "online"


def _tr_key(text: str, mode: str = "online", engine_key: Optional[str] = None) -> str:
    digest = hashlib.sha1(normalize_space(text).lower().encode("utf-8")).hexdigest()
    namespace = _cache_namespace(mode, engine_key)
    if namespace == "online":
        # Existing online key format is preserved so previously cached translations keep working.
        return "tr:" + digest
    return f"tr:{namespace}:{digest}"


def translate_cached(text: str) -> tuple[Optional[str], Optional[str]]:
    """Online translation with SQLite cache (original signature, used by online mode)."""
    norm = normalize_space(text)
    if not norm:
        return None, None
    key = _tr_key(norm)
    cached = cache_get(key)
    if isinstance(cached, dict) and cached.get("translation"):
        return cached["translation"], cached.get("source")
    translation, source = translate_text(norm)
    if translation:
        cache_set(key, {"translation": translation, "source": source, "text": norm[:500]})
    return translation, source


def translate_cached_mode(
    text: str,
    mode: str = "online",
    allow_online_fallback: bool = False,
    engine_key: Optional[str] = None,
) -> dict[str, Any]:
    """Translate *text* in the requested mode (online/offline) and cache successful results.

    Returns a dict with ``translation``, ``source``, ``engine``, ``error_code``, ``error_detail``,
    ``fallback`` and ``mode``. Never raises for model/network failures.
    """
    norm = normalize_space(text)
    result: dict[str, Any] = {
        "translation": None,
        "source": None,
        "engine": None,
        "error_code": None,
        "error_detail": "",
        "fallback": False,
        "mode": "offline" if normalize_translation_mode(mode) == "offline" else "online",
    }
    if not norm:
        return result
    if result["mode"] == "online":
        translation, source = translate_cached(norm)
        result.update(translation=translation, source=source)
        return result

    key = str(engine_key or ACTIVE_LOCAL_ENGINE or "marian-en-fa").strip()
    result["engine"] = key
    cache_key = _tr_key(norm, "offline", key)
    cached = cache_get(cache_key)
    if isinstance(cached, dict) and cached.get("translation"):
        result.update(translation=cached["translation"], source=cached.get("source") or "local")
        return result

    local_error: Optional[LocalTranslatorError] = None
    try:
        translation, source = translate_local(norm, key)
    except LocalTranslatorError as exc:
        local_error = exc
        translation, source = None, None
    except Exception as exc:  # noqa: BLE001 - a broken model must never crash a lookup
        local_error = LocalTranslatorError("local_inference_failed", f"{type(exc).__name__}: {exc}")
        translation, source = None, None
    if translation:
        result.update(translation=translation, source=source or "local")
        cache_set(cache_key, {
            "translation": translation,
            "source": result["source"],
            "text": norm[:500],
            "mode": "offline",
            "engine": key,
        })
        return result
    if local_error is None:
        local_error = LocalTranslatorError("local_inference_failed", "The model returned an empty translation.")
    result["error_code"] = local_error.code
    result["error_detail"] = local_error.message
    if allow_online_fallback:
        translation, source = translate_cached(norm)
        if translation:
            # Keep the local error code/detail so the UI can show an "offline failed, used online" note.
            result.update(translation=translation, source=source, fallback=True)
            return result
    return result


def _empty_dictionary(reason: str) -> dict[str, Any]:
    return {
        "found": False,
        "reason": reason,
        "phonetic": "",
        "audio": "",
        "part_of_speech": "",
        "entries": [],
        "examples": [],
    }


def _parse_dictionary(data: Any) -> dict[str, Any]:
    if not isinstance(data, list) or not data:
        return _empty_dictionary("not_found")
    phonetic = ""
    audio = ""
    entries: list[dict[str, Any]] = []
    examples: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if not phonetic and item.get("phonetic"):
            phonetic = normalize_space(item["phonetic"])
        for ph in item.get("phonetics") or []:
            if not isinstance(ph, dict):
                continue
            if not phonetic and ph.get("text"):
                phonetic = normalize_space(ph["text"])
            if not audio and ph.get("audio"):
                candidate = str(ph["audio"]).strip()
                if candidate.startswith("//"):
                    candidate = "https:" + candidate
                if candidate.startswith(("http://", "https://")):
                    audio = candidate
        for meaning in item.get("meanings") or []:
            if not isinstance(meaning, dict) or len(entries) >= 3:
                continue
            # dictionaryapi.dev uses camelCase ("partOfSpeech"); accept snake_case mirrors too.
            pos = normalize_space(meaning.get("partOfSpeech") or meaning.get("part_of_speech"))
            defs: list[dict[str, str]] = []
            for d in meaning.get("definitions") or []:
                if not isinstance(d, dict):
                    continue
                definition = normalize_space(d.get("definition"))
                if not definition:
                    continue
                example = normalize_space(d.get("example"))
                defs.append({"definition": definition, "example": example})
                if example and len(examples) < MAX_EXAMPLES and all(e["en"] != example for e in examples):
                    examples.append({"en": example, "fa": None})
                if len(defs) >= 2:
                    break
            if defs:
                entries.append({"part_of_speech": pos, "definitions": defs})
    if not entries and not phonetic and not audio:
        return _empty_dictionary("not_found")
    pos_list: list[str] = []
    for entry in entries:
        pos = entry.get("part_of_speech") or ""
        if pos and pos not in pos_list:
            pos_list.append(pos)
    return {
        "found": True,
        "reason": None,
        "phonetic": phonetic,
        "audio": audio,
        "part_of_speech": ", ".join(pos_list[:2]),
        "entries": entries,
        "examples": examples[:MAX_EXAMPLES],
    }


def dictionary_lookup(word: str) -> dict[str, Any]:
    """Look up a single English word; positive entries and 404s are cached, network errors are not."""
    word = normalize_key(word)
    if not word:
        return _empty_dictionary("not_found")
    key = "dict:" + word
    cached = cache_get(key)
    if isinstance(cached, dict) and isinstance(cached.get("found"), bool):
        return cached
    try:
        raw = _http_get(DICTIONARY_API + urllib.parse.quote(word, safe=""))
        parsed = _parse_dictionary(json.loads(raw))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            parsed = _empty_dictionary("not_found")
            cache_set(key, parsed)
            return parsed
        return _empty_dictionary("unavailable")
    except Exception:  # noqa: BLE001 - timeout / offline / invalid JSON
        return _empty_dictionary("unavailable")
    if parsed.get("found"):
        cache_set(key, parsed)
    return parsed


# --------------------------------------------------------------------------- #
# Vocabulary notebook (SQLite)
# --------------------------------------------------------------------------- #

def _row_to_entry(row: sqlite3.Row) -> dict[str, Any]:
    try:
        examples = json.loads(row["examples"] or "[]")
    except (TypeError, ValueError):
        examples = []
    if not isinstance(examples, list):
        examples = []
    return {
        "id": row["id"],
        "word": row["word"],
        "normalized": row["normalized"],
        "kind": row["kind"],
        "translation": row["translation"],
        "part_of_speech": row["part_of_speech"],
        "phonetic": row["phonetic"],
        "audio_url": row["audio_url"],
        "context_en": row["context_en"],
        "context_fa": row["context_fa"],
        "context_time": row["context_time"],
        "examples": examples,
        "source": row["source"],
        "created_at": row["created_at"],
    }


def vocab_exists(normalized: str, context_en: str = "", context_time: str = "") -> bool:
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT 1 FROM vocab WHERE normalized = ? AND context_en = ? AND context_time = ? LIMIT 1",
                (normalized, normalize_space(context_en), normalize_space(context_time)),
            ).fetchone()
            return row is not None
        finally:
            conn.close()


def save_vocab(data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Insert (or refresh) a vocabulary entry. Returns ``(entry, created)``."""
    word = normalize_space(data.get("word"))[:MAX_QUERY_LEN]
    normalized = normalize_key(word)
    if not normalized:
        raise ValueError("empty_word")
    kind = "word" if _WORD_RE.match(normalized) else "phrase"
    translation = normalize_space(data.get("translation"))
    part_of_speech = normalize_space(data.get("part_of_speech"))[:80]
    phonetic = normalize_space(data.get("phonetic"))[:80]
    audio_url = str(data.get("audio_url") or "").strip()[:600]
    context_en = normalize_space(data.get("context_en"))[:MAX_CONTEXT_LEN]
    context_fa = normalize_space(data.get("context_fa"))[:MAX_CONTEXT_LEN]
    context_time = normalize_space(data.get("context_time"))[:16]
    source = normalize_space(data.get("source"))[:300]
    examples: list[dict[str, str]] = []
    raw_examples = data.get("examples") or []
    if isinstance(raw_examples, list):
        for ex in raw_examples[:5]:
            if not isinstance(ex, dict):
                continue
            en = normalize_space(ex.get("en"))
            fa = normalize_space(ex.get("fa"))
            if en:
                examples.append({"en": en, "fa": fa})
    examples_json = json.dumps(examples, ensure_ascii=False)
    with _DB_LOCK:
        conn = _connect()
        try:
            existing = conn.execute(
                "SELECT * FROM vocab WHERE normalized = ? AND context_en = ? AND context_time = ?",
                (normalized, context_en, context_time),
            ).fetchone()
            if existing is not None:
                # Deduplicate on (word, context, time); refresh only fields that were supplied so a
                # minimal repeat lookup never wipes richer data (examples, phonetic, audio, ...).
                try:
                    old_examples = json.loads(existing["examples"] or "[]")
                except (TypeError, ValueError):
                    old_examples = []
                merged_examples = examples_json if examples else json.dumps(old_examples, ensure_ascii=False)
                conn.execute(
                    "UPDATE vocab SET kind = ?, translation = ?, part_of_speech = ?, phonetic = ?, "
                    "audio_url = ?, context_fa = ?, examples = ?, source = ? WHERE id = ?",
                    (
                        kind, translation or existing["translation"],
                        part_of_speech or existing["part_of_speech"],
                        phonetic or existing["phonetic"],
                        audio_url or existing["audio_url"],
                        context_fa or existing["context_fa"],
                        merged_examples,
                        source or existing["source"],
                        existing["id"],
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM vocab WHERE id = ?", (existing["id"],)).fetchone()
                return _row_to_entry(row), False
            cur = conn.execute(
                "INSERT INTO vocab(word, normalized, kind, translation, part_of_speech, phonetic, audio_url, "
                "context_en, context_fa, context_time, examples, source, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (word, normalized, kind, translation, part_of_speech, phonetic, audio_url, context_en, context_fa,
                 context_time, examples_json, source, _now()),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM vocab WHERE id = ?", (cur.lastrowid,)).fetchone()
            return _row_to_entry(row), True
        finally:
            conn.close()


def vocab_stats() -> dict[str, int]:
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS total, "
                "COALESCE(SUM(CASE WHEN kind = 'word' THEN 1 ELSE 0 END), 0) AS words, "
                "COALESCE(SUM(CASE WHEN kind = 'phrase' THEN 1 ELSE 0 END), 0) AS phrases FROM vocab"
            ).fetchone()
            return {"all": int(row["total"] or 0), "words": int(row["words"] or 0), "phrases": int(row["phrases"] or 0)}
        finally:
            conn.close()


def list_vocab(q: str = "", filter: str = "all", limit: int = 200, offset: int = 0) -> dict[str, Any]:
    limit = max(1, min(100000, int(limit or 200)))
    offset = max(0, int(offset or 0))
    where: list[str] = []
    params: list[Any] = []
    flt = (filter or "all").lower()
    if flt in ("words", "word"):
        where.append("kind = 'word'")
    elif flt in ("phrases", "phrase"):
        where.append("kind = 'phrase'")
    query = normalize_space(q)
    if query:
        like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append(
            "(word LIKE ? ESCAPE '\\' OR translation LIKE ? ESCAPE '\\' "
            "OR context_en LIKE ? ESCAPE '\\' OR context_fa LIKE ? ESCAPE '\\')"
        )
        params.extend([like, like, like, like])
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    with _DB_LOCK:
        conn = _connect()
        try:
            total = int(conn.execute(f"SELECT COUNT(*) AS c FROM vocab{clause}", params).fetchone()["c"])
            rows = conn.execute(
                f"SELECT * FROM vocab{clause} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()
        finally:
            conn.close()
    return {
        "items": [_row_to_entry(r) for r in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
        "stats": vocab_stats(),
    }


def delete_vocab(entry_id: int) -> bool:
    with _DB_LOCK:
        conn = _connect()
        try:
            cur = conn.execute("DELETE FROM vocab WHERE id = ?", (int(entry_id),))
            conn.commit()
            return bool(cur.rowcount)
        finally:
            conn.close()


def export_vocab(fmt: str = "csv") -> tuple[str, str, bytes]:
    """Build an export deck. Returns ``(filename, media_type, content_bytes)``."""
    fmt = (fmt or "csv").lower()
    items = list_vocab(q="", filter="all", limit=100000, offset=0)["items"]
    if fmt == "json":
        payload = {"app": "PGS-FrameTalk", "exported_at": _now(), "count": len(items), "items": items}
        return (
            "tinyasr_vocabulary.json",
            "application/json; charset=utf-8",
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
        )
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for it in items:
        examples = it.get("examples") or []
        writer.writerow(
            [
                it.get("word", ""),
                it.get("translation", ""),
                it.get("part_of_speech", ""),
                it.get("phonetic", ""),
                it.get("context_en", ""),
                it.get("context_fa", ""),
                it.get("context_time", ""),
                " | ".join(str(e.get("en") or "") for e in examples if isinstance(e, dict)),
                " | ".join(str(e.get("fa") or "") for e in examples if isinstance(e, dict)),
                it.get("audio_url", ""),
                it.get("source", ""),
                it.get("created_at", ""),
            ]
        )
    # UTF-8 BOM makes Excel/Anki detect the encoding while staying valid UTF-8.
    return "tinyasr_vocabulary.csv", "text/csv; charset=utf-8", ("\ufeff" + buf.getvalue()).encode("utf-8")


# --------------------------------------------------------------------------- #
# Combined lookup (dictionary + translations + movie context)
# --------------------------------------------------------------------------- #

def _lookup_key(norm: str, ctx: str, mode: str = "online", engine_key: Optional[str] = None) -> str:
    digest = hashlib.sha1(f"{norm}\n{normalize_key(ctx)}".encode("utf-8")).hexdigest()
    namespace = _cache_namespace(mode, engine_key)
    if namespace == "online":
        # Existing online key format is preserved so previously cached lookups still hit.
        return "lookup:" + digest
    # Separate namespace per engine so Online / Marian / NLLB never mix cached results.
    return f"lookup:{namespace}:{digest}"


def lookup(
    query: str,
    context: Optional[str] = None,
    context_time: Optional[str] = None,
    source: Optional[str] = None,
    translation_mode: str = "online",
    allow_online_fallback: bool = False,
    local_engine: Optional[str] = None,
) -> dict[str, Any]:
    """Look up a word/phrase. Never raises for network/model problems (only ValueError for bad input)."""
    q = normalize_space(query).strip(" \"'“”‘’")
    if not q:
        raise ValueError("empty_query")
    if len(q) > MAX_QUERY_LEN:
        raise ValueError("query_too_long")
    norm = normalize_key(q)
    if not norm:
        raise ValueError("empty_query")
    ctx = normalize_space(context)[:MAX_CONTEXT_LEN]
    ctime = normalize_space(context_time)[:16]
    is_word = bool(_WORD_RE.match(norm))
    mode = normalize_translation_mode(translation_mode)
    engine_key: Optional[str] = (
        str(local_engine or ACTIVE_LOCAL_ENGINE or "marian-en-fa").strip() if mode == "offline" else None
    )
    engine_label: Optional[str] = None
    if mode == "offline":
        try:
            _, _cfg = _local_engine(engine_key)
            engine_label = str(_cfg.get("label") or engine_key)
        except LocalTranslatorError:
            engine_label = engine_key
    whole_key = _lookup_key(norm, ctx, mode, engine_key)

    cached = cache_get(whole_key)
    if isinstance(cached, dict) and cached.get("query"):
        out = json.loads(json.dumps(cached))  # deep copy so callers can't mutate the cache
        out["cached"] = True
        out["saved"] = vocab_exists(norm, ctx, ctime)
        out["source"] = source or ""
        out.setdefault("translation_mode", mode)
        out.setdefault("translation_engine", engine_key if mode == "offline" else None)
        out.setdefault("translation_engine_label", engine_label if mode == "offline" else None)
        out.setdefault("translation_error", None)
        out.setdefault("translation_error_detail", None)
        out.setdefault("translation_fallback", False)
        if isinstance(out.get("context"), dict):
            out["context"]["timestamp"] = ctime
            out["context"].setdefault("translation_error", None)
            out["context"].setdefault("translation_fallback", False)
        return out

    allow_fallback = bool(allow_online_fallback)

    def _translate(text: str) -> dict[str, Any]:
        return translate_cached_mode(text, mode, allow_fallback, engine_key)

    same_ctx = bool(ctx) and normalize_key(ctx) == norm
    tr_res: dict[str, Any]
    ctx_res: Optional[dict[str, Any]]
    if is_word:
        with ThreadPoolExecutor(max_workers=3) as pool:
            fut_dict = pool.submit(dictionary_lookup, norm)
            fut_tr = pool.submit(_translate, q)
            fut_ctx = pool.submit(_translate, ctx) if (ctx and not same_ctx) else None
            dictionary = fut_dict.result()
            tr_res = fut_tr.result()
            if fut_ctx is not None:
                ctx_res = fut_ctx.result()
            elif same_ctx:
                ctx_res = dict(tr_res)
            else:
                ctx_res = None
    else:
        dictionary = _empty_dictionary("phrase")
        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_tr = pool.submit(_translate, q)
            fut_ctx = pool.submit(_translate, ctx) if (ctx and not same_ctx) else None
            tr_res = fut_tr.result()
            if fut_ctx is not None:
                ctx_res = fut_ctx.result()
            elif same_ctx:
                ctx_res = dict(tr_res)
            else:
                ctx_res = None

    translation = tr_res.get("translation")
    tr_source = tr_res.get("source")

    examples = dictionary.get("examples") or []
    example_results: list[dict[str, Any]] = []
    if examples:
        def _translate_example(ex: dict[str, Any]) -> dict[str, Any]:
            return _translate(str(ex.get("en") or ""))

        with ThreadPoolExecutor(max_workers=min(2, len(examples))) as pool:
            example_results = list(pool.map(_translate_example, examples[:MAX_EXAMPLES]))
        for ex_item, ex_res in zip(examples, example_results):
            ex_item["fa"] = ex_res.get("translation")
        dictionary["examples"] = examples[:MAX_EXAMPLES]

    all_results = [tr_res] + ([ctx_res] if ctx_res is not None else []) + example_results
    error_result = next((r for r in all_results if r.get("error_code")), None)
    error_code = error_result.get("error_code") if error_result else None
    error_detail = (error_result.get("error_detail") or None) if error_result else None
    any_fallback = any(bool(r.get("fallback")) for r in all_results)

    result: dict[str, Any] = {
        "query": q,
        "normalized": norm,
        "kind": "word" if is_word else "phrase",
        "translation": translation,
        "translation_source": tr_source,
        "translation_mode": mode,
        "translation_engine": engine_key if mode == "offline" else None,
        "translation_engine_label": engine_label if mode == "offline" else None,
        "translation_error": error_code,
        "translation_error_detail": error_detail,
        "translation_fallback": any_fallback,
        "dictionary": dictionary,
        "context": (
            {
                "text": ctx,
                "translation": ctx_res.get("translation") if ctx_res is not None else None,
                "translation_source": ctx_res.get("source") if ctx_res is not None else None,
                "translation_error": ctx_res.get("error_code") if ctx_res is not None else None,
                "translation_fallback": bool(ctx_res.get("fallback")) if ctx_res is not None else False,
                "timestamp": ctime,
            }
            if ctx
            else None
        ),
        "source": source or "",
        "created_at": _now(),
    }
    if mode == "online":
        # Preserve the original online behaviour: every completed lookup is cached.
        cache_set(whole_key, result)
    elif translation and not any_fallback and not any(r.get("error_code") for r in all_results):
        # Offline: only cache complete local successes so a later model download / retry works.
        cache_set(whole_key, result)
    out = json.loads(json.dumps(result))
    out["cached"] = False
    out["saved"] = vocab_exists(norm, ctx, ctime)
    return out


if __name__ == "__main__":  # tiny manual probe: python lookup_service.py hello
    import sys

    arg = " ".join(sys.argv[1:]) or "hello"
    print(json.dumps(lookup(arg, context="Hello and welcome to the show."), ensure_ascii=False, indent=2))
