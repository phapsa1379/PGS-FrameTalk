#!/usr/bin/env python3
"""End-to-end verification for the PGS-FrameTalk learning & playback upgrade (v1.1).

Covers, with no external network access (a local mock server stands in for the free Dictionary
API / Google Translate / MyMemory and serves Range-capable fixture media):

  1. Local temp storage: default root is ``<project>/tmp`` (never %TEMP%), stale workspaces are
     wiped on startup, GET /api/temp-status + POST /api/temp-clean work, a previous media file's
     temp folder is removed on replace/delete/purge, job scratch folders are removed when a job
     finishes, live WAVs are released when a WebSocket session closes and graceful shutdown
     (lifespan + atexit) removes the run workspace.
  2. Direct media URLs: YouTube/Aparat/streaming pages and non-direct links are rejected with
     specific error codes; direct URLs are accepted without copying the video to disk, play in
     place (307 redirect), stream through ffmpeg into a 16 kHz WAV fallback, and work in Batch
     and Live (English + Persian `language` fields) modes.
  3. POST /api/lookup: Dictionary API parsing, Persian translations (Google with MyMemory
     fallback), SQLite caching (whole lookup + per-word dictionary/translation layers), graceful
     degradation when offline, input validation.
  4. Vocabulary notebook: POST/GET/DELETE /api/vocab, search + filters, duplicate handling,
     CSV export (UTF-8 BOM, Anki-friendly header) and JSON export, persistence in vocab.db.
  5. Static UI wiring: fullscreen button lives inside the player wrapper, requestFullscreen is
     called on the wrapper (never the bare <video>), CSS fullscreen/overlay rules exist,
     dynamic RTL/LTR helpers, tokenizer + lookup popover + jump-to-latest + shortcuts, and EN/FA
     i18n key parity.

The existing ``smoke_test.py`` and ``verify_ui.py`` remain untouched and are run separately.
Run:  python verify_upgrade.py
"""

from __future__ import annotations

import csv
import io
import json
import mimetypes
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Optional

