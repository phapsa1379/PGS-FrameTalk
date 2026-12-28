#!/usr/bin/env python3
"""ctypes wrapper for the TinyASR C API (API version 10).

Covers both public headers shipped in ``tinyasr_repo/include``:

* ``tinyasr.h``  -- recognizer models, paragraph model, live sessions, file transcription.
* ``tinylid.h``  -- spoken language identification (used for ``--lang auto``).

The persistent objects (``Models``, ``LidModel``, ``FileTranscription``, ``Session``)
own a Rust allocation and must be released with ``close()`` (or a ``with`` block).
Returned JSON strings are copied into Python objects immediately, because the C API
only keeps them valid until the next call on the same object.

Threading: methods are not synchronized; use one object per thread (``Models`` is
read-only and can be shared once loaded, as documented in tinyasr.h).
"""

from __future__ import annotations

import ctypes
import json
import os
from array import array
from ctypes import (
    CDLL,
    CFUNCTYPE,
    POINTER,
    c_char,
    c_char_p,
    c_double,
    c_float,
    c_int,
    c_int32,
    c_int64,
    c_size_t,
    c_uint8,
    c_uint32,
    c_void_p,
    create_string_buffer,
)
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Sequence

__all__ = [
    "API_VERSION",
    "DEFAULT_BEAM",
    "SAMPLE_RATE",
    "FileTranscription",
    "LidModel",
    "Models",
    "Session",
    "TinyASR",
    "TinyAsrError",
    "resolve_library_path",
]

#: Audio sample rate expected by every tinyasr / tinylid entry point (mono float32 in [-1, 1]).
SAMPLE_RATE = 16000
#: Beam width used by tinyasr when the caller passes 0 (see tinyasr.h).
DEFAULT_BEAM = 4
#: C API / model-format version implemented by this wrapper (tinyasr_version()).
API_VERSION = 10

_ERR_LEN = 512
_LIB_NAMES = ("tinyasr.dll", "libtinyasr.so", "libtinyasr.dylib")

# Function pointer types from tinyasr.h / tinylid.h.
TASK_CB = CFUNCTYPE(None, c_void_p, c_size_t)
PARALLEL_FOR_CB = CFUNCTYPE(None, c_void_p, c_size_t, TASK_CB, c_void_p)
CLOCK_CB = CFUNCTYPE(c_double)

_ERR_PTR = POINTER(c_char)
_F32_PTR = POINTER(c_float)
_U8_PTR = POINTER(c_uint8)


class TinyAsrError(RuntimeError):
    """Raised when a TinyASR / TinyLID C function reports a failure."""


# --------------------------------------------------------------------------- #
# Library loading and C ABI bindings
# --------------------------------------------------------------------------- #

def resolve_library_path(lib_path: Optional[os.PathLike | str] = None) -> Path:
    """Locate the compiled tinyasr shared library.

    Search order: explicit *lib_path*, ``$TINYASR_LIB``, next to this module,
    ``tinyasr_repo/target/release``, ``tinyasr_repo/target/debug`` and the current
    working directory.
    """
    candidates: list[Path] = []
    if lib_path:
        candidates.append(Path(lib_path).expanduser())
    env_path = os.environ.get("TINYASR_LIB")
    if env_path:
        candidates.append(Path(env_path).expanduser())

    here = Path(__file__).resolve().parent
    cwd = Path.cwd()
    roots = (
        here,
        here / "tinyasr_repo" / "target" / "release",
        here / "tinyasr_repo" / "target" / "debug",
        cwd,
        cwd / "tinyasr_repo" / "target" / "release",
    )
    for root in roots:
        for name in _LIB_NAMES:
            candidates.append(root / name)

    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()

    tried = "\n  ".join(str(c) for c in candidates)
    raise FileNotFoundError(
        "tinyasr shared library not found. Build it with:\n"
        "  cd tinyasr_repo && cargo build --release --features c-api\n"
        "(Cargo.toml must list 'cdylib' in [lib] crate-type.)\n"
        f"Searched:\n  {tried}"
    )


def _u8_buf(data: bytes) -> Any:
    """Copy *data* into a ctypes uint8 array (None for empty input)."""
    if not data:
        return None
    return (c_uint8 * len(data)).from_buffer_copy(data)


