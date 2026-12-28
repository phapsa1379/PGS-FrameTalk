#!/usr/bin/env python3
"""End-to-end verification for the PGS-FrameTalk web UI (app.py + static/).

Starts the server on a local port, then checks:
  * health endpoint, static assets, fonts and fixture metadata
  * uploads + HTTP Range (206) streaming of uploaded media, WAV fallback and error codes
  * batch transcription with selective outputs (SRT only, all formats, MKV video)
  * background job progress over SSE, download endpoints, cancellation of a long job
  * API error handling (outside-workspace output dir, unknown files, unsupported types)
  * WebSocket live streaming: ready handshake, partial words, finalized cues, seek reset,
    finished events and Persian auto language detection (tinylid)

Only the packages in requirements.txt are needed (FastAPI, Uvicorn, websockets); HTTP calls use
the standard library. Run:  python verify_ui.py
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

BASE_DIR = Path(__file__).resolve().parent
FIXTURES = BASE_DIR / "tests" / "fixtures"
OUT_DIR_REL = "output/_verify_ui"
RTL_RE = re.compile(r"[\u0600-\u06FF]")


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


def http(method: str, url: str, body: Optional[bytes] = None, headers: Optional[dict[str, str]] = None, timeout: float = 120.0) -> HttpResult:
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return HttpResult(resp.status, dict(resp.headers), resp.read())
    except urllib.error.HTTPError as exc:
        return HttpResult(exc.code, dict(exc.headers), exc.read())


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(description="Verify the PGS-FrameTalk web UI end to end.")
    parser.add_argument("--port", type=int, default=0, help="Server port (default: pick a free port)")
    parser.add_argument("--keep-output", action="store_true", help="Keep the verification output folder")
    args = parser.parse_args()

    port = args.port or free_port()
    base = f"http://127.0.0.1:{port}"
    out_dir = BASE_DIR / OUT_DIR_REL
    if out_dir.exists():
        shutil.rmtree(out_dir, ignore_errors=True)

    tmp_root = Path(tempfile.mkdtemp(prefix="tinyasr_verify_"))
    env = dict(os.environ, TINYASR_UI_TMP=str(tmp_root), PYTHONIOENCODING="utf-8")
    server = subprocess.Popen(
        [sys.executable, "app.py", "--port", str(port), "--log-level", "warning"],
        cwd=str(BASE_DIR), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    )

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

    def consume_sse(path: str, timeout: float = 240.0) -> tuple[list[dict[str, Any]], Optional[dict[str, Any]]]:
        snapshots: list[dict[str, Any]] = []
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
                        snapshots.append(data)
                    elif event == "end":
                        end_info = data
                        break
        return snapshots, end_info

    def upload_fixture(name: str, path: Path) -> tuple[int, dict[str, Any]]:
        res = http("POST", f"{base}/api/files?name={urllib.parse.quote(name)}", body=path.read_bytes(),
                   headers={"Content-Type": "application/octet-stream"})
        return res.status, res.json()

    def wait_for(pred: Callable[[], bool], timeout: float, interval: float = 0.15) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if pred():
                return True
            time.sleep(interval)
        return pred()

    try:
        # ------------------------------------------------------------ server boot + health
        health: Optional[dict[str, Any]] = None
        for _ in range(150):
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
        if not check("server boots and /api/health responds", health is not None, f"port {port}"):
            raise RuntimeError("server did not start")
        assert health is not None
        cpu = os.cpu_count() or 2
        expected_rec = max(1, min(8, cpu // 2))
        check("health reports TinyASR library + ffmpeg", bool(health.get("ok")) and bool(health.get("library")) and bool(health.get("ffmpeg")),
              f"threads rec={health.get('recommended_threads')} cores={health.get('cpu_count')} models={health.get('models')}")
        check("recommended threads = max(1, min(8, cpu_count // 2))", health.get("recommended_threads") == expected_rec,
              f"expected {expected_rec}, got {health.get('recommended_threads')}")
        rec = int(health.get("recommended_threads") or 4)

        # ------------------------------------------------------------ static assets
        index = http("GET", base + "/")
        check("GET / serves the bilingual UI", index.status == 200 and "PGS-FrameTalk" in index.text and "/static/js/app.js" in index.text)
        css = http("GET", base + "/static/css/style.css")
        appjs = http("GET", base + "/static/js/app.js")
        i18n = http("GET", base + "/static/js/i18n.js")
        font = http("GET", base + "/static/fonts/Vazirmatn-Variable.woff2")
        check("static CSS/JS/font assets load", css.status == 200 and appjs.status == 200 and i18n.status == 200 and font.status == 200 and font.body[:4] == b"wOF2",
              f"css={len(css.body)}B app.js={len(appjs.body)}B i18n={len(i18n.body)}B font={len(font.body)}B")
        check("i18n catalog has EN + FA and RTL support", b"const fa =" in i18n.body and "‌" in i18n.text and "dir" in appjs.text)

        # ------------------------------------------------------------ uploads + probe
        en_fixture = FIXTURES / "voice_note_en.mp3"
        fa_fixture = FIXTURES / "voice_note_fa.mp3"
        mkv_fixture = FIXTURES / "video_fa.mkv"
        mp4_fixture = FIXTURES / "video_en.mp4"
        for f in (en_fixture, fa_fixture, mkv_fixture, mp4_fixture):
            if not f.is_file():
                raise RuntimeError(f"missing test fixture: {f}")

        status, en_up = upload_fixture(en_fixture.name, en_fixture)
        en_file = en_up.get("file", {})
        # Tolerances allow fixtures regenerated with tests/make_fixtures.py (Edge TTS pacing may vary).
        check("upload English fixture (voice_note_en.mp3)", status == 201 and en_file.get("kind") == "audio" and 30.0 <= (en_file.get("duration") or 0) <= 45.0,
              f"kind={en_file.get('kind')} duration={en_file.get('duration')} size={en_file.get('size')}")
        status, fa_up = upload_fixture(fa_fixture.name, fa_fixture)
        fa_file = fa_up.get("file", {})
        check("upload Persian fixture (voice_note_fa.mp3)", status == 201 and fa_file.get("kind") == "audio" and 20.0 <= (fa_file.get("duration") or 0) <= 30.0,
              f"duration={fa_file.get('duration')}")
        status, mkv_up = upload_fixture(mkv_fixture.name, mkv_fixture)
        mkv_file = mkv_up.get("file", {})
        check("upload MKV fixture (video_fa.mkv)", status == 201 and mkv_file.get("kind") == "video", f"kind={mkv_file.get('kind')} duration={mkv_file.get('duration')}")
        status, mp4_up = upload_fixture(mp4_fixture.name, mp4_fixture)
        mp4_file = mp4_up.get("file", {})
        check("upload MP4 fixture (video_en.mp4)", status == 201 and mp4_file.get("kind") == "video", f"kind={mp4_file.get('kind')} duration={mp4_file.get('duration')}")

        # upload error paths
        bad_status, bad_body = upload_fixture("malware.xyz", en_fixture)
        check("unsupported upload type rejected", bad_status == 400 and bad_body.get("error", {}).get("code") == "unsupported_format", f"HTTP {bad_status}")
        res = http("POST", f"{base}/api/files?name=empty.mp3", body=b"", headers={"Content-Type": "application/octet-stream"})
        check("empty upload rejected", res.status == 400 and res.json().get("error", {}).get("code") == "empty_file", f"HTTP {res.status}")

        # ------------------------------------------------------------ HTTP Range streaming
        fid = en_file["id"]
        size = int(en_file["size"])
        r = http("GET", f"{base}/api/media/{fid}", headers={"Range": "bytes=0-1023"})
        check("range request -> HTTP 206 + Content-Range", r.status == 206 and r.headers.get("content-range") == f"bytes 0-1023/{size}" and len(r.body) == 1024 and r.headers.get("accept-ranges") == "bytes",
              f"status={r.status} range={r.headers.get('content-range')}")
        check("ranged bytes match the uploaded file", r.body == en_fixture.read_bytes()[:1024])
        r = http("GET", f"{base}/api/media/{fid}", headers={"Range": "bytes=-200"})
        check("suffix range request works", r.status == 206 and len(r.body) == 200 and r.body == en_fixture.read_bytes()[-200:], f"range={r.headers.get('content-range')}")
        r = http("GET", f"{base}/api/media/{fid}", headers={"Range": "bytes=10-49"})
        check("mid-file range works", r.status == 206 and r.body == en_fixture.read_bytes()[10:50])
        r = http("GET", f"{base}/api/media/{fid}", headers={"Range": "bytes=999999999-"})
        check("unsatisfiable range -> HTTP 416", r.status == 416 and r.headers.get("content-range") == f"bytes */{size}", f"status={r.status}")
        r = http("GET", f"{base}/api/media/{fid}")
        check("full media GET (no Range) -> HTTP 200", r.status == 200 and len(r.body) == size and r.headers.get("accept-ranges") == "bytes", f"{len(r.body)} bytes")
        r = http("HEAD", f"{base}/api/media/{fid}")
        check("HEAD media request returns headers without body", r.status == 200 and len(r.body) == 0 and r.headers.get("content-length") == str(size))
        r = http("GET", f"{base}/api/media/{fid}", headers={"Range": "bytes=0-1"})
        r2 = http("GET", f"{base}/api/media/{mkv_file['id']}", headers={"Range": "bytes=0-1"})
        check("MKV video served as video/x-matroska", r2.status == 206 and "matroska" in r2.headers.get("content-type", ""), r2.headers.get("content-type", ""))
        r = http("GET", f"{base}/api/media/{fid}?audio=1", headers={"Range": "bytes=0-63"})
        check("extracted WAV fallback served with range support", r.status == 206 and r.headers.get("content-type", "").startswith("audio/wav") and len(r.body) == 64 and r.body[:4] == b"RIFF",
              f"type={r.headers.get('content-type')} range={r.headers.get('content-range')}")
        wav_head = http("GET", f"{base}/api/media/{fid}?audio=1", headers={"Range": "bytes=0-43"}).body
        import struct
        channels, rate, bits = struct.unpack("<H", wav_head[22:24])[0], struct.unpack("<I", wav_head[24:28])[0], struct.unpack("<H", wav_head[34:36])[0]
        check("extracted WAV is 16 kHz mono 16-bit PCM", (channels, rate, bits) == (1, 16000, 16), f"channels={channels} rate={rate} bits={bits}")

        # ------------------------------------------------------------ batch job: selective output (SRT only, English)
        batch_body = {"file_id": fid, "lang": "en", "formats": ["srt"], "beam": 4, "threads": rec,
                      "paragraphs": True, "output_dir": OUT_DIR_REL}
        r = http("POST", f"{base}/api/batch", body=json.dumps(batch_body).encode(), headers={"Content-Type": "application/json"})
        created = r.json().get("job", {}) if r.status == 202 else {}
        job_id = created.get("id")
        check("POST /api/batch starts a background job", r.status == 202 and bool(job_id), f"HTTP {r.status} job={job_id}")
        snaps, end_info = consume_sse(f"/api/batch/{job_id}/events")
        stages = [s.get("stage") for s in snaps]
        transcribing = [s for s in snaps if s.get("stage") == "transcribing"]
        check("SSE streams progress events (stages + percentage)", len(snaps) >= 3 and "transcribing" in stages and any(0 < (s.get("progress") or 0) < 1 for s in transcribing),
              f"{len(snaps)} events, stages={sorted(set(stages))}")
        check("SSE progress is monotonic and reports speed/ETA/preview", all(snaps[i]["progress"] <= snaps[i + 1]["progress"] + 1e-6 for i in range(len(snaps) - 1)) and any(s.get("speed") for s in transcribing),
              f"max speed={max([s.get('speed') or 0 for s in transcribing] or [0])}x realtime, preview='{(transcribing[-1].get('preview') if transcribing else '')[-40:]}'")
        check("SSE ends with status done", bool(end_info) and end_info.get("status") == "done", str(end_info))
        res = http("GET", f"{base}/api/batch/{job_id}").json()
        job = res.get("job", {})
        result = res.get("result") or {}
        md = result.get("metadata", {})
        check("batch job completed (done, progress 1.0)", job.get("status") == "done" and job.get("progress") == 1.0)
        check("English batch: language/model/word count correct", md.get("language") == "en" and md.get("model") == "en-fa.tzf" and md.get("word_count", 0) >= 20 and md.get("segment_count", 0) >= 3,
              f"lang={md.get('language')} model={md.get('model')} words={md.get('word_count')} cues={md.get('segment_count')} speedup={md.get('speedup_realtime')}x")
        check("speedup factor (x realtime) reported and > 1", float(md.get("speedup_realtime") or 0) > 1.0, f"{md.get('speedup_realtime')}x realtime")
        check("selective output: only SRT generated", result.get("formats") == ["srt"] and sorted(result.get("files", {}).keys()) == ["srt"] and sorted(p.name for p in out_dir.iterdir()) == ["voice_note_en.srt"],
              str(sorted(p.name for p in out_dir.iterdir())))
        srt_body = result.get("previews", {}).get("srt", "")
        check("SRT preview contains valid cues", bool(re.search(r"\d\d:\d\d:\d\d,\d\d\d --> \d\d:\d\d:\d\d,\d\d\d", srt_body)) and "Hello and welcome" in srt_body)
        dl = http("GET", f"{base}/api/batch/{job_id}/download/srt")
        check("download endpoint serves the generated SRT", dl.status == 200 and dl.body == (out_dir / "voice_note_en.srt").read_bytes() and "attachment" in dl.headers.get("content-disposition", ""),
              f"HTTP {dl.status}, {len(dl.body)} bytes")
        dl_json = http("GET", f"{base}/api/batch/{job_id}/download/json")
        check("download of a format that was not generated -> 404", dl_json.status == 404 and dl_json.json().get("error", {}).get("code") == "format_not_generated", f"HTTP {dl_json.status}")

        # ------------------------------------------------------------ batch job: all formats, auto language (Persian)
        out_fa = OUT_DIR_REL + "_fa"
        batch_body = {"file_id": fa_file["id"], "lang": "auto", "formats": ["txt", "srt", "json"], "beam": 4, "threads": rec,
                      "paragraphs": True, "output_dir": out_fa}
        r = http("POST", f"{base}/api/batch", body=json.dumps(batch_body).encode(), headers={"Content-Type": "application/json"})
        job_id_fa = r.json().get("job", {}).get("id")
        snaps, end_info = consume_sse(f"/api/batch/{job_id_fa}/events")
        res = http("GET", f"{base}/api/batch/{job_id_fa}").json()
        result = res.get("result") or {}
        md = result.get("metadata", {})
        fa_out_dir = BASE_DIR / out_fa
        check("Persian auto batch: tinylid detects fa and selects fa.tzf", md.get("language") == "fa" and md.get("model") == "fa.tzf" and bool((md.get("lid") or {}).get("used")) and (md.get("lid") or {}).get("probability", 0) > 0.5,
              f"detected={((md.get('lid') or {}).get('detected_language'))} p={((md.get('lid') or {}).get('probability'))} words={md.get('word_count')} cues={md.get('segment_count')}")
        check("all three formats written (TXT, SRT, JSON)", sorted(result.get("formats", [])) == ["json", "srt", "txt"] and sorted(p.name for p in fa_out_dir.iterdir()) == ["voice_note_fa.json", "voice_note_fa.srt", "voice_note_fa.txt"],
              str(sorted(p.name for p in fa_out_dir.iterdir())))
        json_doc = json.loads((fa_out_dir / "voice_note_fa.json").read_text(encoding="utf-8"))
        txt_doc = (fa_out_dir / "voice_note_fa.txt").read_text(encoding="utf-8")
        check("Persian JSON/TXT outputs are consistent", json_doc.get("text") == txt_doc.strip() and "سلام" in txt_doc and md.get("segment_count") == len(json_doc.get("segments", [])),
              f"text='{txt_doc[:48]}...'")
        check("JSON preview tab available", '"metadata"' in result.get("previews", {}).get("json", "") and '"segments"' in result.get("previews", {}).get("json", ""))

        # ------------------------------------------------------------ batch job: MKV video, selective TXT + JSON
        out_mkv = OUT_DIR_REL + "_mkv"
        batch_body = {"file_id": mkv_file["id"], "lang": "fa", "formats": ["txt", "json"], "beam": 4, "threads": rec,
                      "paragraphs": False, "output_dir": out_mkv}
        r = http("POST", f"{base}/api/batch", body=json.dumps(batch_body).encode(), headers={"Content-Type": "application/json"})
        job_id_mkv = r.json().get("job", {}).get("id")
        consume_sse(f"/api/batch/{job_id_mkv}/events")
        res = http("GET", f"{base}/api/batch/{job_id_mkv}").json()
        mk_result = res.get("result") or {}
        mk_md = mk_result.get("metadata", {})
        mkv_out_dir = BASE_DIR / out_mkv
        check("MKV batch (TXT + JSON only): ffmpeg extraction + fa model", res.get("job", {}).get("status") == "done" and mk_md.get("language") == "fa" and mk_md.get("word_count", 0) >= 20,
              f"words={mk_md.get('word_count')} cues={mk_md.get('segment_count')} speedup={mk_md.get('speedup_realtime')}x")
        check("MKV batch wrote only TXT + JSON (no SRT)", sorted(p.name for p in mkv_out_dir.iterdir()) == ["video_fa.json", "video_fa.txt"], str(sorted(p.name for p in mkv_out_dir.iterdir())))

        # ------------------------------------------------------------ batch job: cancellation on a long file
        long_fixture = BASE_DIR / "test.mp4"
        if long_fixture.is_file():
            status, long_up = upload_fixture(long_fixture.name, long_fixture)
            long_file = long_up.get("file", {})
            out_cancel = OUT_DIR_REL + "_cancel"
            batch_body = {"file_id": long_file["id"], "lang": "en", "formats": ["txt", "srt", "json"], "beam": 2, "threads": 1,
                          "paragraphs": True, "output_dir": out_cancel}
            r = http("POST", f"{base}/api/batch", body=json.dumps(batch_body).encode(), headers={"Content-Type": "application/json"})
            cancel_job = r.json().get("job", {}).get("id")
            started = False
            for _ in range(150):
                snap = http("GET", f"{base}/api/batch/{cancel_job}").json().get("job", {})
                if snap.get("stage") == "transcribing" and (snap.get("progress") or 0) > 0.101:
                    started = True
                    break
                if snap.get("status") in ("done", "error", "cancelled"):
                    break
                time.sleep(0.1)
            c = http("POST", f"{base}/api/batch/{cancel_job}/cancel")
            snap = c.json().get("job", {})
            check("cancel request accepted mid-transcription", started and c.status == 200 and snap.get("cancel_requested") is True, f"stage={snap.get('stage')} progress={snap.get('progress')}")
            cancelled = wait_for(lambda: http("GET", f"{base}/api/batch/{cancel_job}").json().get("job", {}).get("status") in ("cancelled", "done", "error"), 15)
            final = http("GET", f"{base}/api/batch/{cancel_job}").json().get("job", {})
            check("in-progress job cancels cleanly and writes no files", cancelled and final.get("status") == "cancelled" and not (BASE_DIR / out_cancel).exists(),
                  f"status={final.get('status')} elapsed={final.get('elapsed')}s")
        else:
            print("[SKIP] cancel check (test.mp4 not present)")

        # ------------------------------------------------------------ API error handling
        r = http("POST", f"{base}/api/batch", body=json.dumps({"file_id": fid, "lang": "en", "formats": ["txt"], "output_dir": "../escape"}).encode(), headers={"Content-Type": "application/json"})
        check("output folder outside workspace rejected", r.status == 400 and r.json().get("error", {}).get("code") == "output_dir_outside_workspace", f"HTTP {r.status}")
        r = http("POST", f"{base}/api/batch", body=json.dumps({"file_id": fid, "lang": "en", "formats": []}).encode(), headers={"Content-Type": "application/json"})
        check("empty format selection rejected", r.status == 400 and r.json().get("error", {}).get("code") == "no_formats_selected", f"HTTP {r.status}")
        r = http("POST", f"{base}/api/batch", body=json.dumps({"file_id": "nope", "lang": "en", "formats": ["txt"]}).encode(), headers={"Content-Type": "application/json"})
        check("unknown file id rejected", r.status == 404 and r.json().get("error", {}).get("code") == "file_not_found", f"HTTP {r.status}")
        r = http("POST", f"{base}/api/open-folder", body=json.dumps({"path": "../outside"}).encode(), headers={"Content-Type": "application/json"})
        check("open-folder refuses paths outside the workspace", r.status == 400 and r.json().get("error", {}).get("code") == "output_dir_outside_workspace", f"HTTP {r.status}")

        # ------------------------------------------------------------ WebSocket live: English MP3
        from websockets.sync.client import connect as ws_connect

        def ws_url(file_id: str, lang: str, threads: int) -> str:
            return f"ws://127.0.0.1:{port}/ws/live/{file_id}?lang={lang}&beam=4&threads={threads}&para=1"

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

        live_en_msgs: list[dict[str, Any]] = []
        with ws_connect(ws_url(fid, "en", rec), max_size=None, open_timeout=30) as ws:
            got_ready = collect(ws, live_en_msgs, lambda ms: any(m.get("type") == "ready" for m in ms), 15)
            ready = next((m for m in live_en_msgs if m.get("type") == "ready"), {})
            check("live WS: status + ready handshake (English)", got_ready and any(m.get("type") == "status" for m in live_en_msgs) and ready.get("language") == "en" and ready.get("model") == "en-fa.tzf" and abs((ready.get("duration") or 0) - 39.86) < 0.3,
                  f"lang={ready.get('language')} model={ready.get('model')} threads={ready.get('threads')} beam={ready.get('beam')} prep={ready.get('prepare_sec')}s")
            play(ws, 0.0, 9.0)
            collect(ws, live_en_msgs, lambda ms: any(m.get("type") == "cues" and m.get("cues") for m in ms) and any(m.get("type") == "partial" and (m.get("open") or m.get("tail")) for m in ms) and ms[-1].get("type") in ("partial", "cues"), 6.0)
            # drain any trailing messages briefly so the tail is a partial/cues snapshot
            try:
                while True:
                    live_en_msgs.append(json.loads(ws.recv(timeout=0.25)))
            except TimeoutError:
                pass
            partials = [m for m in live_en_msgs if m.get("type") == "partial" and (m.get("open") or m.get("tail"))]
            cue_msgs = [m for m in live_en_msgs if m.get("type") == "cues"]
            all_cues = cue_msgs[-1].get("cues", []) if cue_msgs else []
            words = (partials[-1].get("open", []) + partials[-1].get("tail", [])) if partials else []
            check("live WS: partial text + word timestamps pushed", bool(partials) and bool(words) and all("text" in w and "start" in w and "end" in w for w in words),
                  f"{len(partials)} partials; last='{' '.join(w['text'] for w in words)[-60:]}'")
            check("live WS: finalized cue committed with timestamps", bool(all_cues) and 0.0 <= all_cues[0]["start"] < all_cues[0]["end"] and "Hello" in all_cues[0]["text"],
                  f"cue[0]={all_cues[0] if all_cues else None}")

            # seek forward to 20 s: session resets and new cues appear near 20 s
            ws.send(json.dumps({"type": "seek", "time": 20.0, "playing": True}))
            mark = len(live_en_msgs)
            play(ws, 20.0, 27.5, step=0.1, pace=0.03)
            collect(ws, live_en_msgs, lambda ms: any(m.get("type") == "cues" and any(c["start"] >= 19.0 for c in m.get("cues", [])) for m in ms[mark:]), 7.0)
            try:
                while True:
                    live_en_msgs.append(json.loads(ws.recv(timeout=0.25)))
            except TimeoutError:
                pass
            after_seek = live_en_msgs[mark:]
            resets = [m for m in after_seek if m.get("type") == "reset"]
            cue_snaps = [m for m in after_seek if m.get("type") == "cues"]
            cues_after = cue_snaps[-1].get("cues", []) if cue_snaps else []
            new_cues = [c for c in cues_after if c["start"] >= 19.0]
            check("live WS: seek resets the streaming session", bool(resets) and abs((resets[0].get("time") or 0) - 20.0) < 0.05, f"reset={resets[0] if resets else None}")
            check("live WS: new cue finalized after seek with correct offset", bool(new_cues) and new_cues[0]["start"] >= 20.0 and new_cues[0]["start"] < 23.0 and bool(new_cues[0]["text"].strip()),
                  f"new cue={new_cues[0] if new_cues else None}")
            check("live WS: earlier cues are preserved across seek", any(c["start"] < 5.0 for c in cues_after) and cues_after == sorted(cues_after, key=lambda c: c["start"]),
                  f"{len(cues_after)} cues kept")

            # end of playback: finish -> all remaining words committed + finished event
            ws.send(json.dumps({"type": "ended"}))
            collect(ws, live_en_msgs, lambda ms: any(m.get("type") == "finished" for m in ms), 8.0)
            finished = next((m for m in reversed(live_en_msgs) if m.get("type") == "finished"), None)
            check("live WS: ended flushes session and emits finished with cues", bool(finished) and len(finished.get("cues", [])) >= 2,
                  f"{len(finished.get('cues', [])) if finished else 0} cues")

        # ------------------------------------------------------------ WebSocket live: Persian auto detection
        live_fa_msgs: list[dict[str, Any]] = []
        with ws_connect(ws_url(fa_file["id"], "auto", rec), max_size=None, open_timeout=30) as ws:
            got_ready = collect(ws, live_fa_msgs, lambda ms: any(m.get("type") == "ready" for m in ms), 15)
            ready = next((m for m in live_fa_msgs if m.get("type") == "ready"), {})
            lid = ready.get("lid") or {}
            check("live WS (auto): tinylid detects Persian -> fa.tzf", got_ready and ready.get("language") == "fa" and ready.get("model") == "fa.tzf" and bool(lid.get("used")) and (lid.get("probability") or 0) > 0.5,
                  f"lang={ready.get('language')} model={ready.get('model')} p={lid.get('probability')}")
            play(ws, 0.0, 7.0, step=0.1, pace=0.025)
            collect(ws, live_fa_msgs, lambda ms: any(m.get("type") == "cues" and m.get("cues") for m in ms) and any(m.get("type") == "partial" and (m.get("open") or m.get("tail")) for m in ms), 7.0)
            fa_cues = [c for m in live_fa_msgs if m.get("type") == "cues" for c in m.get("cues", [])]
            fa_partials = [m for m in live_fa_msgs if m.get("type") == "partial" and (m.get("open") or m.get("tail"))]
            fa_partial_text = " ".join(w["text"] for w in (fa_partials[-1].get("open", []) + fa_partials[-1].get("tail", []))) if fa_partials else ""
            check("live WS (fa): Persian partial + finalized cues returned", bool(fa_cues) and bool(RTL_RE.search(fa_cues[0]["text"])) and bool(RTL_RE.search(fa_partial_text)),
                  f"cue='{fa_cues[0]['text'][:40] if fa_cues else ''}' partial='{fa_partial_text[-40:]}'")
            ws.send(json.dumps({"type": "ended"}))
            collect(ws, live_fa_msgs, lambda ms: any(m.get("type") == "finished" for m in ms), 8.0)
            check("live WS (fa): finished event received", any(m.get("type") == "finished" for m in live_fa_msgs))

        # ------------------------------------------------------------ done
        for extra in (out_fa, out_mkv, OUT_DIR_REL + "_cancel"):
            shutil.rmtree(BASE_DIR / extra, ignore_errors=True)
        if not args.keep_output:
            shutil.rmtree(out_dir, ignore_errors=True)
    except Exception as exc:  # noqa: BLE001
        failed.append(f"unexpected exception: {type(exc).__name__}: {exc}")
        import traceback
        traceback.print_exc()
    finally:
        server.terminate()
        try:
            server_log = server.communicate(timeout=8)[0]
        except Exception:  # noqa: BLE001
            server.kill()
            server_log = ""
        shutil.rmtree(tmp_root, ignore_errors=True)
        if failed:
            print("\n--- server log tail ---")
            print("\n".join((server_log or "").splitlines()[-25:]))
            for extra in (OUT_DIR_REL, OUT_DIR_REL + "_fa", OUT_DIR_REL + "_mkv", OUT_DIR_REL + "_cancel"):
                shutil.rmtree(BASE_DIR / extra, ignore_errors=True)

    print("\n" + "=" * 62)
    if failed:
        print(f"VERIFICATION FAILED: {passed} passed, {len(failed)} failed")
        for name in failed:
            print(f"  - {name}")
        return 1
    print(f"VERIFICATION PASSED ({passed} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