BASE_DIR = Path(__file__).resolve().parent
FIXTURES = BASE_DIR / "tests" / "fixtures"
STATIC_DIR = BASE_DIR / "static"
OUT_DIR_REL = "output/_verify_upgrade"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class HttpResult:
    def __init__(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.status = status
        self.headers = {k.lower(): v for k, v in headers.items()}
        self.body = body

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", "replace")


def http(
    method: str,
    url: str,
    body: Optional[bytes] = None,
    headers: Optional[dict[str, str]] = None,
    timeout: float = 120.0,
) -> HttpResult:
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return HttpResult(resp.status, dict(resp.headers), resp.read())
    except urllib.error.HTTPError as exc:
        return HttpResult(exc.code, dict(exc.headers), exc.read())


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def http_no_redirect(url: str, timeout: float = 30.0) -> HttpResult:
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(url, timeout=timeout) as resp:
            return HttpResult(resp.status, dict(resp.headers), resp.read())
    except urllib.error.HTTPError as exc:
        return HttpResult(exc.code, dict(exc.headers), exc.read())


# --------------------------------------------------------------------------- #
# Mock upstream: dictionary + translators + Range-capable media server
# --------------------------------------------------------------------------- #

HELLO_DICT = [
    {
        "word": "hello",
        "phonetic": "/həˈləʊ/",
        "phonetics": [{"text": "/həˈləʊ/", "audio": "https://example.invalid/hello.mp3"}],
        "meanings": [
            {
                "partOfSpeech": "noun",
                "definitions": [
                    {"definition": "A greeting said when meeting someone.", "example": "Hello, everyone."},
                    {"definition": "An utterance of hello.", "example": "She gave him a cheerful hello."},
                ],
            },
            {"partOfSpeech": "verb", "definitions": [{"definition": "To greet with hello.", "example": ""}]},
            {"partOfSpeech": "interjection", "definitions": [{"definition": "A greeting.", "example": "Hello there!"}]},
        ],
    }
]


class MockState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.counts = {"dict": 0, "gt": 0, "mm": 0}
        self.fail_google = False
        self.fail_mymemory = False
        self.fail_dict = False

    def bump(self, key: str) -> None:
        with self.lock:
            self.counts[key] += 1

    def reset_counts(self) -> None:
        with self.lock:
            for key in self.counts:
                self.counts[key] = 0

    def snapshot(self) -> dict[str, int]:
        with self.lock:
            return dict(self.counts)


class MockHandler(BaseHTTPRequestHandler):
    server_version = "TinyASRMock/1.0"

    def log_message(self, *args: Any) -> None:  # noqa: D401 - silence request logs
        return

    def _send(self, code: int, body: bytes = b"", ctype: str = "application/json; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD" and body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_GET(self) -> None:  # noqa: N802
        state: MockState = self.server.mock_state  # type: ignore[attr-defined]
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if parsed.path.startswith("/dict/"):
            state.bump("dict")
            word = urllib.parse.unquote(parsed.path[len("/dict/"):]).lower()
            if state.fail_dict:
                return self._send(503, b'{"error":"dictionary down"}')
            if word == "hello":
                return self._send(200, json.dumps(HELLO_DICT, ensure_ascii=False).encode("utf-8"))
            if word == "errorword":
                return self._send(500, b'{"error":"boom"}')
            return self._send(404, b'{"title":"No Definitions Found"}')
        if parsed.path == "/gt":
            state.bump("gt")
            if state.fail_google:
                return self._send(503, b"google down")
            q = (qs.get("q") or [""])[0]
            payload = [[[f"ترجمه‌گوگل‑{q}", q, None, None, 1]], None, "en"]
            return self._send(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        if parsed.path == "/mm":
            state.bump("mm")
            if state.fail_mymemory:
                return self._send(503, b"mymemory down")
            q = (qs.get("q") or [""])[0]
            payload = {"responseData": {"translatedText": f"ترجمه‌مای‌مموری‑{q}"}, "responseStatus": 200}
            return self._send(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        if parsed.path.startswith("/media/"):
            name = urllib.parse.unquote(parsed.path[len("/media/"):])
            if not name or "/" in name or "\\" in name or name.startswith("."):
                return self._send(404, b"not found", "text/plain")
            path = FIXTURES / name
            if not path.is_file():
                return self._send(404, b"not found", "text/plain")
            size = path.stat().st_size
            ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
            rng = self.headers.get("Range")
            start, end, code = 0, size - 1, 200
            if rng and rng.startswith("bytes="):
                m = re.match(r"bytes=(\d*)-(\d*)", rng)
                if m and (m.group(1) or m.group(2)):
                    if m.group(1) == "":
                        start = max(0, size - int(m.group(2)))
                    else:
                        start = int(m.group(1))
                        end = min(size - 1, int(m.group(2))) if m.group(2) else size - 1
                    if start >= size or end < start:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.end_headers()
                        return
                    code = 206
            length = max(0, end - start + 1)
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            with open(path, "rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(256 * 1024, remaining))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        break
                    remaining -= len(chunk)
            return
        self._send(404, b"not found", "text/plain")


# --------------------------------------------------------------------------- #
# HTML ancestry helper (checks that the fullscreen button lives in the player wrapper)
# --------------------------------------------------------------------------- #

VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class AncestorParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, dict[str, str]]] = []
        self.ancestors: dict[str, list[tuple[str, dict[str, str]]]] = {}
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attr_map = {k: (v or "") for k, v in attrs}
        for ident in (attr_map.get("id") or "").split():
            self.ids.add(ident)
            self.ancestors[ident] = list(self.stack)
        if tag not in VOID_TAGS:
            self.stack.append((tag, attr_map))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attr_map = {k: (v or "") for k, v in attrs}
        for ident in (attr_map.get("id") or "").split():
            self.ids.add(ident)
            self.ancestors[ident] = list(self.stack)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break


def parse_i18n_keys(text: str) -> tuple[set[str], set[str]]:
    en_start = text.index("const en = {")
    fa_start = text.index("const fa = {")
    en_block = text[en_start:fa_start]
    fa_block = text[fa_start:]
    key_re = re.compile(r"^\s*'([^']+)':", re.M)
    return set(key_re.findall(en_block)), set(key_re.findall(fa_block))


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass

    passed = 0
    failed: list[str] = []

    def check(name: str, cond: bool, detail: str = "") -> bool:
        nonlocal passed
        if cond:
            passed += 1
            print(f"[PASS] {name}" + (f"  ({detail})" if detail else ""))
        else:
            failed.append(name)
            print(f"[FAIL] {name}" + (f"  ({detail})" if detail else ""))
        return bool(cond)

    tmp_root = BASE_DIR / "tmp"
    test_dir = Path(tempfile.mkdtemp(prefix="tinyasr_upgrade_"))
    data_dir = test_dir / "data"
    out_dir = BASE_DIR / OUT_DIR_REL

    # --- local mock upstream -------------------------------------------------
    mock_state = MockState()
    mock = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    mock.mock_state = mock_state  # type: ignore[attr-defined]
    mock_port = mock.server_address[1]
    threading.Thread(target=mock.serve_forever, daemon=True, name="mock-upstream").start()
    mock_base = f"http://127.0.0.1:{mock_port}"
    media_url = lambda name: f"{mock_base}/media/{name}"  # noqa: E731

    # --- stale workspaces that the server must wipe at startup ----------------
    stale_a = tmp_root / "run_999999_staletest"
    stale_b = tmp_root / "tinyasr_ui_999999"
    (stale_a / "media" / "old").mkdir(parents=True, exist_ok=True)
    (stale_a / "media" / "old" / "original.mp4").write_bytes(b"x" * 300_000)
    stale_b.mkdir(parents=True, exist_ok=True)
    (stale_b / "junk.bin").write_bytes(b"y" * 100_000)

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ)
    env.pop("TINYASR_UI_TMP", None)  # exercise the real local <project>/tmp default
    env.update(
        {
            "PYTHONIOENCODING": "utf-8",
            "TINYASR_DATA_DIR": str(data_dir),
            "TINYASR_DICTIONARY_API": f"{mock_base}/dict/",
            "TINYASR_GOOGLE_TRANSLATE_URL": f"{mock_base}/gt",
            "TINYASR_MYMEMORY_URL": f"{mock_base}/mm",
            "TINYASR_LOOKUP_TIMEOUT": "5",
        }
    )
    server = subprocess.Popen(
        [sys.executable, "app.py", "--port", str(port), "--log-level", "warning"],
        cwd=str(BASE_DIR), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    )
    server_log = ""
    run_workspace: Optional[Path] = None

    def wait_for(pred: Callable[[], bool], timeout: float, interval: float = 0.15) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if pred():
                    return True
            except Exception:  # noqa: BLE001
                pass
            time.sleep(interval)
        try:
            return pred()
        except Exception:  # noqa: BLE001
            return False

    def json_post(path: str, payload: dict[str, Any], timeout: float = 120.0) -> HttpResult:
        return http("POST", base + path, body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json"}, timeout=timeout)

    def upload_fixture(name: str) -> tuple[int, dict[str, Any]]:
        data = (FIXTURES / name).read_bytes()
        res = http("POST", f"{base}/api/files?name={urllib.parse.quote(name)}", body=data,
                   headers={"Content-Type": "application/octet-stream"})
        return res.status, res.json()

    def consume_sse(path: str, timeout: float = 240.0) -> tuple[list[dict[str, Any]], Optional[dict[str, Any]]]:
        snaps: list[dict[str, Any]] = []
        end_info: Optional[dict[str, Any]] = None
        event: Optional[str] = None
        with urllib.request.urlopen(base + path, timeout=timeout) as resp:
            for raw in resp:
                line = raw.decode("utf-8").rstrip("\r\n")
                if line.startswith("event:"):
                    event = line.split(":", 1)[1].strip()
                elif line.startswith("data:"):
                    data = json.loads(line.split(":", 1)[1].strip())
                    if event == "progress":
                        snaps.append(data)
                    elif event == "end":
                        end_info = data
                        break
        return snaps, end_info

    def size_of(path: Path) -> int:
        total = 0
        if path.exists():
            for p in path.rglob("*"):
                if p.is_file():
                    total += p.stat().st_size
        return total

    try:
        # ================================================================ boot + temp storage
        health: Optional[dict[str, Any]] = None
        for _ in range(200):
            try:
                r = http("GET", base + "/api/health", timeout=3)
                if r.status == 200:
                    health = r.json()
                    break
            except Exception:  # noqa: BLE001
                pass
            if server.poll() is not None:
                break
            time.sleep(0.2)
        if not check("server boots on a free port", health is not None, f"port {port}"):
            raise RuntimeError("server did not start")
        assert health is not None
        check("health reports local project tmp/ root (not %TEMP%)",
              Path(health.get("tmp_root", "")).resolve() == tmp_root.resolve() and health.get("version") == "1.1.0",
              f"tmp_root={health.get('tmp_root')} version={health.get('version')}")
        check("health advertises direct URL support + streaming hosts blocklist",
              health.get("direct_url") is True and "youtube.com" in health.get("streaming_hosts", []) and "aparat.com" in health.get("streaming_hosts", []))

        status0 = http("GET", base + "/api/temp-status").json()
        run_workspace = Path(status0["workspace"])
        check("temp-status reports local tmp path and a run_ workspace inside it",
              Path(status0["path"]).resolve() == tmp_root.resolve() and run_workspace.parent.resolve() == tmp_root.resolve()
              and run_workspace.name.startswith("run_") and status0["local"] is True,
              f"path={status0['path']} workspace={run_workspace.name}")
        # NOTE: total_bytes may include workspaces of other *live* servers sharing tmp/ - those are
        # intentionally preserved. Only dead workspaces (stale_a / stale_b) must be gone.
        check("stale workspaces from dead runs are wiped on startup (live servers' workspaces kept)",
              not stale_a.exists() and not stale_b.exists() and status0["workspace_bytes"] == 0,
              f"workspace_bytes={status0['workspace_bytes']} total_bytes={status0['total_bytes']} "
              f"(other live runs: {status0['total_bytes'] - status0['workspace_bytes']})")
        check("workspace is not under the system %TEMP% directory",
              Path(tempfile.gettempdir()).resolve() not in run_workspace.resolve().parents,
              f"workspace={run_workspace}")

        # ================================================================ uploads + temp lifecycle
        rec = int(health.get("recommended_threads") or 4)
        en_fixture = FIXTURES / "voice_note_en.mp3"
        fa_fixture = FIXTURES / "voice_note_fa.mp3"
        mp4_fixture = FIXTURES / "video_en.mp4"
        for f in (en_fixture, fa_fixture, mp4_fixture):
            if not f.is_file():
                raise RuntimeError(f"missing test fixture: {f}")

        st, up1 = upload_fixture("voice_note_en.mp3")
        file1 = up1.get("file", {})
        check("upload stores media inside the local run workspace", st == 201 and file1.get("kind") == "audio"
              and file1.get("source") == "upload", f"HTTP {st} kind={file1.get('kind')}")
        folder1 = run_workspace / "media" / file1["id"]
        check("uploaded source sits under tmp/run_*/media/<id>/", (folder1 / "original.mp3").is_file()
              and (folder1 / "original.mp3").stat().st_size == en_fixture.stat().st_size)
        ts1 = http("GET", base + "/api/temp-status").json()
        check("temp-status counts uploaded bytes (MB/GB source data for the UI)",
              ts1["media_count"] == 1 and ts1["media_bytes"] >= en_fixture.stat().st_size and ts1["total_bytes"] >= en_fixture.stat().st_size,
              f"total={ts1['total_bytes']} media={ts1['media_bytes']}")

        r = http("GET", f"{base}/api/media/{file1['id']}?audio=1", headers={"Range": "bytes=0-43"})
        check("audio fallback WAV is extracted into the media's own temp folder (16 kHz mono 16-bit)",
              r.status == 206 and r.body[:4] == b"RIFF" and (folder1 / "audio_16k.wav").is_file(),
              f"HTTP {r.status}, wav={((folder1 / 'audio_16k.wav').stat().st_size if (folder1 / 'audio_16k.wav').exists() else 0)} bytes")

        # replace: upload a second file, then emulate the UI deleting the previous one
        st, up2 = upload_fixture("video_en.mp4")
        file2 = up2.get("file", {})
        folder2 = run_workspace / "media" / file2["id"]
        check("second upload registered alongside (API contract)", st == 201 and folder2.is_dir())
        d = http("DELETE", f"{base}/api/files/{file1['id']}")
        check("deleting the previous media removes its whole temp folder (source + WAV)",
              d.status == 200 and not folder1.exists() and folder2.exists(), f"HTTP {d.status}")
        ts2 = http("GET", base + "/api/temp-status").json()
        check("temp usage reflects only the new media after the previous folder is deleted",
              ts2["media_bytes"] == mp4_fixture.stat().st_size and ts2["media_count"] == 1
              and not folder1.exists(),
              f"media_bytes {ts1['media_bytes']} -> {ts2['media_bytes']} (mp4={mp4_fixture.stat().st_size})")

        # delete refused while a running job uses the file
        r = json_post("/api/batch", {"file_id": file2["id"], "lang": "en", "formats": ["txt"], "beam": 4,
                                     "threads": rec, "paragraphs": False, "output_dir": OUT_DIR_REL})
        job_id = r.json().get("job", {}).get("id") if r.status == 202 else None
        check("batch job starts on uploaded video", r.status == 202 and bool(job_id), f"HTTP {r.status}")
        d_busy = http("DELETE", f"{base}/api/files/{file2['id']}")
        check("DELETE refuses to remove media that a running job is using (409 file_in_use)",
              d_busy.status == 409 and d_busy.json().get("error", {}).get("code") == "file_in_use", f"HTTP {d_busy.status}")
        snaps, end_info = consume_sse(f"/api/batch/{job_id}/events")
        check("uploaded video batch finishes", bool(end_info) and end_info.get("status") == "done", str(end_info))
        jobs_left = list((run_workspace / "jobs").iterdir()) if (run_workspace / "jobs").exists() else []
        check("batch job scratch folder is removed when the job finishes", len(jobs_left) == 0, f"left={[p.name for p in jobs_left]}")
        ts3 = http("GET", base + "/api/temp-status").json()
        check("job finish releases job bytes (no scratch WAV left behind)", ts3["jobs_bytes"] == 0, f"jobs_bytes={ts3['jobs_bytes']}")
        d_after = http("DELETE", f"{base}/api/files/{file2['id']}")
        check("media can be deleted once the job is done", d_after.status == 200 and not folder2.exists())

        # purge hook (page close) + orphan cleanup + keep_file_id
        st, up3 = upload_fixture("voice_note_en.mp3")
        file3 = up3.get("file", {})
        orphan = run_workspace / "media" / "orphan_dir"
        orphan.mkdir(parents=True, exist_ok=True)
        (orphan / "leftover.bin").write_bytes(b"z" * 50_000)
        r = json_post("/api/temp-clean", {"keep_file_id": file3["id"]})
        body = r.json()
        check("POST /api/temp-clean keeps the active file, removes orphans and reports freed bytes",
              r.status == 200 and body.get("ok") is True and not orphan.exists() and (run_workspace / "media" / file3["id"]).is_dir()
              and body.get("freed_bytes", 0) >= 50_000 and body["status"]["media_count"] == 1,
              f"freed={body.get('freed_bytes')} media_count={body['status']['media_count']}")
        beacon = http("POST", base + "/api/session/close", body=b"{}", headers={"Content-Type": "text/plain;charset=UTF-8"})
        check("session close hook (sendBeacon-compatible) drops idle media + temp folders",
              beacon.status == 200 and file3["id"] in beacon.json().get("removed", []) and not (run_workspace / "media" / file3["id"]).exists())

        # live WebSocket on an uploaded file: WAV is cached, then released when the session closes
        from websockets.sync.client import connect as ws_connect

        en_up_status, en_up = upload_fixture("voice_note_en.mp3")
        en_file = en_up.get("file", {})
        en_folder = run_workspace / "media" / en_file["id"]
        ws_url = lambda fid, lang="en", beam=4: (  # noqa: E731
            f"ws://127.0.0.1:{port}/ws/live/{fid}?lang={lang}&beam={beam}&threads={rec}&para=1"
        )

        def collect(ws: Any, msgs: list[dict[str, Any]], pred: Callable[[list[dict[str, Any]]], bool], timeout: float) -> bool:
            deadline = time.time() + timeout
            while time.time() < deadline:
                if pred(msgs):
                    return True
                try:
                    raw = ws.recv(timeout=max(0.05, deadline - time.time()))
                except TimeoutError:
                    break
                msgs.append(json.loads(raw))
            return pred(msgs)

        def play(ws: Any, start: float, end: float, step: float = 0.1, pace: float = 0.025) -> None:
            t = start
            while t < end - 1e-9:
                t = round(min(end, t + step), 3)
                ws.send(json.dumps({"type": "sync", "time": t, "playing": True}))
                time.sleep(pace)

        live_msgs: list[dict[str, Any]] = []
        with ws_connect(ws_url(en_file["id"], "en"), max_size=None, open_timeout=30) as ws:
            got_ready = collect(ws, live_msgs, lambda ms: any(m.get("type") == "ready" for m in ms), 20)
            ready = next((m for m in live_msgs if m.get("type") == "ready"), {})
            wav_present = (en_folder / "audio_16k.wav").is_file()
            play(ws, 0.0, 3.5)
            collect(ws, live_msgs, lambda ms: any(m.get("type") == "partial" and (m.get("open") or m.get("tail")) for m in ms), 6.0)
            partials = [m for m in live_msgs if m.get("type") == "partial"]
            check("live WS on uploaded media: ready + language field + WAV cached while streaming",
                  got_ready and ready.get("language") == "en" and wav_present
                  and all(m.get("language") == "en" for m in partials),
                  f"ready={ready.get('language')} partials={len(partials)} wav={wav_present}")
        released = wait_for(lambda: not (en_folder / "audio_16k.wav").exists(), 5.0)
        check("live session close releases the cached WAV immediately (upload stays playable)",
              released and (en_folder / "original.mp3").is_file(),
              f"files={[p.name for p in en_folder.iterdir()] if en_folder.exists() else []}")
        http("DELETE", f"{base}/api/files/{en_file['id']}")

        # ================================================================ direct media URLs
        ts_before = http("GET", base + "/api/temp-status").json()
        rejected = [
            ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "streaming_platform_unsupported"),
            ("https://youtu.be/dQw4w9WgXcQ", "streaming_platform_unsupported"),
            ("https://www.aparat.com/v/abcdef", "streaming_platform_unsupported"),
            ("https://m.youtube.com/watch?v=abc&list=xyz", "streaming_platform_unsupported"),
            ("https://example.com/watch.html", "url_not_direct"),
            ("ftp://example.com/video.mp4", "invalid_url"),
            ("file:///C:/video.mp4", "invalid_url"),
            ("javascript:alert(1)//x.mp4", "invalid_url"),
            ("not a url", "invalid_url"),
            ("", "invalid_url"),
            ("https://example.com/" + "a" * 2100 + ".mp4", "invalid_url"),
        ]
        all_rejected = True
        details = []
        for raw_url, expected_code in rejected:
            rr = json_post("/api/url", {"url": raw_url})
            code = rr.json().get("error", {}).get("code") if rr.status == 400 else f"HTTP {rr.status}"
            if code != expected_code:
                all_rejected = False
                details.append(f"{raw_url[:40]} -> {code} (expected {expected_code})")
        check("non-direct / streaming-platform URLs are rejected with clear bilingual error codes",
              all_rejected, "; ".join(details) or f"{len(rejected)} cases")

        # direct URL -> registered without copying the video to disk
        r = json_post("/api/url", {"url": media_url("video_en.mp4")})
        url_file = r.json().get("file", {})
        check("direct URL accepted: video plays from its remote URL (no local copy)",
              r.status == 201 and url_file.get("source") == "url" and url_file.get("remote") is True
              and url_file.get("url") == media_url("video_en.mp4") and url_file.get("kind") == "video"
              and url_file.get("size") == 0,
              f"HTTP {r.status} kind={url_file.get('kind')} duration={url_file.get('duration')}")
        ts_url = http("GET", base + "/api/temp-status").json()
        check("registering a direct URL copies nothing into tmp/ (zero bytes for the video)",
              ts_url["total_bytes"] <= ts_before["total_bytes"] + 4096, f"total_bytes={ts_url['total_bytes']}")
        redir = http_no_redirect(f"{base}/api/media/{url_file['id']}")
        check("GET /api/media/{id} for a URL entry redirects to the direct URL",
              redir.status in (302, 307) and redir.headers.get("location") == media_url("video_en.mp4"),
              f"HTTP {redir.status} location={redir.headers.get('location')}")
        wav_res = http("GET", f"{base}/api/media/{url_file['id']}?audio=1", headers={"Range": "bytes=0-43"})
        url_folder = run_workspace / "media" / url_file["id"]
        url_wav_size = size_of(url_folder)
        check("ffmpeg streams the direct URL into a 16 kHz mono WAV (no video duplicate on disk)",
              wav_res.status == 206 and wav_res.body[:4] == b"RIFF" and (url_folder / "audio_16k.wav").is_file()
              and not any(p.name.startswith("original") for p in url_folder.iterdir())
              and url_wav_size < mp4_fixture.stat().st_size * 4,
              f"wav_bytes={url_wav_size} mp4_bytes={mp4_fixture.stat().st_size}")

        # batch on a direct URL (and file_in_use while it runs)
        r = json_post("/api/batch", {"file_id": url_file["id"], "lang": "en", "formats": ["txt"], "beam": 4,
                                     "threads": rec, "paragraphs": False, "output_dir": OUT_DIR_REL})
        url_job = r.json().get("job", {}).get("id") if r.status == 202 else None
        check("batch job accepts a direct URL media entry", r.status == 202 and bool(url_job))
        d_busy = http("DELETE", f"{base}/api/files/{url_file['id']}")
        check("direct-URL media in use by a job is protected from deletion (409)", d_busy.status == 409)
        snaps, end_info = consume_sse(f"/api/batch/{url_job}/events")
        job_res = http("GET", f"{base}/api/batch/{url_job}").json()
        result = job_res.get("result") or {}
        md = result.get("metadata", {})
        check("direct-URL batch streams through ffmpeg and transcribes correctly",
              end_info is not None and end_info.get("status") == "done" and md.get("source") == "url"
              and md.get("input") == media_url("video_en.mp4") and "Hello" in result.get("text", ""),
              f"lang={md.get('language')} words={md.get('word_count')} input={str(md.get('input'))[-28:]}")
        wait_for(lambda: not (run_workspace / "jobs").exists() or not any((run_workspace / "jobs").iterdir()), 5)
        check("direct-URL job leaves no scratch folder and releases its extracted WAV",
              not url_folder.exists() and list((run_workspace / "jobs").iterdir()) == [],
              f"url_folder_exists={url_folder.exists()}")
        check("direct-URL media is still registered after the job (playable in Live on demand)",
              http("GET", f"{base}/api/files/{url_file['id']}").status == 200)
        http("DELETE", f"{base}/api/files/{url_file['id']}")

        # live WS on direct URL (English + Persian fields), WAV removed on session close
        r = json_post("/api/url", {"url": media_url("voice_note_en.mp3")})
        url_en = r.json()["file"]
        en_msgs: list[dict[str, Any]] = []
        with ws_connect(ws_url(url_en["id"], "en"), max_size=None, open_timeout=30) as ws:
            collect(ws, en_msgs, lambda ms: any(m.get("type") == "ready" for m in ms), 20)
            play(ws, 0.0, 6.0)
            collect(ws, en_msgs, lambda ms: any(m.get("type") == "cues" and m.get("cues") for m in ms), 10.0)
            try:
                while True:
                    en_msgs.append(json.loads(ws.recv(timeout=0.25)))
            except TimeoutError:
                pass
        ready = next((m for m in en_msgs if m.get("type") == "ready"), {})
        cues_msgs = [m for m in en_msgs if m.get("type") == "cues" and m.get("cues")]
        partials = [m for m in en_msgs if m.get("type") == "partial" and (m.get("open") or m.get("tail"))]
        cue0 = cues_msgs[-1]["cues"][0] if cues_msgs else {}
        check("live WS works on a direct URL: ready + English partials/cues tagged with language=en",
              ready.get("language") == "en" and bool(cues_msgs) and all(m.get("language") == "en" for m in cues_msgs + partials)
              and "Hello" in str(cue0.get("text", "")),
              f"cue='{str(cue0.get('text', ''))[:48]}'")
        check("direct-URL live WAV is deleted as soon as the WebSocket session closes",
              wait_for(lambda: not (run_workspace / "media" / url_en["id"]).exists(), 5.0))

        r = json_post("/api/url", {"url": media_url("voice_note_fa.mp3")})
        url_fa = r.json()["file"]
        fa_msgs: list[dict[str, Any]] = []
        with ws_connect(ws_url(url_fa["id"], "fa"), max_size=None, open_timeout=30) as ws:
            collect(ws, fa_msgs, lambda ms: any(m.get("type") == "ready" for m in ms), 20)
            play(ws, 0.0, 6.0, step=0.1, pace=0.025)
            collect(ws, fa_msgs, lambda ms: any(m.get("type") == "cues" and m.get("cues") for m in ms), 12.0)
        fa_ready = next((m for m in fa_msgs if m.get("type") == "ready"), {})
        fa_cues = [m for m in fa_msgs if m.get("type") == "cues" and m.get("cues")]
        check("live WS on a direct URL supports Persian (language=fa on ready/cues for RTL subtitles)",
              fa_ready.get("language") == "fa" and fa_ready.get("model") == "fa.tzf" and bool(fa_cues)
              and all(m.get("language") == "fa" for m in fa_cues)
              and bool(re.search(r"[\u0600-\u06FF]", str(fa_cues[-1]["cues"][0]["text"]))),
              f"model={fa_ready.get('model')} cue='{str(fa_cues[-1]['cues'][0]['text'])[:36] if fa_cues else ''}'")
        for fid in (url_en["id"], url_fa["id"]):
            http("DELETE", f"{base}/api/files/{fid}")

        # ================================================================ lookup API
        mock_state.reset_counts()
        r = json_post("/api/lookup", {"query": "Hello", "context": "Hello and welcome to the show.",
                                      "context_time": "00:12", "source": "test.mp4"})
        lk = r.json()
        d = lk.get("dictionary", {})
        counts1 = mock_state.snapshot()
        check("lookup word: translation + dictionary parsed (phonetic, audio, POS, entries, 2 examples)",
              r.status == 200 and lk.get("kind") == "word" and lk.get("cached") is False
              and lk.get("translation") == "ترجمه‌گوگل‑Hello" and lk.get("translation_source") == "google"
              and d.get("found") is True and d.get("phonetic") == "/həˈləʊ/" and d.get("audio") == "https://example.invalid/hello.mp3"
              and d.get("part_of_speech") == "noun, verb" and len(d.get("entries", [])) >= 2
              and len(d.get("examples", [])) == 2 and all(e.get("fa") for e in d.get("examples", [])),
              f"translation={lk.get('translation')} pos={d.get('part_of_speech')} examples={len(d.get('examples', []))}")
        check("lookup word: context sentence, its translation and timestamp are returned",
              (lk.get("context") or {}).get("text") == "Hello and welcome to the show."
              and (lk.get("context") or {}).get("translation") == "ترجمه‌گوگل‑Hello and welcome to the show."
              and (lk.get("context") or {}).get("timestamp") == "00:12" and lk.get("saved") is False)
        check("lookup calls: 1 dictionary + 4 translations (word, context, 2 examples), MyMemory unused",
              counts1 == {"dict": 1, "gt": 4, "mm": 0}, str(counts1))

        r2 = json_post("/api/lookup", {"query": "hello", "context": "Hello and welcome to the show.", "context_time": "00:12"})
        lk2 = r2.json()
        counts2 = mock_state.snapshot()
        check("repeated lookup is served instantly from the SQLite cache (no new upstream calls)",
              r2.status == 200 and lk2.get("cached") is True and lk2.get("translation") == "ترجمه‌گوگل‑Hello"
              and counts2 == counts1, f"counts={counts2}")

        r3 = json_post("/api/lookup", {"query": "hello", "context": "A brand new context sentence.", "context_time": "00:30"})
        lk3 = r3.json()
        counts3 = mock_state.snapshot()
        check("layered cache: new context reuses cached word dictionary/translation and only translates the context",
              r3.status == 200 and lk3.get("cached") is False and lk3.get("dictionary", {}).get("found") is True
              and lk3.get("translation") == "ترجمه‌گوگل‑Hello"  # cached from the first (capitalised) lookup
              and (lk3.get("context") or {}).get("translation") == "ترجمه‌گوگل‑A brand new context sentence."
              and counts3 == {"dict": 1, "gt": 5, "mm": 0}, f"counts={counts3} translation={lk3.get('translation')}")

        r = json_post("/api/lookup", {"query": "zzzznotaword", "context": "This word is not in the dictionary.", "context_time": "00:05"})
        lkn = r.json()
        check("missing dictionary entry degrades gracefully (translation + context still shown)",
              r.status == 200 and lkn.get("dictionary", {}).get("found") is False
              and lkn["dictionary"].get("reason") == "not_found" and lkn.get("translation") == "ترجمه‌گوگل‑zzzznotaword"
              and (lkn.get("context") or {}).get("translation", "").startswith("ترجمه‌گوگل‑"))

        before_phrase = mock_state.snapshot()
        r = json_post("/api/lookup", {"query": "break a leg", "context": "You will break a leg tonight.", "context_time": "01:02"})
        lkp = r.json()
        after_phrase = mock_state.snapshot()
        check("phrase lookup: full-phrase translation, no dictionary call, context translated",
              r.status == 200 and lkp.get("kind") == "phrase" and lkp.get("translation") == "ترجمه‌گوگل‑break a leg"
              and lkp["dictionary"].get("found") is False and lkp["dictionary"].get("reason") == "phrase"
              and (lkp.get("context") or {}).get("translation") == "ترجمه‌گوگل‑You will break a leg tonight."
              and after_phrase["dict"] == before_phrase["dict"]
              and after_phrase["gt"] == before_phrase["gt"] + 2,
              f"gt {before_phrase['gt']}->{after_phrase['gt']}")

        # Google down -> MyMemory fallback
        mock_state.fail_google = True
        r = json_post("/api/lookup", {"query": "fallbackword", "context": "Testing the fallback translator.", "context_time": "02:00"})
        lkf = r.json()
        check("Google Translate failure falls back to MyMemory transparently",
              r.status == 200 and lkf.get("translation") == "ترجمه‌مای‌مموری‑fallbackword"
              and lkf.get("translation_source") == "mymemory"
              and (lkf.get("context") or {}).get("translation") == "ترجمه‌مای‌مموری‑Testing the fallback translator.",
              f"source={lkf.get('translation_source')} translation={lkf.get('translation')}")

        # full outage -> cached pieces still work; brand new text degrades gracefully without 500
        mock_state.fail_google = True
        mock_state.fail_mymemory = True
        mock_state.fail_dict = True
        r = json_post("/api/lookup", {"query": "hello", "context": "Offline context never seen before.", "context_time": "03:00"})
        lko = r.json()
        check("offline lookup reuses cached dictionary + word translation, leaves context untranslated gracefully",
              r.status == 200 and lko.get("dictionary", {}).get("found") is True
              and lko.get("translation") == "ترجمه‌گوگل‑Hello"
              and (lko.get("context") or {}).get("translation") is None,
              f"translation={lko.get('translation')} ctx_translation={lko.get('context', {}).get('translation')}")
        r = json_post("/api/lookup", {"query": "errorword", "context": "Server errors everywhere.", "context_time": "03:10"})
        lke = r.json()
        check("network/server errors never crash lookup (200 with unavailable reasons)",
              r.status == 200 and lke.get("translation") is None
              and lke["dictionary"].get("found") is False and lke["dictionary"].get("reason") == "unavailable")
        # cached lookup keeps working offline
        r = json_post("/api/lookup", {"query": "hello", "context": "Hello and welcome to the show.", "context_time": "00:12"})
        check("cached lookups keep working offline", r.status == 200 and r.json().get("cached") is True
              and r.json().get("translation") == "ترجمه‌گوگل‑Hello")
        mock_state.fail_google = False
        mock_state.fail_mymemory = False
        mock_state.fail_dict = False

        r = json_post("/api/lookup", {"query": "   "})
        check("empty lookup query rejected (400 empty_query)", r.status == 400 and r.json().get("error", {}).get("code") == "empty_query")
        r = json_post("/api/lookup", {"query": "x" * 301})
        check("overlong lookup query rejected (400 query_too_long)", r.status == 400 and r.json().get("error", {}).get("code") == "query_too_long")

        # ================================================================ vocabulary notebook
        db_file = data_dir / "vocab.db"
        check("lookup cache persisted in SQLite vocab.db", db_file.is_file())
        if db_file.is_file():
            conn = sqlite3.connect(str(db_file))
            try:
                cache_rows = conn.execute("SELECT COUNT(*) FROM lookup_cache").fetchone()[0]
            finally:
                conn.close()
            check("vocab.db contains lookup_cache rows", cache_rows >= 5, f"rows={cache_rows}")

        r = json_post("/api/vocab", {
            "word": "Hello", "translation": lk["translation"], "part_of_speech": d["part_of_speech"],
            "phonetic": d["phonetic"], "audio_url": d["audio"], "context_en": lk["context"]["text"],
            "context_fa": lk["context"]["translation"], "context_time": "00:12",
            "examples": d["examples"], "source": "test.mp4",
        })
        saved = r.json().get("entry", {})
        check("save word: full entry stored (translation, POS, phonetic, context, examples, timestamp, date)",
              r.status == 201 and r.json().get("duplicate") is False and saved.get("kind") == "word"
              and saved.get("translation") == "ترجمه‌گوگل‑Hello" and saved.get("part_of_speech") == "noun, verb"
              and saved.get("phonetic") == "/həˈləʊ/" and saved.get("context_en") == "Hello and welcome to the show."
              and saved.get("context_fa") == "ترجمه‌گوگل‑Hello and welcome to the show." and saved.get("context_time") == "00:12"
              and len(saved.get("examples", [])) == 2 and bool(saved.get("created_at")),
              f"id={saved.get('id')} created={saved.get('created_at')}")
        r = json_post("/api/vocab", {"word": "hello", "translation": lk["translation"], "context_en": "Hello and welcome to the show.",
                                     "context_fa": "x", "context_time": "00:12"})
        check("saving the same word in the same context is deduplicated (200 duplicate=true, same id)",
              r.status == 200 and r.json().get("duplicate") is True and r.json()["entry"]["id"] == saved.get("id"))
        r = json_post("/api/vocab", {"word": "hello", "translation": "سلام مجدد", "context_en": "She said hello again.",
                                     "context_fa": "او دوباره سلام کرد.", "context_time": "00:40"})
        second = r.json().get("entry", {})
        r = json_post("/api/vocab", {"word": "break a leg", "translation": lkp["translation"], "context_en": lkp["context"]["text"],
                                     "context_fa": lkp["context"]["translation"], "context_time": "01:02", "source": "test.mp4"})
        phrase = r.json().get("entry", {})
        check("same word with a different context and a phrase are stored as separate entries",
              second.get("id") not in (None, saved.get("id")) and phrase.get("kind") == "phrase", f"phrase={phrase.get('word')!r}")

        lst = http("GET", base + "/api/vocab").json()
        check("list vocabulary: 3 items with stats (2 words, 1 phrase), newest first",
              lst.get("total") == 3 and len(lst.get("items", [])) == 3 and lst["items"][0]["id"] == phrase.get("id")
              and lst.get("stats") == {"all": 3, "words": 2, "phrases": 1}, f"stats={lst.get('stats')}")
        srch = http("GET", base + "/api/vocab?q=" + urllib.parse.quote("welcome")).json()
        check("search matches context and translation text (case-insensitive)",
              srch.get("total") == 1 and srch["items"][0]["id"] == saved.get("id"), f"total={srch.get('total')}")
        srch_fa = http("GET", base + "/api/vocab?q=" + urllib.parse.quote("مجدد")).json()
        check("search matches Persian translations", srch_fa.get("total") == 1 and srch_fa["items"][0]["id"] == second.get("id"))
        fw = http("GET", base + "/api/vocab?filter=words").json()
        fp = http("GET", base + "/api/vocab?filter=phrases").json()
        check("filter by words / phrases works", fw.get("total") == 2 and fp.get("total") == 1 and fp["items"][0]["id"] == phrase.get("id"))
        nm = http("GET", base + "/api/vocab?q=" + urllib.parse.quote("no-such-text-xyz")).json()
        check("empty search result keeps overall stats", nm.get("total") == 0 and not nm.get("items") and nm.get("stats", {}).get("all") == 3)
        saved_flag = json_post("/api/lookup", {"query": "Hello", "context": "Hello and welcome to the show.", "context_time": "00:12"}).json()
        check("lookup response now reports saved=true for an already saved word/context", saved_flag.get("saved") is True)

        r = json_post("/api/vocab", {"word": "   ", "translation": "x"})
        check("saving an empty word is rejected (400 empty_word)", r.status == 400 and r.json().get("error", {}).get("code") == "empty_word")

        # export CSV (UTF-8 BOM + Anki-friendly columns) and JSON
        csv_res = http("GET", base + "/api/vocab/export?format=csv")
        csv_text = csv_res.body.decode("utf-8-sig") if csv_res.body.startswith(b"\xef\xbb\xbf") else csv_res.text
        rows = list(csv.reader(io.StringIO(csv_text)))
        check("CSV export: UTF-8 BOM, attachment header, Anki-friendly columns, one row per entry",
              csv_res.status == 200 and "text/csv" in csv_res.headers.get("content-type", "")
              and "attachment" in csv_res.headers.get("content-disposition", "")
              and "tinyasr_vocabulary.csv" in csv_res.headers.get("content-disposition", "")
              and csv_res.body.startswith(b"\xef\xbb\xbf")
              and rows[0] == ["Word", "Translation", "Part of Speech", "Phonetic", "Context Sentence",
                              "Context Translation", "Timestamp", "Example Sentence(s)", "Example Translation(s)",
                              "Audio URL", "Source", "Date Added"]
              and len(rows) == 4
              and any(row[0].lower() == "hello" and row[1] == "ترجمه‌گوگل‑Hello" and row[6] == "00:12"
                      and "Hello, everyone." in row[7] and "She gave him a cheerful hello." in row[7]
                      and row[3] == "/həˈləʊ/" for row in rows[1:]),
              f"rows={len(rows)} hello_row={[r for r in rows[1:] if r[0].lower() == 'hello'][:1]}")
        json_res = http("GET", base + "/api/vocab/export?format=json")
        js = json_res.json()
        check("JSON export: attachment, count + items with examples and dates",
              json_res.status == 200 and "application/json" in json_res.headers.get("content-type", "")
              and "tinyasr_vocabulary.json" in json_res.headers.get("content-disposition", "")
              and js.get("count") == 3 and len(js.get("items", [])) == 3 and js["items"][0].get("examples") is not None
              and js["items"][0].get("created_at"), f"count={js.get('count')}")
        bad_exp = http("GET", base + "/api/vocab/export?format=xml")
        check("unsupported export format rejected", bad_exp.status == 400 and bad_exp.json().get("error", {}).get("code") == "vocab_export_failed")

        r = http("DELETE", f"{base}/api/vocab/{second.get('id')}")
        lst_after = http("GET", base + "/api/vocab").json()
        check("delete entry removes it and updates stats",
              r.status == 200 and r.json().get("ok") is True and lst_after.get("stats") == {"all": 2, "words": 1, "phrases": 1}
              and all(it["id"] != second.get("id") for it in lst_after["items"]))
        r = http("DELETE", f"{base}/api/vocab/{second.get('id')}")
        check("deleting a missing entry returns 404 vocab_not_found", r.status == 404 and r.json().get("error", {}).get("code") == "vocab_not_found")

        # ================================================================ static UI wiring
        index_text = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        parser = AncestorParser()
        parser.feed(index_text)
        shell_children = {"video-el", "audio-el", "subtitle-overlay", "btn-fullscreen", "player-error", "audio-card"}
        check("player shell contains video, audio, subtitle overlay AND the fullscreen button",
              all("player-shell" in [attrs.get("id") for _tag, attrs in parser.ancestors.get(ident, [])] for ident in shell_children)
              and all(ident in parser.ids for ident in shell_children)
              and "player-tools" in index_text and 'id="subtitle-overlay"' in index_text and 'id="btn-fullscreen"' in index_text,
              f"shell descendants: {sorted(shell_children)}")
        check("UI has URL input, vocab tab/panel, lookup popover, jump button, auto-pause toggle, temp widget",
              all(ident in parser.ids for ident in (
                  "url-input", "btn-load-url", "tab-vocab", "vocab-panel", "vocab-search", "vocab-list",
                  "btn-vocab-export-csv", "btn-vocab-export-json", "lookup-popover", "btn-jump-latest",
                  "auto-pause-toggle", "storage-card", "temp-usage", "btn-temp-clean", "btn-fullscreen")),
              f"{len(parser.ids)} ids parsed")

        appjs = (STATIC_DIR / "js" / "app.js").read_text(encoding="utf-8")
        css = (STATIC_DIR / "css" / "style.css").read_text(encoding="utf-8")
        i18n_text = (STATIC_DIR / "js" / "i18n.js").read_text(encoding="utf-8")

        check("fullscreen requests the player wrapper (never the bare <video>) and redirects native video fullscreen",
              "req.call(playerShell)" in appjs
              and re.search(r"videoEl\.requestFullscreen\s*\(", appjs) is None
              and "document.fullscreenElement === playerShell" in appjs
              and "fsEl === videoEl" in appjs
              and "document.exitFullscreen" in appjs,
              "playerShell.requestFullscreen + fullscreenchange redirect")
        check("fullscreen CSS scales subtitles on the wrapper and keeps overlay/video together",
              ".player-shell:fullscreen" in css and ".player-shell:fullscreen video" in css
              and ".player-shell:fullscreen #subtitle-text" in css and "font-size: clamp(" in css
              and ".player-shell.tools-idle .player-tools" in css and ".player-shell.faux-fullscreen" in css,
              "fullscreen + auto-hiding tools + faux fallback")
        check("dynamic subtitle direction follows spoken language (rtl for fa, ltr for en) independent of UI lang",
              "function dirForText(text, lang)" in appjs and "if (lang === 'fa') return 'rtl'" in appjs
              and "if (lang === 'en') return 'ltr'" in appjs
              and "overlay.setAttribute('dir', dir)" in appjs and "span.setAttribute('dir', dir)" in appjs
              and ".subtitle-overlay[dir='rtl'] #subtitle-text" in css and "text-align: right" in css
              and ".subtitle-overlay[dir='ltr'] #subtitle-text" in css
              and ".cue-text[dir='rtl']" in css and ".result-text[dir='rtl']" in css and "text-align: left" in css,
              "dirForText + overlay/cue/result CSS")
        check("interactive English tokens + selection lookup + popover wired for overlay, transcript and batch result",
              "function tokenizeHtml(text)" in appjs and "function bindLearningContainer(container, getCtx)" in appjs
              and "handleSelectionLookup(" in appjs and "openLookup(" in appjs and "lookup-popover" in appjs
              and "batch-result-text" in appjs and "bindLearningContainer($('#subtitle-text')" in appjs
              and "bindLearningContainer($('#partial-text')" in appjs
              and "function playPronunciation(data)" in appjs and "speechSynthesis" in appjs,
              "tokens + click/select + pronunciation fallback")
        check("smart auto-scroll guard: pauses on manual scroll, shows Jump to latest, resumes on click",
              "function onTranscriptScroll()" in appjs and "function resumeAutoScroll()" in appjs
              and "btn-jump-latest" in appjs and "pauseAutoScrollForReading()" in appjs
              and "setAutoScroll(false)" in appjs and "scheduleTranscriptScroll()" in appjs and ".jump-latest" in css,
              "auto-scroll + jump-latest button")
        check("keyboard shortcuts: Space, ArrowLeft/Right, F (fullscreen), Escape (close popover), ignored while typing",
              "e.key === 'Escape' && state.lookup.open" in appjs
              and "(e.key === 'f' || e.key === 'F')" in appjs
              and "e.key === ' ' || e.code === 'Space'" in appjs
              and "e.key === 'ArrowLeft'" in appjs and "e.key === 'ArrowRight'" in appjs
              and "const typing = " in appjs and "toggleFullscreen();" in appjs,
              "shortcuts in app.js")
        en_keys, fa_keys = parse_i18n_keys(i18n_text)
        required_keys = [
            "url.button", "url.hint", "url.badge", "mode.vocab", "storage.title", "storage.clean", "storage.cleaned",
            "live.fullscreen", "live.exitFullscreen", "live.jumpLatest", "settings.autoPause", "settings.autoPauseHint",
            "lookup.save", "lookup.saved", "lookup.translationLabel", "lookup.dictionaryLabel", "lookup.examplesLabel",
            "lookup.contextLabel", "lookup.listen", "lookup.retry", "lookup.error", "vocab.title", "vocab.search",
            "vocab.filterAll", "vocab.filterWords", "vocab.filterPhrases", "vocab.exportCsv", "vocab.exportJson",
            "vocab.emptyTitle", "vocab.delete", "err.invalid_url", "err.url_not_direct",
            "err.streaming_platform_unsupported", "err.file_in_use", "err.empty_query", "err.query_too_long",
            "err.vocab_not_found", "err.temp_clean_failed",
        ]
        missing_en = [k for k in required_keys if k not in en_keys]
        missing_fa = [k for k in required_keys if k not in fa_keys]
        check("i18n: EN and FA catalogs have identical keys and every new label/error is localized",
              not (en_keys ^ fa_keys) and not missing_en and not missing_fa and "const fa =" in i18n_text
              and "داوری" not in i18n_text and all(k in en_keys for k in ("live.jumpLatest", "lookup.saved")),
              f"keys en={len(en_keys)} fa={len(fa_keys)} missing_en={missing_en} missing_fa={missing_fa}")

        # ================================================================ tokenizer semantics (node if present)
        node = shutil.which("node")
        if node:
            probe = r"""
            const fs = require('fs');
            const src = fs.readFileSync('static/js/app.js', 'utf8');
            const m = src.match(/const WORD_TOKEN_RE = (.*?);\n\s*function tokenizeHtml/);
            const re = eval(m[1]);
            const esc = s => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
            const text = "Hello, world-wide don't stop! It's 3.5°C — «سلام» end.";
            let out='', last=0, x; re.lastIndex=0;
            while ((x = re.exec(text)) !== null) { if (x.index > last) out += esc(text.slice(last, x.index)); out += '<span class="wtok" data-w="'+x[0]+'" data-i="'+x.index+'">'+x[0]+'</span>'; last = x.index + x[0].length; }
            if (last < text.length) out += esc(text.slice(last));
            const words = [...out.matchAll(/<span class="wtok" data-w="([^"]+)" data-i="(\d+)">/g)].map(m => m[1]);
            console.log(JSON.stringify(words));
            """
            proc = subprocess.run([node, "-e", probe], cwd=str(BASE_DIR), capture_output=True, text=True, encoding="utf-8", errors="replace")
            try:
                words = json.loads((proc.stdout or "[]").strip().splitlines()[-1]) if proc.returncode == 0 else None
            except Exception:  # noqa: BLE001
                words = None
            check("English tokenizer extracts clean clickable words (hyphens/apostrophes kept, punctuation excluded)",
                  words == ["Hello", "world-wide", "don't", "stop", "It's", "3", "5", "C", "end"],
                  f"tokens={words}" + (f" node_err={proc.stderr[:200]}" if proc.returncode else ""))
        else:
            print("[SKIP] node not found - tokenizer semantics check skipped (static wiring still verified)")

        # ================================================================ graceful shutdown (lifespan + atexit)
        server.terminate()
        try:
            server_log = server.communicate(timeout=10)[0] or ""
        except Exception:  # noqa: BLE001
            server.kill()
            server_log = ""
        # terminate() is a hard kill on Windows; clean up this run's workspace manually before the
        # dedicated graceful-shutdown subprocess check.
        shutil.rmtree(run_workspace, ignore_errors=True)

        before_runs = {p.name for p in tmp_root.iterdir() if p.is_dir() and p.name.startswith("run_")}
        shutdown_code = (
            "import os\n"
            "from fastapi.testclient import TestClient\n"
            "import app\n"
            "ws = app.UPLOAD_ROOT\n"
            "assert ws.exists(), 'workspace missing before lifespan'\n"
            "with TestClient(app.app) as client:\n"
            "    assert client.get('/api/temp-status').status_code == 200\n"
            "    assert ws.exists()\n"
            "print('REMOVED_BY_SHUTDOWN', not ws.exists())\n"
        )
        shutdown_env = dict(env)
        shutdown_proc = subprocess.run([sys.executable, "-c", shutdown_code], cwd=str(BASE_DIR), env=shutdown_env,
                                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        after_runs = {p.name for p in tmp_root.iterdir() if p.is_dir() and p.name.startswith("run_")}
        check("lifespan shutdown + atexit wipe the workspace and leave nothing behind in tmp/",
              shutdown_proc.returncode == 0 and "REMOVED_BY_SHUTDOWN True" in (shutdown_proc.stdout or "")
              and after_runs == before_runs,
              f"runs before={sorted(before_runs)} after={sorted(after_runs)}"
              + ("" if shutdown_proc.returncode == 0 else f" err={shutdown_proc.stderr[-300:]}"))

    except Exception as exc:  # noqa: BLE001
        failed.append(f"unexpected exception: {type(exc).__name__}: {exc}")
        import traceback
        traceback.print_exc()
    finally:
        try:
            mock.shutdown()
            mock.server_close()
        except Exception:  # noqa: BLE001
            pass
        if server.poll() is None:
            server.terminate()
            try:
                server_log = server.communicate(timeout=8)[0] or ""
            except Exception:  # noqa: BLE001
                server.kill()
        if run_workspace is not None:
            shutil.rmtree(run_workspace, ignore_errors=True)
        shutil.rmtree(test_dir, ignore_errors=True)
        shutil.rmtree(out_dir, ignore_errors=True)
        if failed:
            print("\n--- server log tail ---")
            print("\n".join((server_log or "").splitlines()[-25:]))

    print("\n" + "=" * 62)
    if failed:
        print(f"UPGRADE VERIFICATION FAILED: {passed} passed, {len(failed)} failed")
        for name in failed:
            print(f"  - {name}")
        return 1
    print(f"UPGRADE VERIFICATION PASSED ({passed} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