def _f32_buf(samples: Iterable[float] | array | Sequence[float]) -> tuple[array, Any]:
    """Return (array('f'), ctypes float buffer sharing its memory)."""
    if isinstance(samples, array) and samples.typecode == "f":
        arr = samples
    else:
        arr = array("f", samples)
    if len(arr) == 0:
        return arr, None
    return arr, (c_float * len(arr)).from_buffer(arr)


def _fs_bytes(path: os.PathLike | str) -> bytes:
    """Filesystem path as UTF-8 bytes (tinyasr expects NUL-terminated UTF-8 paths)."""
    return os.fsencode(os.fspath(path))


def _new_err() -> Any:
    return create_string_buffer(_ERR_LEN)


def _err_text(buf: Any) -> str:
    return buf.value.decode("utf-8", "replace").strip()


def _decode(ptr: Optional[bytes]) -> Optional[str]:
    return None if ptr is None else ptr.decode("utf-8", "replace")


def _bind_library(lib: Any) -> None:
    """Declare exact argtypes/restype for every function in tinyasr.h and tinylid.h."""

    def sig(name: str, restype: Any, *argtypes: Any) -> None:
        fn = getattr(lib, name)
        fn.restype = restype
        fn.argtypes = list(argtypes)

    # ---- tinyasr.h -------------------------------------------------------- #
    sig("tinyasr_version", c_uint32)
    sig("tinyasr_load", c_void_p, _U8_PTR, c_size_t, _U8_PTR, c_size_t, _ERR_PTR, c_size_t)
    sig("tinyasr_load_file", c_void_p, c_char_p, c_char_p, _ERR_PTR, c_size_t)
    sig("tinyasr_set_para", c_int, c_void_p, _U8_PTR, c_size_t, _ERR_PTR, c_size_t)
    sig("tinyasr_set_para_file", c_int, c_void_p, c_char_p, _ERR_PTR, c_size_t)
    sig("tinyasr_free", None, c_void_p)
    sig("tinyasr_chunk_ms", c_uint32, c_void_p)
    sig("tinyasr_lang_count", c_uint32, c_void_p)
    sig("tinyasr_lang", c_char_p, c_void_p, c_uint32)
    sig("tinyasr_set_threads", None, c_void_p, c_uint32)
    # The parallel_for callback parameter is typed c_void_p so that both a CFUNCTYPE instance and
    # NULL (None) can be passed; a CFUNCTYPE argtype would reject None.
    sig("tinyasr_set_parallel_for", None, c_void_p, c_void_p, c_void_p, c_uint32)

    sig(
        "tinyasr_session_new",
        c_void_p,
        c_void_p,
        c_char_p,
        CLOCK_CB,
        c_uint32,
        c_int,
        _ERR_PTR,
        c_size_t,
    )
    sig("tinyasr_session_push", c_char_p, c_void_p, _F32_PTR, c_size_t)
    sig("tinyasr_session_finish", c_char_p, c_void_p)
    sig("tinyasr_session_lang", c_char_p, c_void_p)
    sig("tinyasr_session_set_context", None, c_void_p, c_char_p, c_char_p, c_char_p, c_float)
    sig("tinyasr_session_free", None, c_void_p)

    sig("tinyasr_file_new", c_void_p, c_void_p, c_char_p, c_uint32, _ERR_PTR, c_size_t)
    sig("tinyasr_file_set_context", None, c_void_p, c_char_p, c_char_p, c_char_p, c_float)
    sig("tinyasr_file_push", None, c_void_p, _F32_PTR, c_size_t)
    sig("tinyasr_file_finish", None, c_void_p)
    sig("tinyasr_file_lang", c_char_p, c_void_p)
    sig("tinyasr_file_next", c_char_p, c_void_p)
    sig("tinyasr_file_progress", c_float, c_void_p)
    sig("tinyasr_file_position", c_float, c_void_p)
    sig("tinyasr_file_free", None, c_void_p)

    # ---- tinylid.h -------------------------------------------------------- #
    sig("tinylid_load", c_void_p, _U8_PTR, c_size_t)
    sig("tinylid_free", None, c_void_p)
    sig("tinylid_num_languages", c_uint32, c_void_p)
    sig("tinylid_language", c_char_p, c_void_p, c_uint32)
    sig("tinylid_predict", c_int32, c_void_p, _F32_PTR, c_size_t, c_uint32, c_int32, _F32_PTR)
    sig("tinylid_set_threads", None, c_void_p, c_uint32)
    sig("tinylid_set_parallel_for", None, c_void_p, c_void_p, c_void_p, c_uint32)
    sig("tinylid_predict_parallel", c_int32, c_void_p, _F32_PTR, c_size_t, c_uint32, c_int32, _F32_PTR)
    sig("tinylid_detect", c_int32, c_void_p, _F32_PTR, c_size_t, c_char_p, _ERR_PTR, c_size_t, _F32_PTR)
    sig("tinylid_restrict", c_int32, c_void_p, _F32_PTR, c_char_p, _F32_PTR)
    sig("tinylid_set_vad", c_int32, c_void_p, _U8_PTR, c_size_t)
    sig("tinylid_speech", c_int64, c_void_p, _F32_PTR, c_size_t, _F32_PTR)
    sig("tinylid_log_mel", c_int32, c_void_p, _F32_PTR, c_size_t, c_uint32, _F32_PTR)


