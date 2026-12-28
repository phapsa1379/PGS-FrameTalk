#!/usr/bin/env python3
"""Optional real-browser UI verification for PGS-FrameTalk (Selenium + headless Chrome).

This drives the actual web UI against a local app server whose lookup upstreams are mocked
(no external network needed) and whose direct-URL media comes from a Range-capable local server.

Checks:
  * bilingual URL validation error, inline and re-translated on UI language switch
  * direct URL load -> file card -> Live mode -> video src is the remote URL
  * English live subtitles as interactive tokens, click-word lookup popover, auto-pause, Escape
  * smart auto-scroll: manual scroll up pauses it, "Jump to latest" appears, new cues stay paused,
    clicking the button resumes
  * word + phrase (text selection) lookup, saving a word, vocabulary tab search/filter/export/delete
  * dynamic RTL/LTR: Persian media -> dir=rtl/right/Vazirmatn with English UI; English media ->
    dir=ltr/left/tokens with Persian UI (independent of the UI language toggle)
  * keyboard shortcuts: Space, ArrowLeft/ArrowRight; typing in an input suppresses them
  * upload via the file input replaces the previous media and cleans its temp folder
  * fullscreen wiring is verified structurally (button inside #player-shell) - the actual
    requestFullscreen() call is intentionally NOT triggered in headless Chrome (it can block
    headless sessions); test fullscreen interactively in a normal browser with the button or F.

Requirements: `pip install selenium` and a Chrome/ChromeDriver pair. Point CHROMEDRIVER at a
matching chromedriver.exe if needed. If Selenium or a driver is unavailable the script prints
[SKIP] and exits 0. Run:  python tests\\verify_browser.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
FIXTURES = BASE_DIR / "tests" / "fixtures"
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from verify_upgrade import MockHandler, MockState, free_port  # noqa: E402


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
        from selenium.webdriver.common.by import By
        from selenium.webdriver.common.keys import Keys
    except Exception as exc:  # noqa: BLE001
        print(f"[SKIP] selenium is not installed ({exc}); browser verification skipped")
        return 0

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

    test_dir = Path(tempfile.mkdtemp(prefix="tinyasr_browser_"))
    download_dir = test_dir / "downloads"
    download_dir.mkdir(parents=True, exist_ok=True)

    # --- local mock upstream (dictionary + translators + Range-capable fixture media) -------
    mock_state = MockState()
    from http.server import ThreadingHTTPServer

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    upstream.mock_state = mock_state  # type: ignore[attr-defined]
    mock_port = upstream.server_address[1]
    threading.Thread(target=upstream.serve_forever, daemon=True, name="mock-upstream").start()
    mock_base = f"http://127.0.0.1:{mock_port}"
    media = lambda name: f"{mock_base}/media/{name}"  # noqa: E731

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ)
    env.update(
        {
            "PYTHONIOENCODING": "utf-8",
            "TINYASR_UI_TMP": str(test_dir / "tmp"),
            "TINYASR_DATA_DIR": str(test_dir / "data"),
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
    driver = None
    try:
        # Wait for the server.
        deadline = time.time() + 40
        up = False
        while time.time() < deadline and not up:
            try:
                with urllib.request.urlopen(base + "/api/health", timeout=3) as r:
                    up = r.status == 200
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        if not up:
            print("[FAIL] local app server did not start")
            return 1

        options = Options()
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1440,1300")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-gpu")
        options.add_argument("--autoplay-policy=no-user-gesture-required")
        options.add_experimental_option(
            "prefs",
            {
                "download.default_directory": str(download_dir),
                "download.prompt_for_download": False,
                "download.directory_upgrade": True,
                "safebrowsing.enabled": True,
            },
        )
        options.set_capability("goog:loggingPrefs", {"browser": "ALL"})
        driver_path = os.environ.get("CHROMEDRIVER")
        try:
            if driver_path:
                driver = webdriver.Chrome(service=Service(executable_path=driver_path), options=options)
            else:
                driver = webdriver.Chrome(options=options)
        except Exception as exc:  # noqa: BLE001
            print(f"[SKIP] could not start Chrome/ChromeDriver ({type(exc).__name__}: {str(exc)[:200]}); set CHROMEDRIVER to a matching driver")
            return 0
        d = driver

        def js(script: str, *args: Any) -> Any:
            return d.execute_script(script, *args)

        def wait_for(fn: Callable[[], Any], timeout: float = 20.0, interval: float = 0.2) -> Any:
            end = time.time() + timeout
            last_exc: Optional[Exception] = None
            while time.time() < end:
                try:
                    v = fn()
                    if v:
                        return v
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                time.sleep(interval)
            return None

        def visible(selector: str) -> Any:
            return wait_for(lambda: d.find_element(By.CSS_SELECTOR, selector) if d.find_element(By.CSS_SELECTOR, selector).is_displayed() else None)

        def text_of(selector: str) -> str:
            return d.find_element(By.CSS_SELECTOR, selector).text

        def click_token(selector: str) -> Optional[str]:
            """Atomically click the first .wtok matching *selector* (avoids stale-element races)."""
            return wait_for(lambda: js("""
              const toks = document.querySelectorAll(arguments[0]);
              if (!toks.length) return null;
              toks[0].click();
              return toks[0].dataset.w || '';
            """, selector), 15)

        def wait_ready() -> str:
            # UI-language independent: the READY pill class is shared by both locales.
            return wait_for(
                lambda: "READY" if "ready" in (d.find_element(By.CSS_SELECTOR, "#live-pill").get_attribute("class") or "") else None,
                45,
            ) or ""

        def load_direct_url(url: str) -> bool:
            inp = wait_for(lambda: d.find_element(By.CSS_SELECTOR, "#url-input") if d.find_element(By.CSS_SELECTOR, "#url-box").is_displayed() else None, 15)
            if not inp:
                return False
            inp.clear()
            inp.send_keys(url)
            d.find_element(By.CSS_SELECTOR, "#btn-load-url").click()
            return bool(wait_for(lambda: d.find_element(By.CSS_SELECTOR, "#file-card").is_displayed(), 60))

        def remove_current_file() -> bool:
            try:
                d.find_element(By.CSS_SELECTOR, "#btn-remove-file").click()
            except Exception:  # noqa: BLE001
                return False
            return bool(wait_for(lambda: d.find_element(By.CSS_SELECTOR, "#file-card").get_attribute("hidden") is not None, 15))

        def play_media(rate: float = 1.0) -> None:
            js("const m = document.querySelector('#video-el:not([hidden]), #audio-el:not([hidden])'); m.muted = true; m.playbackRate = arguments[0]; m.play();", rate)

        def pause_media() -> None:
            js("document.querySelector('#audio-el').pause(); document.querySelector('#video-el').pause();")

        def media_time() -> float:
            return js("const p = document.querySelector('#video-el').hidden ? document.querySelector('#audio-el') : document.querySelector('#video-el'); return p.currentTime;")

        def api_json(path: str) -> Any:
            with urllib.request.urlopen(base + path, timeout=10) as r:
                return json.loads(r.read().decode("utf-8"))

        def js_errors() -> list[str]:
            out = []
            for entry in d.get_log("browser"):
                if entry.get("level") == "SEVERE" and entry.get("source") == "javascript":
                    out.append(entry.get("message", ""))
            return out

        def set_ui_lang(lang: str) -> None:
            d.find_element(By.CSS_SELECTOR, f"#ui-lang-switch .lang-btn[data-uilang='{lang}']").click()
            wait_for(lambda: js("return document.documentElement.lang") == lang, 5)
            time.sleep(0.25)

        # ================================================================ page load + structure
        d.get(base + "/")
        wait_for(lambda: "PGS-FrameTalk" in d.title, 15)
        check("page loads with zero JavaScript errors", js_errors() == [], str(js_errors())[:200])
        check("three mode tabs (batch / live / vocabulary) are present",
              [e.get_attribute("data-mode") for e in d.find_elements(By.CSS_SELECTOR, "#mode-tabs .mode-tab")] == ["batch", "live", "vocab"])
        ancestry = js("""
          const shell = document.querySelector('#player-shell');
          const ids = ['video-el','audio-el','subtitle-overlay','btn-fullscreen'];
          return ids.every(id => shell.contains(document.getElementById(id)));
        """)
        check("fullscreen button + overlay + video all live inside #player-shell (wrapper fullscreen wiring)",
              ancestry is True)

        # ================================================================ bilingual URL validation
        inp = d.find_element(By.CSS_SELECTOR, "#url-input")
        inp.send_keys("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        d.find_element(By.CSS_SELECTOR, "#btn-load-url").click()
        err_en = wait_for(lambda: d.find_element(By.CSS_SELECTOR, "#url-error") if d.find_element(By.CSS_SELECTOR, "#url-error").is_displayed() else None, 8)
        check("YouTube link rejected inline with a clear English message (no file loaded)",
              err_en is not None and "YouTube, Aparat and other streaming pages are not supported" in text_of("#url-error")
              and d.find_element(By.CSS_SELECTOR, "#file-card").get_attribute("hidden") is not None,
              text_of("#url-error")[:90])
        set_ui_lang("fa")
        check("the inline URL error re-translates to Persian when the UI language changes",
              "یوتیوب" in text_of("#url-error") and "آپارات" in text_of("#url-error"), text_of("#url-error")[:70])
        inp = d.find_element(By.CSS_SELECTOR, "#url-input")
        inp.clear()
        inp.send_keys("https://www.aparat.com/v/abc123")
        d.find_element(By.CSS_SELECTOR, "#btn-load-url").click()
        time.sleep(0.6)
        check("Aparat link rejected with the localized streaming-platform message",
              "یوتیوب" in text_of("#url-error") and "آپارات" in text_of("#url-error"))
        inp = d.find_element(By.CSS_SELECTOR, "#url-input")
        inp.clear()
        inp.send_keys("https://example.com/watch.html")
        d.find_element(By.CSS_SELECTOR, "#btn-load-url").click()
        time.sleep(0.6)
        check("non-direct page link rejected with the localized 'not a direct media file' message",
              "فایل رسانه مستقیم" in text_of("#url-error"), text_of("#url-error")[:70])
        set_ui_lang("en")

        # ================================================================ direct URL -> live subtitles
        check("direct video URL loads into the file card", load_direct_url(media("video_en.mp4")))
        badges = text_of("#file-badges")
        check("file card shows format, kind, duration and 'Direct URL' badge",
              all(b in badges for b in ("MP4", "Video", "Direct URL")), badges.replace("\n", " | "))
        check("temp storage widget points at the local tmp folder",
              "tmp" in text_of("#temp-path").lower() and "tmp" in d.find_element(By.CSS_SELECTOR, "#temp-path").get_attribute("title").lower(),
              text_of("#temp-path"))
        d.find_element(By.CSS_SELECTOR, "#tab-live").click()
        ready = wait_ready()
        check("live engine becomes ready for the direct URL video", bool(ready), ready)
        check("HTML5 video plays the direct remote URL (no local copy)",
              d.find_element(By.CSS_SELECTOR, "#video-el").get_attribute("src") == media("video_en.mp4"))

        play_media(1.0)
        # Capture the overlay state atomically (it can hide between cues).
        ov = wait_for(lambda: js("""
          const o=document.querySelector('#subtitle-overlay'), s=document.querySelector('#subtitle-text'), cs=getComputedStyle(s);
          const toks=s.querySelectorAll('.wtok');
          if (!o.classList.contains('visible') || toks.length < 3 || !s.textContent.trim()) return null;
          return {count: toks.length, text: s.textContent.slice(0,60), dir:o.getAttribute('dir'), sdir:s.getAttribute('dir'), align:cs.textAlign, pe:cs.pointerEvents};
        """), 25)
        check("live English subtitle overlay renders clickable word tokens",
              bool(ov) and ov["count"] >= 3 and len(ov["text"]) > 5,
              f"overlay={ov}")
        check("English overlay is LTR / left aligned and interactive",
              bool(ov) and ov["dir"] == "ltr" and ov["sdir"] == "ltr" and ov["align"] == "left" and ov["pe"] == "auto", json.dumps(ov))

        # ================================================================ word lookup popover + auto-pause
        if js("return document.querySelector('#video-el').paused"):
            play_media(1.0)
            time.sleep(0.3)
        clicked_word = click_token("#subtitle-text .wtok")
        if not clicked_word:
            raise RuntimeError("overlay never showed a clickable token while playing")
        pop = wait_for(lambda: d.find_element(By.CSS_SELECTOR, "#lookup-popover") if d.find_element(By.CSS_SELECTOR, "#lookup-popover").is_displayed() else None, 5)
        save_btn = wait_for(lambda: d.find_elements(By.CSS_SELECTOR, "#lookup-popover [data-lk='save']:not([disabled])"), 20)
        pop_text = text_of("#lookup-popover")
        check("clicking a subtitle word opens the lookup popover with word, phonetic, Persian translation and dictionary data",
              pop is not None and save_btn is not None
              and text_of("#lookup-popover .lk-word").lower() == clicked_word.lower()
              and "ترجمه‌گوگل" in pop_text and "/həˈləʊ/" in pop_text and "PERSIAN TRANSLATION" in pop_text
              and "DICTIONARY" in pop_text and "EXAMPLES" in pop_text and "CONTEXT SENTENCE" in pop_text,
              f"word={text_of('#lookup-popover .lk-word')!r} clicked={clicked_word!r} text={pop_text[:70]!r}")
        check("'Auto-pause on lookup' is enabled by default and paused playback on lookup",
              js("return document.querySelector('#video-el').paused") is True and d.find_element(By.CSS_SELECTOR, "#auto-pause-toggle").is_selected())
        check("popover has a pronunciation button", len(d.find_elements(By.CSS_SELECTOR, "#lookup-popover [data-lk='audio']")) == 1)
        js("document.body.focus();")
        d.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
        wait_for(lambda: not d.find_element(By.CSS_SELECTOR, "#lookup-popover").is_displayed(), 4)
        check("Escape closes the lookup popover", not d.find_element(By.CSS_SELECTOR, "#lookup-popover").is_displayed())

        # ================================================================ smart auto-scroll
        js("const b=document.querySelector('#transcript-scroll'); b.style.flex='none'; b.style.height='150px'; b.style.maxHeight='150px';")
        play_media(2.0)
        wait_for(lambda: len(d.find_elements(By.CSS_SELECTOR, "#cue-list .cue")) >= 4, 35)
        pause_media()
        time.sleep(1.3)  # let smooth scrolling settle and progUntil expire
        at_bottom = js("const b=document.querySelector('#transcript-scroll'); return {dist:b.scrollHeight-b.scrollTop-b.clientHeight, sh:b.scrollHeight, ch:b.clientHeight, jumpHidden:document.querySelector('#btn-jump-latest').hidden};")
        check("transcript auto-scrolls to the latest cue and hides 'Jump to latest'",
              at_bottom["sh"] > at_bottom["ch"] and at_bottom["dist"] <= 3 and at_bottom["jumpHidden"] is True, json.dumps(at_bottom))
        # Instant (non-smooth) jump to the top mimics grabbing the scrollbar and dragging up.
        js("const b=document.querySelector('#transcript-scroll'); b.scrollTo({top:0, behavior:'instant'}); b.dispatchEvent(new Event('scroll'));")
        time.sleep(0.3)
        jump = d.find_element(By.CSS_SELECTOR, "#btn-jump-latest")
        check("scrolling up pauses auto-scroll and shows the 'Jump to latest ↓' button",
              jump.is_displayed() and "Jump to latest" in jump.text and js("return document.querySelector('#transcript-scroll').scrollTop") == 0,
              f"visible={jump.is_displayed()} label={jump.text!r} top={js('return document.querySelector(\"#transcript-scroll\").scrollTop')}")
        n_cues = len(d.find_elements(By.CSS_SELECTOR, "#cue-list .cue"))
        play_media(2.0)
        wait_for(lambda: len(d.find_elements(By.CSS_SELECTOR, "#cue-list .cue")) > n_cues, 20)
        pause_media()
        time.sleep(0.5)
        check("new finalized cues do NOT yank the reader back while auto-scroll is paused (button stays)",
              js("return document.querySelector('#transcript-scroll').scrollTop") == 0 and jump.is_displayed(),
              f"scrollTop={js('return document.querySelector(\"#transcript-scroll\").scrollTop')}")
        js("arguments[0].click();", jump)
        time.sleep(1.0)
        resumed = js("const b=document.querySelector('#transcript-scroll'); return {dist:b.scrollHeight-b.scrollTop-b.clientHeight, jumpHidden:document.querySelector('#btn-jump-latest').hidden};")
        check("clicking 'Jump to latest' resumes auto-scroll and hides the button",
              resumed["dist"] <= 3 and resumed["jumpHidden"] is True, json.dumps(resumed))

        # ================================================================ transcript words + phrase selection
        cue_tokens = d.find_elements(By.CSS_SELECTOR, "#cue-list .wtok")
        cue_dir = js("const c=document.querySelector('#cue-list .cue-text'); return {dir:c.getAttribute('dir'), align:getComputedStyle(c).textAlign};")
        check("English transcript cues use LTR and clickable tokens", cue_dir["dir"] == "ltr" and cue_dir["align"] == "left" and len(cue_tokens) > 5, json.dumps(cue_dir))
        js("getSelection().removeAllRanges();")
        clicked_cue_word = click_token("#cue-list .wtok")
        wait_for(lambda: d.find_element(By.CSS_SELECTOR, "#lookup-popover").is_displayed(), 5)
        wait_for(lambda: d.find_elements(By.CSS_SELECTOR, "#lookup-popover [data-lk='save']:not([disabled])"), 20)
        check("clicking a word in the live transcript opens the same lookup popover",
              bool(clicked_cue_word) and text_of("#lookup-popover .lk-word").lower() == clicked_cue_word.lower(),
              f"word={text_of('#lookup-popover .lk-word')!r} clicked={clicked_cue_word!r}")
        ctx_text = text_of("#lookup-popover .lk-context")
        check("lookup popover shows the current cue as context with a MM:SS timestamp",
              "CONTEXT SENTENCE" in ctx_text and "0:0" in ctx_text and "ترجمه‌گوگل" in ctx_text, ctx_text[:90].replace("\n", " | "))
        d.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
        time.sleep(0.3)
        # select a multi-word phrase inside a cue and release the mouse (synthetic mouseup)
        selected = js("""
          const toks=[...document.querySelectorAll('#cue-list .wtok')];
          const a=toks[0], b=toks[2];
          if (!a || !b) return null;
          const r=document.createRange(); r.setStartBefore(a); r.setEndAfter(b);
          const s=getSelection(); s.removeAllRanges(); s.addRange(r);
          a.closest('#cue-list').dispatchEvent(new MouseEvent('mouseup', {bubbles:true, view:window}));
          return s.toString().replace(/\\s+/g,' ').trim();
        """)
        wait_for(lambda: d.find_element(By.CSS_SELECTOR, "#lookup-popover").is_displayed(), 4)
        wait_for(lambda: d.find_elements(By.CSS_SELECTOR, "#lookup-popover .lk-subhead"), 15)
        sel_word = text_of("#lookup-popover .lk-word")
        check("highlighting a phrase opens the lookup popover for the full phrase",
              bool(selected) and sel_word == selected and "Phrase" in text_of("#lookup-popover .lk-subhead"),
              f"selected={selected!r} popover={sel_word!r}")
        js("getSelection().removeAllRanges();")
        d.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
        time.sleep(0.3)

        # ================================================================ save word + vocabulary tab
        js("getSelection().removeAllRanges();")
        click_token("#cue-list .wtok")
        wait_for(lambda: d.find_elements(By.CSS_SELECTOR, "#lookup-popover [data-lk='save']:not([disabled])"), 20)
        js("arguments[0].click();", d.find_element(By.CSS_SELECTOR, "#lookup-popover [data-lk='save']"))
        saved_ok = wait_for(lambda: "Saved" in text_of("#lookup-popover [data-lk='save']"), 8)
        check("'Save word' stores the entry and switches the button to Saved ✓",
              bool(saved_ok) and d.find_element(By.CSS_SELECTOR, "#vocab-tab-count").text == "1",
              f"btn={text_of('#lookup-popover [data-lk=\"save\"]')!r} count={d.find_element(By.CSS_SELECTOR, '#vocab-tab-count').text}")
        d.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
        time.sleep(0.3)
        d.find_element(By.CSS_SELECTOR, "#tab-vocab").click()
        wait_for(lambda: len(d.find_elements(By.CSS_SELECTOR, ".vocab-item")) == 1, 10)
        # wait for the fadeUp animation to finish so the item is considered visible/text-readable
        wait_for(lambda: text_of(".vocab-item").strip() != "", 4)
        item_text = text_of(".vocab-item")
        dirs = js("""
          const item=document.querySelector('.vocab-item');
          return {word:item.querySelector('.vocab-word').getAttribute('dir'), tr:item.querySelector('.vocab-translation').getAttribute('dir'),
                  trAlign:getComputedStyle(item.querySelector('.vocab-translation')).textAlign,
                  ctx:item.querySelector('.vocab-ctx-en') ? item.querySelector('.vocab-ctx-en').getAttribute('dir') : null,
                  ctxFa:item.querySelector('.vocab-ctx-fa') ? item.querySelector('.vocab-ctx-fa').getAttribute('dir') : null, lang:item.querySelector('.vocab-translation').getAttribute('lang')};
        """)
        check("vocabulary tab lists the saved word with Persian translation + translated movie context",
              "ترجمه‌گوگل" in item_text and "CONTEXT" in item_text and "EXAMPLES" in item_text and "Source" in item_text
              and dirs["word"] == "ltr" and dirs["tr"] == "rtl" and dirs["trAlign"] == "right" and dirs["ctx"] == "ltr"
              and dirs["ctxFa"] == "rtl" and dirs["lang"] == "fa",
              f"dirs={dirs} text={item_text[:260]!r}")
        wait_for(lambda: "1 saved" in text_of("#vocab-summary"), 5)
        check("vocabulary summary shows totals",
              "1 saved" in text_of("#vocab-summary") and "1 words" in text_of("#vocab-summary"),
              f"summary={text_of('#vocab-summary')!r}")

        # search / filter (Ctrl+A + Backspace fires real input events, unlike Element.clear())
        def set_search(value: str) -> None:
            el = d.find_element(By.CSS_SELECTOR, "#vocab-search")
            el.click()
            el.send_keys(Keys.CONTROL, "a")
            el.send_keys(Keys.BACKSPACE)
            if value:
                el.send_keys(value)

        set_search("hello")
        time.sleep(0.7)
        check("vocabulary search finds the entry", len(d.find_elements(By.CSS_SELECTOR, ".vocab-item")) == 1)
        set_search("zzz-no-such-word")
        wait_for(lambda: d.find_element(By.CSS_SELECTOR, "#vocab-empty").is_displayed(), 5)
        check("search with no matches shows the localized empty state",
              "No matches" in text_of("#vocab-empty-title") and "zzz-no-such-word" in text_of("#vocab-empty-text"),
              text_of("#vocab-empty-title"))
        set_search("")
        wait_for(lambda: len(d.find_elements(By.CSS_SELECTOR, ".vocab-item")) == 1, 5)
        d.find_element(By.CSS_SELECTOR, "#vocab-filters [data-filter='phrases']").click()
        wait_for(lambda: d.find_element(By.CSS_SELECTOR, "#vocab-empty").is_displayed(), 5)
        check("phrase filter hides words and shows the filter empty state",
              "Nothing here yet" in text_of("#vocab-empty-title") and len(d.find_elements(By.CSS_SELECTOR, ".vocab-item")) == 0,
              text_of("#vocab-empty-title"))
        d.find_element(By.CSS_SELECTOR, "#vocab-filters [data-filter='words']").click()
        wait_for(lambda: len(d.find_elements(By.CSS_SELECTOR, ".vocab-item")) == 1, 5)
        check("word filter shows the saved word again", len(d.find_elements(By.CSS_SELECTOR, ".vocab-item")) == 1)

        # exports (real browser downloads via the export buttons)
        d.find_element(By.CSS_SELECTOR, "#btn-vocab-export-csv").click()
        csv_file = download_dir / "tinyasr_vocabulary.csv"
        got_csv = wait_for(lambda: csv_file.is_file() and csv_file.stat().st_size > 50, 10)
        csv_ok = False
        if got_csv:
            raw = csv_file.read_bytes()
            csv_ok = raw.startswith(b"\xef\xbb\xbf") and "Hello" in raw.decode("utf-8-sig") and "Word,Translation" in raw.decode("utf-8-sig")
        check("Export CSV downloads an Anki-friendly UTF-8 BOM file with the saved word", bool(csv_ok))
        d.find_element(By.CSS_SELECTOR, "#btn-vocab-export-json").click()
        json_file = download_dir / "tinyasr_vocabulary.json"
        got_json = wait_for(lambda: json_file.is_file() and json_file.stat().st_size > 50, 10)
        json_ok = False
        if got_json:
            try:
                doc = json.loads(json_file.read_text(encoding="utf-8"))
                json_ok = doc.get("count") == 1 and doc["items"][0]["word"].lower() == "hello"
            except Exception:  # noqa: BLE001
                json_ok = False
        check("Export JSON downloads the saved deck as JSON", bool(json_ok))

        # typing in a vocabulary search input must not trigger player shortcuts (Space)
        paused_before = js("return document.querySelector('#audio-el').paused && document.querySelector('#video-el').paused")
        search = d.find_element(By.CSS_SELECTOR, "#vocab-search")
        search.click()
        search.send_keys(" " + Keys.SPACE + "x")
        time.sleep(0.4)
        paused_after = js("return document.querySelector('#audio-el').paused && document.querySelector('#video-el').paused")
        check("typing Space in a text input does not toggle playback", paused_before is True and paused_after is True
              and "x" in search.get_attribute("value"), f"value={search.get_attribute('value')!r}")
        set_search("")
        wait_for(lambda: len(d.find_elements(By.CSS_SELECTOR, ".vocab-item")) == 1, 5)

        # delete entry
        js("arguments[0].click();", d.find_element(By.CSS_SELECTOR, ".vocab-item [data-vocab-action='delete']"))
        empt = wait_for(lambda: d.find_element(By.CSS_SELECTOR, "#vocab-empty").is_displayed(), 6)
        check("deleting the entry empties the notebook and hides the tab badge",
              empt is not None and "No saved words yet" in text_of("#vocab-empty-title")
              and d.find_element(By.CSS_SELECTOR, "#vocab-tab-count").get_attribute("hidden") is not None,
              text_of("#vocab-empty-title"))

        # ================================================================ RTL/LTR independent of UI language
        d.find_element(By.CSS_SELECTOR, "#tab-live").click()
        time.sleep(0.3)
        # English UI + Persian media -> RTL subtitles
        set_ui_lang("en")
        check("remove current file before swapping media", remove_current_file())
        check("load Persian audio via direct URL", load_direct_url(media("voice_note_fa.mp3")))
        d.find_element(By.CSS_SELECTOR, "#tab-live").click()
        wait_ready()
        play_media(1.0)
        wait_for(lambda: "visible" in (d.find_element(By.CSS_SELECTOR, "#subtitle-overlay").get_attribute("class") or ""), 20)
        time.sleep(0.4)
        fa_info = js("""
          const o=document.querySelector('#subtitle-overlay'), s=document.querySelector('#subtitle-text'), cs=getComputedStyle(s);
          const cue=document.querySelector('#cue-list .cue-text');
          return {overlayDir:o.getAttribute('dir'), spanDir:s.getAttribute('dir'), align:cs.textAlign, font:cs.fontFamily,
                  tokens:s.querySelectorAll('.wtok').length, text:s.textContent.slice(0,30),
                  cueDir:cue?cue.getAttribute('dir'):null, cueAlign:cue?getComputedStyle(cue).textAlign:null,
                  htmlLang:document.documentElement.lang, htmlDir:document.documentElement.dir};
        """)
        check("Persian media with English UI: overlay/cue use dir=rtl, right alignment, Persian font, no word tokens",
              fa_info["overlayDir"] == "rtl" and fa_info["spanDir"] == "rtl" and fa_info["align"] == "right"
              and "Vazirmatn" in fa_info["font"] and fa_info["tokens"] == 0
              and (fa_info["cueDir"] in (None, "rtl")) and fa_info["htmlLang"] == "en" and fa_info["htmlDir"] == "ltr",
              json.dumps({k: (v[:40] if isinstance(v, str) else v) for k, v in fa_info.items()}, ensure_ascii=False))
        pause_media()
        # Persian UI + English media -> LTR subtitles (independent of RTL page)
        set_ui_lang("fa")
        check("remove Persian file", remove_current_file())
        check("load English audio via direct URL", load_direct_url(media("voice_note_en.mp3")))
        d.find_element(By.CSS_SELECTOR, "#tab-live").click()
        ready = wait_ready()
        play_media(1.0)
        wait_for(lambda: js("""
          const o=document.querySelector('#subtitle-overlay');
          return o.classList.contains('visible') && document.querySelectorAll('#subtitle-text .wtok').length >= 3
            && document.querySelectorAll('#cue-list .cue-text').length >= 1;
        """), 30)
        time.sleep(0.2)
        en_info = js("""
          const o=document.querySelector('#subtitle-overlay'), s=document.querySelector('#subtitle-text'), cs=getComputedStyle(s);
          const cue=document.querySelector('#cue-list .cue-text');
          return {overlayDir:o.getAttribute('dir'), spanDir:s.getAttribute('dir'), align:cs.textAlign,
                  tokens:s.querySelectorAll('.wtok').length, text:s.textContent.slice(0,40),
                  cueDir:cue?cue.getAttribute('dir'):null, cueAlign:cue?getComputedStyle(cue).textAlign:null,
                  htmlLang:document.documentElement.lang, htmlDir:document.documentElement.dir,
                  pauseLabel:document.querySelector('label[for=auto-pause-toggle] .check-label').textContent};
        """)
        check("English media with Persian UI: overlay/cue stay dir=ltr and left aligned with interactive tokens",
              en_info["overlayDir"] == "ltr" and en_info["spanDir"] == "ltr" and en_info["align"] == "left"
              and en_info["tokens"] >= 3 and en_info["cueDir"] == "ltr" and en_info["cueAlign"] == "left"
              and en_info["htmlLang"] == "fa" and en_info["htmlDir"] == "rtl",
              json.dumps(en_info, ensure_ascii=False))
        check("new UI labels are localized in Persian (auto-pause toggle label)",
              "توقف خودکار" in en_info["pauseLabel"], en_info["pauseLabel"])
        pause_media()

        # ================================================================ keyboard shortcuts
        set_ui_lang("en")
        js("if (document.activeElement) document.activeElement.blur();")
        time.sleep(0.5)
        check("player is paused before shortcut tests", js("return document.querySelector('#audio-el').paused") is True)
        d.find_element(By.TAG_NAME, "body").send_keys(Keys.SPACE)
        time.sleep(0.5)
        check("Space starts playback", js("return document.querySelector('#audio-el').paused") is False)
        d.find_element(By.TAG_NAME, "body").send_keys(Keys.SPACE)
        time.sleep(0.4)
        check("Space pauses playback again", js("return document.querySelector('#audio-el').paused") is True)
        time.sleep(0.5)
        t0 = js("return document.querySelector('#audio-el').currentTime")
        d.find_element(By.TAG_NAME, "body").send_keys(Keys.ARROW_RIGHT)
        time.sleep(0.7)
        t1 = js("return document.querySelector('#audio-el').currentTime")
        d.find_element(By.TAG_NAME, "body").send_keys(Keys.ARROW_LEFT)
        time.sleep(0.7)
        t2 = js("return document.querySelector('#audio-el').currentTime")
        check("ArrowRight / ArrowLeft seek +5 s / -5 s", abs((t1 - t0) - 5.0) < 0.8 and abs((t1 - t2) - 5.0) < 0.8,
              f"{t0:.2f} -> {t1:.2f} -> {t2:.2f}")

        # ================================================================ upload replaces media + cleans temp
        fixture_size = (FIXTURES / "voice_note_en.mp3").stat().st_size
        # The current media is a direct URL for the same mp3, so wait for the upload-specific signs:
        # the Direct URL badge disappears, upload progress ends and the temp workspace holds the file.
        d.find_element(By.CSS_SELECTOR, "#file-input").send_keys(str(FIXTURES / "voice_note_en.mp3"))
        uploaded = wait_for(
            lambda: "Direct URL" not in text_of("#file-badges")
            and d.find_element(By.CSS_SELECTOR, "#upload-progress").get_attribute("hidden") is not None
            and api_json("/api/temp-status")["media_bytes"] >= fixture_size
            and api_json("/api/temp-status")["media_count"] == 1,
            40,
        )
        after_up = api_json("/api/temp-status")
        badges = text_of("#file-badges")
        check("uploading a local file replaces the URL media: file card shows the upload and previous temp media is gone",
              bool(uploaded) and "voice_note_en.mp3" in text_of("#file-name") and "Direct URL" not in badges and "Audio" in badges
              and after_up["media_count"] == 1 and after_up["media_bytes"] >= fixture_size,
              f"badges={badges.replace(chr(10), ' | ')} media_count={after_up['media_count']} media_bytes={after_up['media_bytes']}")
        check("temp storage widget reflects the uploaded bytes", "KB" in text_of("#temp-usage") or "MB" in text_of("#temp-usage"), text_of("#temp-usage"))

        # temp clean button keeps the active file and cleans the rest
        d.find_element(By.CSS_SELECTOR, "#btn-temp-clean").click()
        time.sleep(1.0)
        after_clean = api_json("/api/temp-status")
        check("'Clean now' keeps the active file and reports the temp folder status",
              after_clean["media_count"] == 1 and after_clean["active_jobs"] == 0, f"media_count={after_clean['media_count']}")

        # remove file -> temp empty, URL box returns
        check("removing the file returns to the URL/dropzone state", remove_current_file())
        wait_for(lambda: api_json("/api/temp-status")["media_count"] == 0, 8)
        check("after removing the file the temp workspace is empty",
              api_json("/api/temp-status")["total_bytes"] == 0 and d.find_element(By.CSS_SELECTOR, "#url-box").is_displayed(),
              f"total_bytes={api_json('/api/temp-status')['total_bytes']}")

        errs = js_errors()
        check("no JavaScript errors occurred during the whole browser session", errs == [], str(errs)[:300])
    except Exception as exc:  # noqa: BLE001
        failed.append(f"unexpected exception: {type(exc).__name__}: {exc}")
        import traceback
        traceback.print_exc()
    finally:
        try:
            if driver is not None:
                driver.quit()
        except Exception:  # noqa: BLE001
            pass
        if server.poll() is None:
            server.terminate()
            try:
                server.communicate(timeout=8)
            except Exception:  # noqa: BLE001
                server.kill()
        try:
            upstream.shutdown()
            upstream.server_close()
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(test_dir, ignore_errors=True)

    print("\n" + "=" * 62)
    if failed:
        print(f"BROWSER VERIFICATION FAILED: {passed} passed, {len(failed)} failed")
        for name in failed:
            print(f"  - {name}")
        return 1
    print(f"BROWSER VERIFICATION PASSED ({passed} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