class TinyASR:
    """Loaded ``tinyasr`` shared library with typed ctypes bindings."""

    def __init__(self, lib_path: Optional[os.PathLike | str] = None) -> None:
        self.lib_path = resolve_library_path(lib_path)
        self._dll_dir_handle = None
        if os.name == "nt" and hasattr(os, "add_dll_directory"):
            try:
                self._dll_dir_handle = os.add_dll_directory(str(self.lib_path.parent))
            except OSError:
                pass
        try:
            self.lib = CDLL(str(self.lib_path))
        except OSError as exc:
            raise TinyAsrError(f"failed to load tinyasr library {self.lib_path}: {exc}") from exc
        try:
            _bind_library(self.lib)
        except AttributeError as exc:
            raise TinyAsrError(
                f"library {self.lib_path} is missing a C API symbol ({exc}). "
                "Rebuild tinyasr with --features c-api from tinyasr_repo."
            ) from exc

        version = int(self.lib.tinyasr_version())
        if version != API_VERSION:
            raise TinyAsrError(
                f"tinyasr library reports API version {version}, but this wrapper targets "
                f"version {API_VERSION}. Rebuild the library from the matching tinyasr_repo checkout."
            )
        self.version = version

    # -- model loading ------------------------------------------------------ #

    def load_models(
        self,
        asr_path: os.PathLike | str,
        vad_path: os.PathLike | str,
        para_path: Optional[os.PathLike | str] = None,
        threads: int = 0,
    ) -> "Models":
        """Load recognizer + Silero VAD (+ optional tinypar) from uncompressed files."""
        err = _new_err()
        ptr = self.lib.tinyasr_load_file(
            _fs_bytes(asr_path), _fs_bytes(vad_path), err, _ERR_LEN
        )
        if not ptr:
            raise TinyAsrError(f"tinyasr_load_file failed: {_err_text(err) or 'unknown error'}")
        models = Models(self, ptr)
        try:
            if para_path is not None:
                models.set_para_file(para_path)
            if threads and threads > 1:
                models.set_threads(threads)
        except Exception:
            models.free()
            raise
        return models

    def load_models_bytes(
        self,
        asr_bytes: bytes,
        vad_bytes: bytes,
        para_bytes: Optional[bytes] = None,
        threads: int = 0,
    ) -> "Models":
        """Load models from in-memory copies (uncompressed .tzf and .onnx data)."""
        if not asr_bytes or not vad_bytes:
            raise ValueError("asr_bytes and vad_bytes must be non-empty")
        asr_buf = _u8_buf(asr_bytes)
        vad_buf = _u8_buf(vad_bytes)
        err = _new_err()
        ptr = self.lib.tinyasr_load(
            asr_buf, len(asr_bytes), vad_buf, len(vad_bytes), err, _ERR_LEN
        )
        if not ptr:
            raise TinyAsrError(f"tinyasr_load failed: {_err_text(err) or 'unknown error'}")
        models = Models(self, ptr)
        try:
            if para_bytes:
                models.set_para(para_bytes)
            if threads and threads > 1:
                models.set_threads(threads)
        except Exception:
            models.free()
            raise
        return models

    def load_lid(
        self,
        lid_path: os.PathLike | str,
        vad_path: Optional[os.PathLike | str] = None,
        threads: int = 0,
    ) -> "LidModel":
        """Load tinylid.bin; when *vad_path* is given, attach Silero VAD for speech-only detection."""
        data = Path(lid_path).read_bytes()
        buf = _u8_buf(data)
        if buf is None:
            raise TinyAsrError(f"tinylid model file is empty: {lid_path}")
        ptr = self.lib.tinylid_load(buf, len(data))
        if not ptr:
            raise TinyAsrError(f"tinylid_load failed: {lid_path} is not a valid tinylid model")
        lid = LidModel(self, ptr)
        try:
            if vad_path is not None:
                lid.set_vad(Path(vad_path).read_bytes())
            if threads and threads > 1:
                lid.set_threads(threads)
        except Exception:
            lid.free()
            raise
        return lid


# --------------------------------------------------------------------------- #
# Recognizer models
# --------------------------------------------------------------------------- #

class Models:
    """Opaque ``tinyasr_models *`` handle (recognizer + VAD + optional tinypar)."""

    def __init__(self, tiny: TinyASR, ptr: int) -> None:
        self._tiny = tiny
        self._lib = tiny.lib
        self._ptr: Optional[int] = ptr

    @property
    def ptr(self) -> int:
        if not self._ptr:
            raise TinyAsrError("tinyasr models object has already been freed")
        return self._ptr

    @property
    def freed(self) -> bool:
        return not self._ptr

    def free(self) -> None:
        if self._ptr:
            self._lib.tinyasr_free(self._ptr)
            self._ptr = None

    close = free

    def __enter__(self) -> "Models":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.free()

    def __del__(self) -> None:  # pragma: no cover - best effort finalizer
        try:
            self.free()
        except Exception:
            pass

    # -- metadata ----------------------------------------------------------- #

    def languages(self) -> list[str]:
        """Language codes named by the model file (e.g. ``['en', 'fa']``)."""
        count = int(self._lib.tinyasr_lang_count(self.ptr))
        out: list[str] = []
        for i in range(count):
            code = _decode(self._lib.tinyasr_lang(self.ptr, i))
            if code is not None:
                out.append(code)
        return out

    def chunk_ms(self) -> int:
        return int(self._lib.tinyasr_chunk_ms(self.ptr))

    # -- configuration (call while no session/file of this object is running) #

    def set_threads(self, threads: int) -> None:
        self._lib.tinyasr_set_threads(self.ptr, int(threads))

    def set_para(self, para_bytes: bytes) -> None:
        """Attach a paragraph/line-break model from memory (uncompressed .tpar)."""
        err = _new_err()
        buf = _u8_buf(para_bytes)
        ok = self._lib.tinyasr_set_para(self.ptr, buf, len(para_bytes), err, _ERR_LEN)
        if ok != 1:
            raise TinyAsrError(f"tinyasr_set_para failed: {_err_text(err) or 'unknown error'}")

    def set_para_file(self, para_path: os.PathLike | str) -> None:
        """Attach a paragraph/line-break model from a ``.tpar`` file path."""
        err = _new_err()
        ok = self._lib.tinyasr_set_para_file(self.ptr, _fs_bytes(para_path), err, _ERR_LEN)
        if ok != 1:
            raise TinyAsrError(f"tinyasr_set_para_file failed: {_err_text(err) or 'unknown error'}")

    # -- factories ---------------------------------------------------------- #

    def new_file(self, lang: str, beam: int = DEFAULT_BEAM) -> "FileTranscription":
        """Create a full-context file transcription in exactly one language."""
        return FileTranscription(self, lang, beam)

    def new_session(
        self,
        lang: str,
        beam: int = DEFAULT_BEAM,
        low_cpu: bool = False,
        clock: Optional[Callable[[], float]] = None,
    ) -> "Session":
        """Create a live streaming session in exactly one language."""
        return Session(self, lang, beam=beam, low_cpu=low_cpu, clock=clock)

    def transcribe(
        self,
        lang: str,
        chunks: Iterable[Iterable[float] | array],
        beam: int = DEFAULT_BEAM,
        on_piece: Optional[Callable[[list[dict[str, Any]]], None]] = None,
        on_progress: Optional[Callable[[float, float], None]] = None,
    ) -> list[dict[str, Any]]:
        """Feed float32 chunks (16 kHz mono) and return every word from every piece."""
        file_tr = self.new_file(lang, beam)
        words: list[dict[str, Any]] = []
        try:
            for chunk in chunks:
                if len(chunk) == 0:  # type: ignore[arg-type]
                    continue
                file_tr.push(chunk)
                while True:
                    piece = file_tr.next()
                    if piece is None:
                        break
                    if piece:
                        words.extend(piece)
                        if on_piece is not None:
                            on_piece(piece)
                if on_progress is not None:
                    on_progress(file_tr.progress, file_tr.position)
            file_tr.finish()
            while True:
                piece = file_tr.next()
                if piece is None:
                    break
                if piece:
                    words.extend(piece)
                    if on_piece is not None:
                        on_piece(piece)
            if on_progress is not None:
                on_progress(1.0, file_tr.position)
        finally:
            file_tr.free()
        return words


class FileTranscription:
    """Opaque ``tinyasr_file *``: full-context second-pass transcription of a recording."""

    def __init__(self, models: Models, lang: str, beam: int = DEFAULT_BEAM) -> None:
        self._lib = models._lib
        self._models = models  # keep the models object alive for the file's lifetime
        self._ptr: Optional[int] = None
        err = _new_err()
        ptr = self._lib.tinyasr_file_new(
            models.ptr, lang.encode("utf-8"), int(beam), err, _ERR_LEN
        )
        if not ptr:
            raise TinyAsrError(
                f"tinyasr_file_new(lang={lang!r}) failed: {_err_text(err) or 'unknown error'}"
            )
        self._ptr = ptr

    @property
    def ptr(self) -> int:
        if not self._ptr:
            raise TinyAsrError("file transcription object has already been freed")
        return self._ptr

    def free(self) -> None:
        if self._ptr:
            self._lib.tinyasr_file_free(self._ptr)
            self._ptr = None

    close = free

    def __enter__(self) -> "FileTranscription":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.free()

    def __del__(self) -> None:  # pragma: no cover
        try:
            self.free()
        except Exception:
            pass

    @property
    def lang(self) -> Optional[str]:
        """The model's own code for the transcription's language."""
        return _decode(self._lib.tinyasr_file_lang(self.ptr))

    @property
    def progress(self) -> float:
        return float(self._lib.tinyasr_file_progress(self.ptr))

    @property
    def position(self) -> float:
        """Decoded position in seconds."""
        return float(self._lib.tinyasr_file_position(self.ptr))

    def set_context(
        self,
        title: Optional[str] = None,
        description: Optional[str] = None,
        caption: Optional[str] = None,
        score: float = 0.0,
    ) -> None:
        self._lib.tinyasr_file_set_context(
            self.ptr,
            None if title is None else title.encode("utf-8"),
            None if description is None else description.encode("utf-8"),
            None if caption is None else caption.encode("utf-8"),
            float(score),
        )

    def push(self, samples: Iterable[float] | array) -> None:
        """Append mono float32 samples at 16 kHz."""
        arr, buf = _f32_buf(samples)
        self._lib.tinyasr_file_push(self.ptr, buf, len(arr))

    def finish(self) -> None:
        """Signal end of audio so remaining pieces can be drained with ``next()``."""
        self._lib.tinyasr_file_finish(self.ptr)

    def next(self) -> Optional[list[dict[str, Any]]]:
        """Next ready piece (list of word dicts), or ``None`` when none is ready / all emitted."""
        raw = self._lib.tinyasr_file_next(self.ptr)
        if raw is None:
            return None
        return json.loads(raw.decode("utf-8"))


# --------------------------------------------------------------------------- #
# Spoken language identification (tinylid)
# --------------------------------------------------------------------------- #

class LidModel:
    """Opaque ``TinylidModel *`` from tinylid.h."""

    def __init__(self, tiny: TinyASR, ptr: int) -> None:
        self._tiny = tiny
        self._lib = tiny.lib
        self._ptr: Optional[int] = ptr

    @property
    def ptr(self) -> int:
        if not self._ptr:
            raise TinyAsrError("tinylid model has already been freed")
        return self._ptr

    def free(self) -> None:
        if self._ptr:
            self._lib.tinylid_free(self._ptr)
            self._ptr = None

    close = free

    def __enter__(self) -> "LidModel":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.free()

    def __del__(self) -> None:  # pragma: no cover
        try:
            self.free()
        except Exception:
            pass

    def num_languages(self) -> int:
        return int(self._lib.tinylid_num_languages(self.ptr))

    def languages(self) -> list[str]:
        count = self.num_languages()
        out: list[str] = []
        for i in range(count):
            code = _decode(self._lib.tinylid_language(self.ptr, i))
            if code is not None:
                out.append(code)
        return out

    def set_threads(self, threads: int) -> None:
        self._lib.tinylid_set_threads(self.ptr, int(threads))

    def set_vad(self, vad_bytes: bytes) -> None:
        """Attach Silero VAD (same ONNX bytes as tinyasr) so detect()/speech() ignore non-speech."""
        buf = _u8_buf(vad_bytes)
        if buf is None:
            raise TinyAsrError("tinylid_set_vad: empty VAD data")
        rc = self._lib.tinylid_set_vad(self.ptr, buf, len(vad_bytes))
        if rc != 0:
            raise TinyAsrError("tinylid_set_vad failed: data is not a Silero VAD ONNX model")

    def predict(
        self, samples: Iterable[float] | array, sample_rate: int = SAMPLE_RATE, exact: bool = True
    ) -> dict[str, float]:
        """Language probabilities for mono float audio (uses at most the first 30 s)."""
        return self._predict(samples, sample_rate, exact, parallel=False)

    def predict_parallel(
        self, samples: Iterable[float] | array, sample_rate: int = SAMPLE_RATE, exact: bool = True
    ) -> dict[str, float]:
        return self._predict(samples, sample_rate, exact, parallel=True)

    def _predict(
        self, samples: Iterable[float] | array, sample_rate: int, exact: bool, parallel: bool
    ) -> dict[str, float]:
        arr, buf = _f32_buf(samples)
        count = self.num_languages()
        probs = (c_float * count)()
        fn = self._lib.tinylid_predict_parallel if parallel else self._lib.tinylid_predict
        rc = fn(self.ptr, buf, len(arr), int(sample_rate), 1 if exact else 0, probs)
        if rc != 0:
            raise TinyAsrError("tinylid_predict failed (invalid arguments or sample rate)")
        codes = self.languages()
        return {code: float(probs[i]) for i, code in enumerate(codes)}

    def detect(
        self, samples: Iterable[float] | array, candidates: Optional[Sequence[str] | str] = None
    ) -> Optional[tuple[str, float]]:
        """Pick the most likely language among *candidates* (None = every tinylid language).

        Returns ``(lang_code, probability)`` or ``None`` when there is no speech / none of the
        candidates is known. Expects 16 kHz mono float audio; only the first 30 s are used.
        """
        arr, buf = _f32_buf(samples)
        if candidates is None:
            cand_bytes = None
        elif isinstance(candidates, str):
            cand_bytes = candidates.encode("utf-8")
        else:
            cand_bytes = ",".join(candidates).encode("utf-8")
        lang_out = create_string_buffer(64)
        prob_out = c_float(0.0)
        rc = self._lib.tinylid_detect(
            self.ptr, buf, len(arr), cand_bytes, lang_out, len(lang_out), ctypes.byref(prob_out)
        )
        if rc == 1:
            return lang_out.value.decode("utf-8"), float(prob_out.value)
        if rc == 0:
            return None
        raise TinyAsrError("tinylid_detect failed (invalid arguments)")

    def restrict(self, probs: Sequence[float], langs: Sequence[str] | str) -> list[float]:
        """Restrict full probability vector to a comma-separated candidate list."""
        arr, buf = _f32_buf(probs)
        count = self.num_languages()
        if len(arr) != count:
            raise ValueError(f"expected {count} probabilities, got {len(arr)}")
        out = (c_float * count)()
        lang_bytes = (
            langs.encode("utf-8") if isinstance(langs, str) else ",".join(langs).encode("utf-8")
        )
        rc = self._lib.tinylid_restrict(self.ptr, buf, lang_bytes, out)
        if rc != 0:
            raise TinyAsrError("tinylid_restrict failed (invalid arguments)")
        return [float(out[i]) for i in range(count)]

    def speech(self, samples: Iterable[float] | array) -> array:
        """Keep only VAD-detected speech from 16 kHz mono float audio (returns array('f'))."""
        arr, buf = _f32_buf(samples)
        out = (c_float * len(arr))()
        count = int(self._lib.tinylid_speech(self.ptr, buf, len(arr), out))
        if count < 0:
            raise TinyAsrError("tinylid_speech failed (was a VAD model attached with set_vad?)")
        return array("f", out[:count])

    def log_mel(
        self, samples: Iterable[float] | array, sample_rate: int = SAMPLE_RATE
    ) -> array:
        """Whisper/Ear log-mel input of the first 30 s: 80 * 3000 floats (mel-major)."""
        arr, buf = _f32_buf(samples)
        out = (c_float * (80 * 3000))()
        rc = self._lib.tinylid_log_mel(self.ptr, buf, len(arr), int(sample_rate), out)
        if rc != 0:
            raise TinyAsrError("tinylid_log_mel failed (invalid arguments or sample rate)")
        return array("f", out)


# --------------------------------------------------------------------------- #
# Live streaming session
# --------------------------------------------------------------------------- #

class Session:
    """Opaque ``tinyasr_session *``: live streaming with pause / end-of-turn handling."""

    def __init__(
        self,
        models: Models,
        lang: str,
        beam: int = DEFAULT_BEAM,
        low_cpu: bool = False,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self._lib = models._lib
        self._models = models
        self._ptr: Optional[int] = None
        self._clock = CLOCK_CB(clock) if clock is not None else None
        # A CFUNCTYPE argtype rejects None, so pass a typed NULL function pointer when no clock is given.
        clock_arg = self._clock if self._clock is not None else ctypes.cast(None, CLOCK_CB)
        err = _new_err()
        ptr = self._lib.tinyasr_session_new(
            models.ptr,
            lang.encode("utf-8"),
            clock_arg,
            int(beam),
            1 if low_cpu else 0,
            err,
            _ERR_LEN,
        )
        if not ptr:
            raise TinyAsrError(
                f"tinyasr_session_new(lang={lang!r}) failed: {_err_text(err) or 'unknown error'}"
            )
        self._ptr = ptr

    @property
    def ptr(self) -> int:
        if not self._ptr:
            raise TinyAsrError("session object has already been freed")
        return self._ptr

    def free(self) -> None:
        if self._ptr:
            self._lib.tinyasr_session_free(self._ptr)
            self._ptr = None

    close = free

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.free()

    def __del__(self) -> None:  # pragma: no cover
        try:
            self.free()
        except Exception:
            pass

    @property
    def lang(self) -> Optional[str]:
        return _decode(self._lib.tinyasr_session_lang(self.ptr))

    def set_context(
        self,
        title: Optional[str] = None,
        description: Optional[str] = None,
        caption: Optional[str] = None,
        score: float = 0.0,
    ) -> None:
        self._lib.tinyasr_session_set_context(
            self.ptr,
            None if title is None else title.encode("utf-8"),
            None if description is None else description.encode("utf-8"),
            None if caption is None else caption.encode("utf-8"),
            float(score),
        )

    def push(self, samples: Iterable[float] | array) -> list[dict[str, Any]]:
        """Feed audio; returns the JSON events as Python objects."""
        arr, buf = _f32_buf(samples)
        raw = self._lib.tinyasr_session_push(self.ptr, buf, len(arr))
        return [] if raw is None else json.loads(raw.decode("utf-8"))

    def finish(self) -> list[dict[str, Any]]:
        """End of audio; returns every remaining final event."""
        raw = self._lib.tinyasr_session_finish(self.ptr)
        return [] if raw is None else json.loads(raw.decode("utf-8"))
