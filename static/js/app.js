/* PGS-FrameTalk - frontend logic (zero build step, vanilla JS). */
(function () {
  'use strict';

  // ------------------------------------------------------------------ helpers

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  const ICON = {
    video: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3z"/></svg>',
    audio: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4"/></svg>',
    videoSmall: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3z"/></svg>',
    audioSmall: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M5 10v4M10 6v12M15 8v8M20 10v4"/></svg>',
    clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 5 5 9-10"/></svg>',
    checkCircle: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m8.5 12.5 2.5 2.5 4.5-5.5"/></svg>',
    alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 2.5 20h19z"/><path d="M12 9v5M12 17.5h.01"/></svg>',
    info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></svg>',
    copy: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/></svg>',
    download: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 19h16"/></svg>',
    folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
    link: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.1.1l3-3a5 5 0 0 0-7.1-7.1l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.1-.1l-3 3a5 5 0 0 0 7.1 7.1l1.7-1.7"/></svg>',
    speaker: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6.5 9H3v6h3.5L11 19z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18"/></svg>',
    book: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5A2.5 2.5 0 0 0 6.5 23H20v-5"/><path d="M9 8h7M9 12h5"/></svg>',
    sparkles: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/></svg>',
    closeSmall: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18"/></svg>',
    back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"/></svg>',
    cpu: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/></svg>'
  };

  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function numOr(value, fallback) { const n = Number(value); return Number.isFinite(n) ? n : fallback; }

  function t(key, vars) {
    const dict = (window.I18N && window.I18N[state.uiLang]) || window.I18N.en;
    let str = (dict && dict[key]) || window.I18N.en[key] || key;
    if (vars) {
      for (const k of Object.keys(vars)) str = str.split('{' + k + '}').join(String(vars[k]));
    }
    return str;
  }

  function formatClock(sec) {
    if (sec == null || !isFinite(sec) || sec < 0) return t('file.unknownDuration');
    const total = Math.floor(sec + 1e-6);
    const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), s = total % 60;
    const mm = String(m).padStart(2, '0'), ss = String(s).padStart(2, '0');
    return h > 0 ? `${h}:${mm}:${ss}` : `${m}:${ss}`;
  }

  function formatSeconds(sec) {
    if (sec == null || !isFinite(sec) || sec < 0) return '--';
    if (sec < 10) return `${sec.toFixed(1)}s`;
    return formatClock(sec);
  }

  function formatSrtTime(sec) {
    const totalMs = Math.max(0, Math.round((Number(sec) || 0) * 1000));
    const h = Math.floor(totalMs / 3600000), m = Math.floor((totalMs % 3600000) / 60000), s = Math.floor((totalMs % 60000) / 1000), ms = totalMs % 1000;
    return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')},${String(ms).padStart(3, '0')}`;
  }

  function formatBytes(bytes) {
    if (bytes == null || !isFinite(bytes) || bytes < 0) return '—';
    if (bytes < 1024) return `${bytes} B`;
    const units = ['KB', 'MB', 'GB', 'TB'];
    let v = bytes / 1024, i = 0;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return `${v >= 100 ? v.toFixed(0) : v.toFixed(1)} ${units[i]}`;
  }

  const RTL_RE = /[\u0590-\u05FF\u0600-\u06FF\u0700-\u074F\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]/;
  function hasRtl(text) { return RTL_RE.test(text || ''); }

  function baseName(name) {
    const n = String(name || 'transcript');
    const i = n.lastIndexOf('.');
    return i > 0 ? n.slice(0, i) : n;
  }

  function setRangeFill(el) {
    if (!el) return;
    const min = Number(el.min), max = Number(el.max), v = Number(el.value);
    el.style.setProperty('--fill', `${max > min ? ((v - min) / (max - min)) * 100 : 0}%`);
  }

  function langLabel(code) {
    const c = code === 'fa' || code === 'en' ? code : 'auto';
    return t('lang.short.' + c);
  }

  function errorMessage(code, message, status) {
    const key = 'err.' + code;
    const dict = (window.I18N && window.I18N[state.uiLang]) || window.I18N.en;
    const base = dict[key] || window.I18N.en[key];
    if (base) {
      if (code === 'http') return t('err.http', { status: status || '?' });
      return message ? `${base} ${t('err.details', { msg: message })}` : base;
    }
    if (message) return message;
    if (status) return t('err.http', { status });
    return t('err.generic');
  }

  class ApiError extends Error {
    constructor(code, message, status) { super(message || code || 'error'); this.code = code; this.status = status; }
  }
  function detailMessage(err) {
    if (err instanceof ApiError) return errorMessage(err.code, err.message, err.status);
    if (err && err.message) return err.message;
    return String(err);
  }
  async function safeJson(res) { try { return await res.json(); } catch (_) { return null; } }
  function apiErrorFrom(res, data) {
    if (data && data.error) return new ApiError(data.error.code || 'http', data.error.message || '', res.status);
    return new ApiError('http', '', res.status);
  }

  // ------------------------------------------------------------------ state

  const STORAGE_KEY = 'tinyasr-studio-v1';
  function loadSaved() { try { return JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}') || {}; } catch (_) { return {}; } }

  const saved = loadSaved();
  const state = {
    uiLang: saved.uiLang === 'fa' ? 'fa' : 'en',
    theme: saved.theme === 'light' ? 'light' : 'dark',
    health: null,
    file: null,
    upload: { xhr: null, active: false, pct: 0, name: '' },
    urlBusy: false,
    urlError: null, // { code, message } - re-rendered so it follows the UI language toggle
    mode: 'batch', // 'batch' | 'live' | 'vocab'
    settings: {
      lang: ['auto', 'en', 'fa'].includes(saved.lang) ? saved.lang : 'auto',
      formats: {
        txt: !(saved.formats && saved.formats.txt === false),
        srt: !(saved.formats && saved.formats.srt === false),
        json: !(saved.formats && saved.formats.json === false)
      },
      threads: Number.isFinite(Number(saved.threads)) && Number(saved.threads) > 0 ? Number(saved.threads) : null,
      beam: [1, 2, 4].includes(Number(saved.beam)) ? Number(saved.beam) : 4,
      paragraphs: saved.paragraphs !== false,
      outputDir: typeof saved.outputDir === 'string' && saved.outputDir.trim() ? saved.outputDir.trim() : 'output/ui',
      autoPauseLookup: saved.autoPauseLookup !== false,
      translationMode: saved.translationMode === 'offline' ? 'offline' : 'online',
      translationEngine: saved.translationEngine === 'nllb-200-distilled-600M' ? 'nllb-200-distilled-600M' : 'marian-en-fa',
      translationFallback: saved.translationFallback === true,
      ollamaModel: typeof saved.ollamaModel === 'string' ? saved.ollamaModel : ''
    },
    detected: null,
    batch: { jobId: null, status: 'idle', snap: null, result: null, tab: null, es: null, reconnecting: false },
    live: {
      ws: null, wsState: 'idle', wsError: null, ready: null, finished: false, hasPlayed: false,
      language: null, cues: [], partial: { open: [], tail: [] }, partialText: '', activeIdx: -2,
      overlayText: '', overlayDir: null, overlayCueStart: null, lastPartialStart: null,
      playerKind: null, srcKey: '', fallbackAudio: false, mediaError: false, banner: false,
      ticker: null, reconnectTimer: null, duration: 0,
      overlaySize: clamp(Math.round(numOr(saved.overlaySize, 28)), 16, 56),
      overlayBackdrop: clamp(Math.round(numOr(saved.overlayBackdrop, 55)), 0, 90),
      overlayPos: (saved.overlayPos && Number.isFinite(Number(saved.overlayPos.x)) && Number.isFinite(Number(saved.overlayPos.y)))
        ? { x: clamp(Number(saved.overlayPos.x), 0, 1), y: clamp(Number(saved.overlayPos.y), 0, 1) }
        : null,
      vizRaf: 0, audioCtx: null, analyser: null, srcNode: null, vizData: null,
      // smart auto-scroll
      autoScroll: true, progUntil: 0, scrollRaf: 0, lastScrollTop: 0, fsTimer: null,
      isProgrammaticScroll: false, progTimer: null, pointerScrolling: false,
      userScrolling: false, userScrollTimer: null,
      streamWarning: null
    },
    ollama: { status: null, loading: false, reqId: 0, checkedAt: 0 },
    translate: { status: null, loading: false, reqId: 0, error: null },
    electron: { windowFullscreen: false, picking: false },
    lookupStack: [],
    lookup: {
      open: false, loading: false, saving: false, query: '', context: '', contextTime: '', source: '',
      data: null, error: null, saved: false, reqId: 0, controller: null,
      anchorEl: null, rect: null, attemptingAudio: null
    },
    ai: {
      open: false, word: '', context: '', contextTime: '', source: '', mode: null,
      messages: [], streaming: false, controller: null, reqId: 0, renderRaf: 0
    },
    vocab: {
      items: [], total: 0, stats: { all: 0, words: 0, phrases: 0 }, q: '', filter: 'all',
      loading: false, loaded: false, error: null, reqId: 0, searchTimer: null
    },
    temp: { data: null, cleaning: false, timer: null, reqId: 0 }
  };

  function saveState() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({
        uiLang: state.uiLang, theme: state.theme,
        lang: state.settings.lang, formats: state.settings.formats, threads: state.settings.threads,
        beam: state.settings.beam, paragraphs: state.settings.paragraphs, outputDir: state.settings.outputDir,
        autoPauseLookup: state.settings.autoPauseLookup,
        translationMode: state.settings.translationMode,
        translationEngine: state.settings.translationEngine,
        translationFallback: state.settings.translationFallback,
        ollamaModel: state.settings.ollamaModel,
        overlaySize: state.live.overlaySize, overlayBackdrop: state.live.overlayBackdrop,
        overlayPos: state.live.overlayPos
      }));
    } catch (_) { /* storage may be unavailable */ }
  }

  // element handles
  const videoEl = $('#video-el');
  const audioEl = $('#audio-el');
  const fileInput = $('#file-input');
  const uploadCard = $('#upload-card');
  const playerShell = $('#player-shell');

  function activePlayer() {
    if (state.live.playerKind === 'video') return videoEl;
    if (state.live.playerKind === 'audio') return audioEl;
    return null;
  }

  // ------------------------------------------------------------------ toasts

  function toast(message, kind = 'info') {
    const stack = $('#toast-stack');
    if (!stack) return;
    const el = document.createElement('div');
    el.className = `toast ${kind}`;
    const icon = kind === 'success' ? ICON.checkCircle : (kind === 'error' ? ICON.alert : ICON.info);
    el.innerHTML = `${icon}<span>${esc(message)}</span>`;
    stack.appendChild(el);
    while (stack.children.length > 4) stack.removeChild(stack.firstElementChild);
    setTimeout(() => { el.classList.add('hide'); setTimeout(() => el.remove(), 300); }, 3200);
  }

  // ------------------------------------------------------------------ i18n / theme

  function applyStaticI18n() {
    document.documentElement.lang = state.uiLang;
    document.documentElement.dir = state.uiLang === 'fa' ? 'rtl' : 'ltr';
    document.title = t('app.title');
    $$('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
    $$('[data-i18n-title]').forEach((el) => { el.title = t(el.dataset.i18nTitle); });
    $$('[data-i18n-aria]').forEach((el) => { el.setAttribute('aria-label', t(el.dataset.i18nAria)); });
    $$('[data-i18n-placeholder]').forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
    $$('#ui-lang-switch .lang-btn').forEach((btn) => {
      const active = btn.dataset.uilang === state.uiLang;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', String(active));
    });
  }

  function applyTheme() {
    document.documentElement.dataset.theme = state.theme;
    const btn = $('#theme-toggle');
    const key = state.theme === 'dark' ? 'header.theme.toLight' : 'header.theme.toDark';
    btn.title = t(key);
    btn.setAttribute('aria-label', t(key));
  }

  function setUiLang(lang) {
    if (lang !== 'en' && lang !== 'fa') return;
    if (state.uiLang === lang) return;
    state.uiLang = lang;
    saveState();
    applyStaticI18n();
    applyTheme();
    renderAll();
  }

  function toggleTheme() {
    state.theme = state.theme === 'dark' ? 'light' : 'dark';
    saveState();
    applyTheme();
    drawViz();
  }

  function renderAll() {
    mountOverlayPanels();
    renderHeaderExtras();
    renderModeVisibility();
    renderUploadState();
    renderFileCard();
    renderSettings();
    renderTranslateSettings();
    renderOllamaSettings();
    renderBatch();
    renderLive();
    renderTranscript();
    renderVocab();
    renderVocabBadge();
    renderTemp();
    applyOverlayStyle();
    updateOverlay(true);
    applyOverlayPosition();
    updateFullscreenButton();
    updateJumpButton();
    renderLookupPopover();
    renderAiTutor();
  }

  function renderHeaderExtras() {
    const pill = $('#cpu-pill');
    if (state.health) {
      pill.hidden = false;
      pill.textContent = t('header.cores', { n: state.health.cpu_count });
    } else {
      pill.hidden = true;
    }
  }

  // ------------------------------------------------------------------ mode tabs

  function renderModeVisibility() {
    const mode = state.mode;
    $$('#mode-tabs .mode-tab').forEach((tab) => {
      const active = tab.dataset.mode === mode;
      tab.classList.toggle('active', active);
      tab.setAttribute('aria-selected', String(active));
    });
    $('#batch-panel').hidden = mode !== 'batch';
    $('#live-panel').hidden = mode !== 'live';
    $('#vocab-panel').hidden = mode !== 'vocab';
    $$('.batch-only').forEach((el) => { el.hidden = mode !== 'batch'; });
    $$('.live-only').forEach((el) => { el.hidden = mode !== 'live'; });
    document.body.dataset.mode = mode;
    if (typeof syncElectronFullscreen === 'function') syncElectronFullscreen();
  }

  function setMode(mode) {
    if (!['batch', 'live', 'vocab'].includes(mode) || mode === state.mode) return;
    const prev = state.mode;
    closeLookup();
    if (mode === 'batch') {
      // Leaving Live (directly or via Vocabulary) fully tears the session down.
      if (isFullscreen()) toggleFullscreen(false);
      teardownLive();
    } else if (prev === 'live' && mode === 'vocab') {
      // Vocabulary: keep the live session alive in the background, just pause playback.
      if (isFullscreen()) toggleFullscreen(false);
      pauseLiveInBackground();
    }
    state.mode = mode;
    mountOverlayPanels();
    renderModeVisibility();
    renderSettings();
    renderBatch();
    renderLive();
    if (mode === 'live' && state.file) ensureLive();
    if (mode === 'vocab') loadVocab();
    scheduleTempRefresh();
  }

  function pauseLiveInBackground() {
    stopTicker();
    const p = activePlayer();
    if (p && !p.paused && !p.ended) { try { p.pause(); } catch (_) { /* ignore */ } }
  }

  // ------------------------------------------------------------------ upload / file card

  function onFileReady(file) {
    closeLookup();
    state.urlError = null;
    teardownLive();
    closeBatchStream();
    resetBatchState();
    state.file = file;
    state.detected = null;
    state.live.reconnectTimer && clearTimeout(state.live.reconnectTimer);
    renderAll();
    if (state.mode === 'live') ensureLive();
    scheduleTempRefresh();
  }

  // Delete a previous media file (and its temp folder) on the server. Retries briefly when the
  // old live socket has not finished closing yet.
  async function deleteMediaFile(id, attempt = 0, force = false) {
    if (!id) return;
    let res = null;
    try {
      const url = force
        ? `/api/media/${encodeURIComponent(id)}?force=1`
        : `/api/files/${encodeURIComponent(id)}`;
      res = await fetch(url, { method: 'DELETE' });
    } catch (_) {
      if (attempt < 3) setTimeout(() => { deleteMediaFile(id, attempt + 1, force); }, 500);
      return;
    }
    if (res.ok || res.status === 404) {
      // Reflect freed bytes right away, then refresh once more after the server settles.
      scheduleTempRefresh(0);
      try { await refreshTempStatus(); } catch (_) { /* ignore */ }
      scheduleTempRefresh(250);
      return;
    }
    // 409 = the old live socket/job has not released the media yet; retry briefly.
    if (res.status === 409 && attempt < 10) {
      setTimeout(() => { deleteMediaFile(id, attempt + 1, force); }, 400);
    } else if (attempt >= 10) {
      // Last resort: ask the session-close hook to force-cancel and purge every non-active file.
      try {
        const keep = state.file && state.file.id !== id ? [state.file.id] : [];
        await fetch('/api/session/close', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ keep }) });
        scheduleTempRefresh(0);
        refreshTempStatus();
      } catch (_) { /* ignore */ }
    }
  }

  // A new file/URL replaces the previous one: drop the old file's temp folder right away.
  function adoptNewFile(file, prevId) {
    onFileReady(file);
    if (prevId && prevId !== file.id) deleteMediaFile(prevId, 0, true);
  }

  function resetBatchState() {
    state.batch = { jobId: null, status: 'idle', snap: null, result: null, tab: null, es: null, reconnecting: false };
  }

  function hasElectronBridge() {
    return !!(window.electronAPI && window.electronAPI.isElectron);
  }

  // Electron zero-copy path: register a real file path on disk (no upload into tmp/).
  async function adoptLocalPath(localPath, prevId) {
    if (!localPath) return false;
    state.urlBusy = true;
    renderUploadState();
    renderSettings();
    let err = null;
    let newFile = null;
    const hadFile = !!state.file;
    try {
      const res = await fetch('/api/local-file', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: localPath, replace: prevId || null })
      });
      const data = await safeJson(res);
      if (!res.ok) throw apiErrorFrom(res, data);
      newFile = data && data.file;
      if (!newFile || !newFile.id) throw new ApiError('invalid_local_path', '', res.status);
    } catch (e) {
      err = e instanceof ApiError ? { code: e.code, message: e.message || '' } : { code: 'network', message: '' };
    }
    state.urlBusy = false;
    if (newFile) {
      state.urlError = null;
      adoptNewFile(newFile, prevId);
      return true;
    }
    state.urlError = err;
    renderAll();
    if (hadFile) toast(errorMessage(err.code, err.message), 'error');
    return false;
  }

  async function pickLocalFileElectron() {
    const api = window.electronAPI;
    if (!api || typeof api.pickMediaFile !== 'function') return false;
    if (state.upload.active || state.urlBusy || isBatchBusy() || state.electron.picking) return true;
    state.electron.picking = true;
    let picked = null;
    try { picked = await api.pickMediaFile(); } catch (_) { picked = null; }
    state.electron.picking = false;
    if (!picked || picked.canceled || !picked.path) return true;
    const prevId = state.file ? state.file.id : null;
    await adoptLocalPath(picked.path, prevId);
    return true;
  }

  function uploadFile(file) {
    if (!file || state.upload.active) return;
    const match = String(file.name || '').match(/\.[^.]+$/);
    const ext = match ? match[0].toLowerCase() : '';
    const allowed = state.health ? new Set([...(state.health.video_ext || []), ...(state.health.audio_ext || [])]) : null;
    if (allowed && allowed.size && !allowed.has(ext)) {
      toast(`${errorMessage('unsupported_format')} (${file.name})`, 'error');
      return;
    }
    if (!file.size) { toast(t('upload.empty'), 'error'); return; }
    if (state.urlBusy) return;

    const prevId = state.file ? state.file.id : null;
    const xhr = new XMLHttpRequest();
    state.upload = { xhr: xhr, active: true, pct: 0, name: file.name };
    setUrlError(null);
    renderUploadState();
    renderFileCard();
    renderSettings();

    const fail = (message) => {
      if (state.upload.xhr !== xhr) return;
      state.upload.active = false; state.upload.xhr = null; state.upload.pct = 0;
      renderAll();
      toast(message || t('upload.failed'), 'error');
    };

    const qs = `name=${encodeURIComponent(file.name)}` + (prevId ? `&replace=${encodeURIComponent(prevId)}` : '');
    xhr.open('POST', `/api/files?${qs}`);
    xhr.setRequestHeader('Content-Type', 'application/octet-stream');
    xhr.upload.onprogress = (e) => {
      if (state.upload.xhr !== xhr) return;
      if (e.lengthComputable) {
        state.upload.pct = Math.round((e.loaded / e.total) * 100);
        updateUploadProgressUI();
      }
    };
    xhr.onload = () => {
      if (state.upload.xhr !== xhr) return;
      if (xhr.status >= 200 && xhr.status < 300) {
        let data = null;
        try { data = JSON.parse(xhr.responseText); } catch (_) { data = null; }
        state.upload.active = false; state.upload.xhr = null; state.upload.pct = 0;
        if (data && data.file) {
          adoptNewFile(data.file, prevId);
        } else {
          renderAll();
          toast(t('upload.failed'), 'error');
        }
      } else {
        let err = null;
        try { err = JSON.parse(xhr.responseText).error; } catch (_) { err = null; }
        state.upload.active = false; state.upload.xhr = null; state.upload.pct = 0;
        renderAll();
        toast(err ? errorMessage(err.code, err.message, xhr.status) : t('upload.failed'), 'error');
      }
    };
    xhr.onerror = () => fail(t('upload.failed'));
    xhr.onabort = () => fail(null);
    xhr.send(file);
  }

  function updateUploadProgressUI() {
    const u = state.upload;
    $('#upload-progress-text').textContent = t('upload.uploading', { name: u.name, pct: u.pct });
    $('#upload-progress-fill').style.width = `${clamp(u.pct, 0, 100)}%`;
  }

  function setUrlError(code, message) {
    state.urlError = code ? { code: code, message: message || '' } : null;
    renderUrlError();
  }

  function renderUrlError() {
    const el = $('#url-error');
    if (!el) return;
    const err = state.urlError;
    el.hidden = !err;
    el.textContent = err ? errorMessage(err.code, err.message) : '';
  }

  function renderUploadState() {
    const u = state.upload;
    const busy = u.active || state.urlBusy;
    renderUrlError();
    $('#upload-progress').hidden = !u.active;
    $('#dropzone').hidden = busy || !!state.file;
    $('#file-card').hidden = busy || !state.file;
    const urlBox = $('#url-box');
    if (urlBox) urlBox.hidden = busy || !!state.file;
    const urlInput = $('#url-input'), urlBtn = $('#btn-load-url');
    if (urlInput) urlInput.disabled = state.urlBusy;
    if (urlBtn) {
      urlBtn.disabled = state.urlBusy;
      urlBtn.classList.toggle('is-busy', state.urlBusy);
      const label = urlBtn.querySelector('.btn-label');
      if (label) label.textContent = state.urlBusy ? t('url.loading') : t('url.button');
      const spinner = $('#url-spinner'), icon = urlBtn.querySelector('.url-btn-icon');
      if (spinner) spinner.hidden = !state.urlBusy;
      if (icon) icon.hidden = state.urlBusy;
    }
    uploadCard.classList.toggle('has-file', !!state.file && !busy);
    if (u.active) updateUploadProgressUI();
  }

  async function loadDirectUrl() {
    if (state.upload.active || state.urlBusy || isBatchBusy()) return;
    const input = $('#url-input');
    const url = (input.value || '').trim();
    if (!url) {
      setUrlError('invalid_url', '');
      input.focus();
      return;
    }
    setUrlError(null);
    const prevId = state.file ? state.file.id : null;
    state.urlBusy = true;
    renderUploadState();
    renderSettings();
    let err = null;
    let newFile = null;
    try {
      const res = await fetch('/api/url', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url, replace: prevId || null })
      });
      const data = await safeJson(res);
      if (!res.ok) throw apiErrorFrom(res, data);
      newFile = data && data.file;
      if (!newFile || !newFile.id) throw new ApiError('invalid_url', '', res.status);
    } catch (e) {
      err = e instanceof ApiError ? { code: e.code, message: e.message || '' } : { code: 'network', message: '' };
    }
    state.urlBusy = false;
    if (newFile) {
      input.value = '';
      adoptNewFile(newFile, prevId);
      return;
    }
    state.urlError = err;
    renderAll();
  }

  function computeFileLangBadge() {
    const sel = state.settings.lang;
    const det = state.detected;
    const title = ` title="${esc(t('file.langTitle'))}"`;
    if (sel === 'auto') {
      if (det && det.lang) {
        const fallback = det.source === 'tinylid_fallback';
        const prob = det.prob != null ? Math.round(Number(det.prob) * 100) : null;
        let label;
        if (fallback) label = t('file.langDetectedNoProb', { lang: langLabel(det.lang), source: t('file.langFallback') });
        else if (prob != null) label = t('file.langDetected', { lang: langLabel(det.lang), prob: prob });
        else label = t('file.langDetectedNoProb', { lang: langLabel(det.lang), source: t('file.langTinylid') });
        return `<span class="badge lang ${fallback ? 'fallback' : 'detected'}"${title}><span class="lang-dot"></span>${esc(label)}</span>`;
      }
      return `<span class="badge lang"${title}><span class="lang-dot"></span>${esc(t('file.langAutoPending'))}</span>`;
    }
    return `<span class="badge lang"${title}><span class="lang-dot"></span>${esc(t('file.langSelected', { lang: langLabel(sel) }))}</span>`;
  }

  function renderFileCard() {
    const f = state.file;
    const card = $('#file-card');
    if (!f) { card.hidden = true; return; }
    $('#file-name').textContent = f.name;
    $('#file-name').title = f.name;
    $('#file-icon').innerHTML = f.kind === 'video' ? ICON.video : ICON.audio;
    const kindLabel = t(f.kind === 'video' ? 'file.kind.video' : 'file.kind.audio');
    const kindTitle = t(f.kind === 'video' ? 'file.kind.videoTitle' : 'file.kind.audioTitle');
    const isUrl = f.source === 'url';
    const isLocal = f.source === 'local';
    const sizeBadge = isUrl
      ? `<span class="badge direct" dir="auto" title="${esc(t('url.badgeTitle'))} — ${esc(f.url || '')}">${ICON.link}${esc(t('url.badge'))}</span>`
      : isLocal
        ? `<span class="badge direct local" dir="auto" title="${esc(t('file.localBadgeTitle'))}">${ICON.folder}${esc(t('file.localBadge'))} · ${esc(formatBytes(f.size))}</span>`
        : `<span class="badge numeric" dir="ltr" title="${esc(t('file.sizeTitle'))}">${esc(formatBytes(f.size))}</span>`;
    const badges = [
      `<span class="badge format" dir="ltr" title="${esc(t('file.formatTitle'))}">${esc((f.ext || '').replace('.', '').toUpperCase() || 'FILE')}</span>`,
      `<span class="badge ${f.kind === 'video' ? 'kind-video' : 'kind-audio'}" title="${esc(kindTitle)}">${f.kind === 'video' ? ICON.videoSmall : ICON.audioSmall}${esc(kindLabel)}</span>`,
      `<span class="badge numeric" dir="ltr" title="${esc(t('file.durationTitle'))}">${ICON.clock}${esc(formatClock(f.duration))}</span>`,
      sizeBadge,
      computeFileLangBadge()
    ];
    $('#file-badges').innerHTML = badges.join('');
    const busy = isBatchBusy();
    $('#btn-change-file').disabled = busy;
    $('#btn-remove-file').disabled = busy;
    renderUploadState();
  }

  async function removeFile() {
    if (!state.file || isBatchBusy()) return;
    const id = state.file.id;
    // 1) close popovers + any live WebSocket, 2) pause and release <video>/<audio> file handles.
    closeLookup();
    closeAiTutor();
    if (isFullscreen()) toggleFullscreen(false);
    teardownLive();
    try { videoEl.pause(); } catch (_) { /* ignore */ }
    try { audioEl.pause(); } catch (_) { /* ignore */ }
    try { videoEl.removeAttribute('src'); videoEl.srcObject = null; videoEl.load(); } catch (_) { /* ignore */ }
    try { audioEl.removeAttribute('src'); audioEl.srcObject = null; audioEl.load(); } catch (_) { /* ignore */ }
    closeBatchStream();
    resetBatchState();
    state.file = null;
    state.detected = null;
    setUrlError(null);
    renderAll();
    scheduleTempRefresh(0);
    // 3) force-delete via /api/media/{id}?force=1 (cancels ffmpeg/jobs, releases handles, retries Windows locks)
    await deleteMediaFile(id, 0, true);
    // 4) show freed space immediately in the temp-usage badge
    await refreshTempStatus();
    renderTemp();
    toast(t('toast.fileRemoved'), 'info');
  }

  // ------------------------------------------------------------------ settings

  function isBatchBusy() {
    return ['starting', 'queued', 'running'].includes(state.batch.status);
  }

  function renderSettings() {
    const s = state.settings, h = state.health, batchBusy = isBatchBusy();

    const langSel = $('#lang-select');
    if (langSel.value !== s.lang) langSel.value = s.lang;
    langSel.disabled = batchBusy;

    $$('#format-grid input[data-format]').forEach((cb) => {
      cb.checked = !!s.formats[cb.dataset.format];
      cb.disabled = batchBusy;
    });
    const dir = $('#output-dir');
    if (document.activeElement !== dir && dir.value !== s.outputDir) dir.value = s.outputDir;
    dir.disabled = batchBusy;

    const maxT = h ? h.max_threads : 12;
    const rec = h ? h.recommended_threads : (s.threads || 4);
    const threads = clamp(s.threads || rec, 1, maxT);
    const tr = $('#threads-range');
    tr.min = '1'; tr.max = String(maxT); tr.value = String(threads); tr.disabled = batchBusy;
    setRangeFill(tr);
    $('#threads-value').textContent = t('controls.threadsValue', { n: threads });
    $('#threads-recommended').textContent = t('controls.recommended', { n: rec });
    $('#threads-max').textContent = String(maxT);

    $$('#beam-seg .seg-btn').forEach((b) => {
      b.classList.toggle('active', Number(b.dataset.beam) === s.beam);
      b.disabled = batchBusy;
    });
    const para = $('#para-toggle');
    para.checked = !!s.paragraphs;
    para.disabled = batchBusy;
    const autoPause = $('#auto-pause-toggle');
    if (autoPause) autoPause.checked = !!s.autoPauseLookup;

    // action buttons
    const fmtsCount = Object.values(s.formats).filter(Boolean).length;
    const canStart = !!state.file && fmtsCount > 0 && !batchBusy;
    const startBtn = $('#btn-start');
    startBtn.hidden = batchBusy;
    startBtn.disabled = !canStart;
    const cancelBtn = $('#btn-cancel');
    cancelBtn.hidden = !batchBusy;
    const cancelRequested = !!(state.batch.snap && state.batch.snap.cancel_requested);
    cancelBtn.disabled = state.batch.status === 'starting' || cancelRequested;
    $('#btn-cancel-label').textContent = cancelRequested ? t('action.cancelling') : t('action.cancel');
    const hint = $('#start-hint');
    hint.hidden = batchBusy || canStart;
    hint.textContent = t('action.startDisabledHint');
  }

  function onLanguageChanged() {
    const sel = $('#lang-select');
    state.settings.lang = ['auto', 'en', 'fa'].includes(sel.value) ? sel.value : 'auto';
    state.detected = null;
    saveState();
    renderFileCard();
    if (state.mode === 'live' && state.file) reconnectLive();
  }

  function scheduleLiveReconnect() {
    if (state.mode !== 'live' || !state.file) return;
    clearTimeout(scheduleLiveReconnect._timer);
    scheduleLiveReconnect._timer = setTimeout(() => {
      if (state.mode === 'live' && state.file) reconnectLive();
    }, 220);
  }

  // ------------------------------------------------------------------ translation mode (online / offline)

  const TRANSLATE_ERROR_CODES = [
    'local_model_not_downloaded', 'local_deps_missing', 'local_model_load_failed',
    'local_inference_failed', 'local_engine_invalid'
  ];

  const TRANSLATE_ENGINES = ['marian-en-fa', 'nllb-200-distilled-600M'];

  function translationErrorText(code, modelLabel) {
    const key = 'translate.err.' + (TRANSLATE_ERROR_CODES.includes(code) ? code : 'offline_failed');
    return t(key, { model: modelLabel || 'Marian EN-FA' });
  }

  function translateEngineLabel(engine) {
    return engine === 'nllb-200-distilled-600M' ? 'NLLB-200 600M' : 'Marian EN-FA';
  }

  function translateDeviceLabel(status) {
    return (status && status.device_kind === 'gpu') ? t('translate.deviceGpu') : t('translate.deviceCpu');
  }

  function translationSelectValue() {
    const mode = state.settings.translationMode === 'offline' ? 'offline' : 'online';
    const engine = TRANSLATE_ENGINES.includes(state.settings.translationEngine) ? state.settings.translationEngine : 'marian-en-fa';
    return mode === 'offline' ? `offline:${engine}` : 'online';
  }

  function setTranslationChoice(value) {
    const raw = String(value || 'online');
    const offline = raw.startsWith('offline:');
    const requestedEngine = offline ? raw.slice('offline:'.length) : state.settings.translationEngine;
    const nextEngine = TRANSLATE_ENGINES.includes(requestedEngine) ? requestedEngine : 'marian-en-fa';
    const nextMode = offline ? 'offline' : 'online';
    const currentValue = translationSelectValue();
    const nextValue = offline ? `offline:${nextEngine}` : 'online';
    if (nextValue === currentValue) return;
    const engineChanged = offline && nextEngine !== state.settings.translationEngine;
    state.settings.translationMode = nextMode;
    state.settings.translationEngine = nextEngine;
    saveState();
    if (engineChanged || nextMode !== 'online') {
      // Never show the other engine's cached status after switching.
      state.translate.status = null;
      state.translate.error = null;
    }
    renderTranslateSettings();
    if (nextMode === 'offline') refreshTranslateStatus();
  }

  function setTranslationMode(mode) {
    if (mode === 'offline') {
      const engine = TRANSLATE_ENGINES.includes(state.settings.translationEngine) ? state.settings.translationEngine : 'marian-en-fa';
      setTranslationChoice(`offline:${engine}`);
    } else {
      setTranslationChoice('online');
    }
  }

  async function refreshTranslateStatus() {
    const T = state.translate;
    const reqId = ++T.reqId;
    const engine = state.settings.translationEngine;
    T.loading = true;
    renderTranslateSettings();
    try {
      const res = await fetch(`/api/translate/status?engine=${encodeURIComponent(engine)}`);
      const data = await safeJson(res);
      if (reqId !== T.reqId) return;
      if (res.ok && data) {
        T.status = data;
        T.error = null;
      } else {
        T.error = apiErrorFrom(res, data);
      }
    } catch (err) {
      if (reqId !== T.reqId) return;
      T.error = err;
    }
    if (reqId !== T.reqId) return;
    T.loading = false;
    renderTranslateSettings();
  }

  function translateActionButtonsHtml() {
    return `<div class="translate-error-actions">
      <button type="button" class="btn btn-ghost btn-sm" data-translate-action="refresh">${esc(t('translate.checkAgain'))}</button>
      <button type="button" class="btn btn-ghost btn-sm" data-translate-action="online">${esc(t('translate.switchOnline'))}</button>
    </div>`;
  }

  function renderTranslateSettings() {
    const mode = state.settings.translationMode === 'offline' ? 'offline' : 'online';
    const engine = TRANSLATE_ENGINES.includes(state.settings.translationEngine) ? state.settings.translationEngine : 'marian-en-fa';
    const select = $('#translation-mode-select');
    const selectValue = translationSelectValue();
    if (select && select.value !== selectValue) select.value = selectValue;
    const fallbackRow = $('#translate-fallback-row');
    const fallbackToggle = $('#translate-fallback-toggle');
    if (fallbackRow) fallbackRow.hidden = mode !== 'offline';
    if (fallbackToggle) fallbackToggle.checked = !!state.settings.translationFallback;
    const badge = $('#translate-status-badge');
    const badgeText = $('#translate-status-text');
    const hint = $('#translate-hint');
    const errorBox = $('#translate-error');
    if (!badge || !badgeText) return;
    if (mode === 'online') {
      badge.className = 'translate-badge online';
      badgeText.textContent = t('translate.statusOnline');
      if (hint) hint.textContent = t('translate.hintOnline');
      if (errorBox) { errorBox.hidden = true; errorBox.innerHTML = ''; }
      return;
    }
    const T = state.translate;
    const st = T.status;
    const engineModelLabel = (st && st.label) || translateEngineLabel(engine);
    if (hint) hint.textContent = t(engine === 'nllb-200-distilled-600M' ? 'translate.hintOfflineNllb' : 'translate.hintOfflineMarian');
    let statusClass = 'checking';
    let badgeLabel = t('translate.statusChecking');
    let noticeHtml = '';
    let noticeWarn = false;
    if (st) {
      const status = String(st.status || '');
      if (status === 'loaded') {
        statusClass = 'loaded';
        badgeLabel = t('translate.statusLoaded', { device: translateDeviceLabel(st) });
      } else if (status === 'ready') {
        statusClass = 'ready';
        badgeLabel = t('translate.statusReady');
      } else if (status === 'not_downloaded') {
        statusClass = 'not_downloaded';
        badgeLabel = t('translate.statusNotDownloaded');
        const allow = !!st.allow_download;
        noticeWarn = allow;
        const msgKey = allow ? 'translate.notDownloadedHint' : 'translate.notDownloadedNoDownloadHint';
        noticeHtml = `<div>${esc(t(msgKey, { model: engineModelLabel }))}</div>`
          + (st.error ? `<div class="translate-error-detail">${esc(st.error)}</div>` : '')
          + translateActionButtonsHtml();
      } else if (status === 'deps_missing') {
        statusClass = 'deps_missing';
        badgeLabel = t('translate.statusDepsMissing');
        const missing = Array.isArray(st.missing_dependencies) && st.missing_dependencies.length
          ? st.missing_dependencies.join(', ') : 'torch, transformers, sentencepiece';
        noticeHtml = `<div>${esc(t('translate.depsMissingHint', { packages: missing }))}</div>`
          + (st.error ? `<div class="translate-error-detail">${esc(st.error)}</div>` : '')
          + translateActionButtonsHtml();
      } else {
        statusClass = 'error';
        badgeLabel = t('translate.statusError');
        const code = st.error_code || 'offline_failed';
        noticeHtml = `<div>${esc(translationErrorText(code, engineModelLabel))}</div>`
          + (st.error ? `<div class="translate-error-detail">${esc(st.error)}</div>` : '')
          + translateActionButtonsHtml();
      }
    } else if (T.error) {
      statusClass = 'error';
      badgeLabel = t('translate.statusError');
      noticeHtml = `<div>${esc(T.error instanceof ApiError ? detailMessage(T.error) : translationErrorText('offline_failed', engineModelLabel))}</div>`
        + `<div class="translate-error-actions"><button type="button" class="btn btn-ghost btn-sm" data-translate-action="refresh">${esc(t('translate.checkAgain'))}</button></div>`;
    } else if (T.loading) {
      statusClass = 'checking';
      badgeLabel = t('translate.statusChecking');
    }
    badge.className = 'translate-badge ' + statusClass;
    badgeText.textContent = badgeLabel;
    if (errorBox) {
      if (noticeHtml) {
        errorBox.className = 'translate-error' + (noticeWarn ? ' is-warn' : '');
        errorBox.innerHTML = noticeHtml;
        errorBox.hidden = false;
      } else {
        errorBox.hidden = true;
        errorBox.innerHTML = '';
      }
    }
  }

  // ------------------------------------------------------------------ batch: streaming + rendering

  function closeBatchStream() {
    const b = state.batch;
    if (b.es) { try { b.es.close(); } catch (_) { /* ignore */ } b.es = null; }
    b.reconnecting = false;
  }

  async function startBatch() {
    if (!state.file || isBatchBusy()) return;
    const formats = ['txt', 'srt', 'json'].filter((k) => state.settings.formats[k]);
    if (!formats.length) { toast(t('err.no_formats_selected'), 'error'); return; }
    const threads = state.settings.threads || (state.health ? state.health.recommended_threads : 4);
    const payload = {
      file_id: state.file.id,
      lang: state.settings.lang,
      formats: formats,
      beam: state.settings.beam,
      threads: threads,
      paragraphs: !!state.settings.paragraphs,
      output_dir: state.settings.outputDir.trim() || 'output/ui'
    };
    closeBatchStream();
    state.batch = { jobId: null, status: 'starting', snap: null, result: null, tab: null, es: null, reconnecting: false };
    renderBatch(); renderSettings();
    try {
      const res = await fetch('/api/batch', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      const data = await safeJson(res);
      if (!res.ok) throw apiErrorFrom(res, data);
      const job = data && data.job;
      if (!job || !job.id) throw new ApiError('job_start_failed', '', res.status);
      state.batch.jobId = job.id;
      state.batch.snap = job;
      state.batch.status = job.status === 'queued' ? 'queued' : 'running';
      toast(t('toast.jobStarted'), 'success');
      openBatchStream(job.id);
    } catch (err) {
      state.batch.status = 'error';
      state.batch.error = detailMessage(err);
      state.batch.jobId = null;
    }
    renderBatch(); renderSettings(); renderFileCard();
  }

  function openBatchStream(jobId) {
    closeBatchStream();
    const es = new EventSource(`/api/batch/${encodeURIComponent(jobId)}/events`);
    state.batch.es = es;
    es.addEventListener('progress', (ev) => {
      if (state.batch.es !== es) return;
      let snap = null;
      try { snap = JSON.parse(ev.data); } catch (_) { return; }
      applyBatchSnapshot(snap);
    });
    es.addEventListener('end', (ev) => {
      if (state.batch.es !== es) return;
      let info = {};
      try { info = JSON.parse(ev.data); } catch (_) { info = {}; }
      try { es.close(); } catch (_) { /* ignore */ }
      if (state.batch.es === es) state.batch.es = null;
      finalizeBatch(info.status);
    });
    es.onopen = () => {
      if (state.batch.es !== es) return;
      if (state.batch.reconnecting) { state.batch.reconnecting = false; renderBatch(); }
    };
    es.onerror = () => {
      if (state.batch.es !== es) return;
      if (!isBatchBusy()) return;
      state.batch.reconnecting = true;
      renderBatch();
    };
  }

  function applyBatchSnapshot(snap) {
    const b = state.batch;
    if (!snap || (b.jobId && snap.id && snap.id !== b.jobId)) return;
    if (!b.jobId && snap.id) b.jobId = snap.id;
    b.snap = snap;
    b.reconnecting = false;
    if (snap.status === 'done' || snap.status === 'error' || snap.status === 'cancelled') return; // handled by 'end' event
    b.status = snap.status === 'queued' ? 'queued' : 'running';
    if (snap.duration && state.file && Math.abs((Number(state.file.duration) || 0) - snap.duration) > 0.05) {
      state.file.duration = snap.duration;
      renderFileCard();
    }
    if (snap.language && snap.language_source && state.settings.lang === 'auto') {
      const next = { lang: snap.language, prob: snap.lid && snap.lid.used ? snap.lid.probability : null, source: snap.language_source };
      if (!state.detected || state.detected.lang !== next.lang || state.detected.prob !== next.prob) {
        state.detected = next;
        renderFileCard();
      }
    }
    renderBatch();
    renderSettings();
  }

  async function finalizeBatch(statusHint) {
    const b = state.batch;
    if (!b.jobId) { if (statusHint === 'cancelled') { b.status = 'cancelled'; renderBatch(); renderSettings(); } return; }
    try {
      const res = await fetch(`/api/batch/${encodeURIComponent(b.jobId)}`);
      const data = await safeJson(res);
      if (!res.ok) throw apiErrorFrom(res, data);
      const job = data.job;
      b.snap = job;
      b.status = job.status;
      if (job.status === 'done' && data.result) {
        b.result = data.result;
        const fmts = data.result.formats || [];
        b.tab = fmts.includes(b.tab) ? b.tab : (fmts[0] || null);
        const md = data.result.metadata || {};
        if (state.file && md.audio_duration_sec) state.file.duration = md.audio_duration_sec;
        if (md.requested_language === 'auto' && md.language) {
          state.detected = { lang: md.language, prob: md.lid && md.lid.used ? md.lid.probability : null, source: md.language_source || 'tinylid' };
        }
      } else if (job.status === 'error') {
        b.error = job.error || '';
      }
    } catch (err) {
      b.status = 'error';
      b.error = detailMessage(err);
    }
    state.batch.reconnecting = false;
    renderBatch(); renderSettings(); renderFileCard();
    scheduleTempRefresh();
  }

  async function cancelBatch() {
    const b = state.batch;
    if (!b.jobId || !isBatchBusy() || b.status === 'starting') return;
    try {
      const res = await fetch(`/api/batch/${encodeURIComponent(b.jobId)}/cancel`, { method: 'POST' });
      const data = await safeJson(res);
      if (!res.ok) throw apiErrorFrom(res, data);
      if (data && data.job) { b.snap = data.job; }
      toast(t('toast.cancelSent'), 'info');
    } catch (err) {
      toast(detailMessage(err), 'error');
    }
    renderBatch(); renderSettings();
  }

  function previewTail(text, maxLen) {
    const s = String(text || '');
    if (s.length <= maxLen) return s;
    let tail = s.slice(-maxLen);
    const sp = tail.indexOf(' ');
    if (sp > 0 && sp < 40) tail = tail.slice(sp + 1);
    return '… ' + tail;
  }

  function renderBatch() {
    const b = state.batch;
    const status = b.status;
    const busy = isBatchBusy();
    const showResult = status === 'done' && !!b.result;
    $('#batch-idle').hidden = !(status === 'idle');
    $('#batch-running').hidden = !busy;
    $('#batch-result').hidden = !showResult;
    $('#batch-cancelled').hidden = status !== 'cancelled';
    $('#batch-error').hidden = !(status === 'error');

    if (status === 'idle') {
      const hasFile = !!state.file;
      $('#batch-idle-title').textContent = t(hasFile ? 'batch.idleTitle' : 'batch.noFileTitle');
      $('#batch-idle-text').textContent = t(hasFile ? 'batch.idleText' : 'batch.noFileText');
    }

    if (busy) {
      const snap = b.snap || {};
      let stageKey;
      if (status === 'starting') stageKey = 'batch.starting';
      else {
        const st = snap.stage || 'queued';
        stageKey = ['queued', 'extracting', 'preparing', 'detecting', 'loading', 'transcribing'].includes(st) ? `batch.stage.${st}` : 'batch.stage.queued';
      }
      $('#batch-stage-text').textContent = t(stageKey);
      const pct = clamp(Math.round((Number(snap.progress) || 0) * 100), 0, 100);
      $('#batch-pct').textContent = String(pct);
      $('#batch-progress-fill').style.width = `${pct}%`;
      $('#metric-elapsed').textContent = formatSeconds(numOr(snap.elapsed, 0));
      $('#metric-eta').textContent = snap.eta != null && status !== 'starting' ? formatSeconds(snap.eta) : '—';
      $('#metric-speed').textContent = snap.speed ? `${Number(snap.speed).toFixed(1)}×` : '—';
      $('#metric-words').textContent = String(snap.words_count || 0);
      const previewEl = $('#batch-preview');
      const metaEl = $('#preview-meta');
      if (snap.stage === 'transcribing' && snap.duration) {
        metaEl.textContent = t('batch.previewMeta', {
          words: snap.words_count || 0,
          pos: formatClock(snap.position || 0),
          dur: formatClock(snap.duration)
        });
      } else {
        metaEl.textContent = '';
      }
      const rawPreview = previewTail(snap.preview || '', 230);
      previewEl.textContent = rawPreview || t('batch.waitingPreview');
      previewEl.classList.toggle('empty', !rawPreview);
      const pvLang = snap.language || (state.detected && state.detected.lang) || (state.settings.lang !== 'auto' ? state.settings.lang : null);
      const pvDir = rawPreview ? (pvLang === 'fa' ? 'rtl' : pvLang === 'en' ? 'ltr' : (hasRtl(rawPreview) ? 'rtl' : 'ltr')) : 'auto';
      previewEl.setAttribute('dir', pvDir);
      previewEl.classList.toggle('rtl', pvDir === 'rtl');
    }

    if (showResult) renderBatchResult();

    if (status === 'error') {
      $('#batch-error-detail').textContent = b.error || t('err.generic');
    }
  }

  function renderBatchResult() {
    const b = state.batch, r = b.result, md = r.metadata || {};
    const host = $('#batch-result-body');
    const fmts = (r.formats || []).filter((f) => r.previews && Object.prototype.hasOwnProperty.call(r.previews, f));
    if (!fmts.length) { host.innerHTML = ''; return; }
    const cur = fmts.includes(b.tab) ? b.tab : fmts[0];
    b.tab = cur;
    const file = (r.files || {})[cur] || {};
    const speedup = Number(md.speedup_realtime) || 0;
    const langTile = md.requested_language === 'auto' && md.lid && md.lid.used && md.language
      ? `${langLabel(md.language)} · ${Math.round((Number(md.lid.probability) || 0) * 100)}%`
      : langLabel(md.language);
    const tiles = [
      { label: t('batch.speedup'), value: `${speedup.toFixed(1)}×`, accent: true },
      { label: t('batch.duration'), value: formatClock(md.audio_duration_sec), ltr: true },
      { label: t('batch.processing'), value: formatSeconds(md.processing_time_sec), ltr: true },
      { label: t('batch.words'), value: String(md.word_count != null ? md.word_count : 0), ltr: true },
      { label: t('batch.segments'), value: String(md.segment_count != null ? md.segment_count : 0), ltr: true },
      { label: t('batch.languageDetected'), value: langTile, textual: true },
      { label: t('batch.model'), value: md.model || '—', textual: true, ltr: true },
      { label: t('batch.engine'), value: t('batch.engineValue', { threads: md.threads != null ? md.threads : '—', beam: md.beam != null ? md.beam : '—' }), textual: true }
    ];
    const tilesHtml = tiles.map((tile) => {
      const cls = `metric-value${tile.accent ? ' accent' : ''}${tile.textual ? ' textual' : ''}`;
      const dir = tile.textual && !tile.ltr ? 'auto' : 'ltr';
      return `<div class="metric"><span class="metric-label">${esc(tile.label)}</span><span class="${cls}" dir="${dir}">${esc(tile.value)}</span></div>`;
    }).join('');
    const relDir = (b.snap && b.snap.output_dir) ? b.snap.output_dir : ((md.outputs && md.outputs[cur]) || '');
    const savedHtml = esc(t('batch.savedTo', { path: '%%PATH%%' })).replace('%%PATH%%', `<code dir="ltr">${esc(relDir)}</code>`);
    const tabsHtml = fmts.map((f) => `<button type="button" class="result-tab${f === cur ? ' active' : ''}" role="tab" data-tab="${f}" aria-selected="${f === cur}">${f.toUpperCase()}</button>`).join('');
    const preview = (r.previews && r.previews[cur]) || '';
    // Spoken-language direction is independent of the UI language toggle: Persian -> rtl, English -> ltr.
    const resLang = (md.language === 'fa' || md.language === 'en') ? md.language : null;
    const txtDir = resLang === 'fa' ? 'rtl' : resLang === 'en' ? 'ltr' : (hasRtl(preview) ? 'rtl' : 'ltr');
    let contentHtml;
    if (cur === 'txt') {
      if (!preview.trim()) {
        contentHtml = `<div class="result-empty">${esc(t('batch.emptyOutput'))}</div>`;
      } else if (resLang === 'en') {
        // English transcripts are interactive: click a word or select a phrase to look it up.
        contentHtml = `<div class="result-text learning-text interactive" id="batch-result-text" dir="ltr" lang="en">${tokenizeHtml(preview)}</div>`;
      } else {
        contentHtml = `<div class="result-text${txtDir === 'rtl' ? ' rtl' : ''}" dir="${txtDir}"${txtDir === 'rtl' ? ' lang="fa"' : ''}>${esc(preview)}</div>`;
      }
    } else if (cur === 'srt') {
      contentHtml = preview.trim()
        ? `<pre class="result-code rtl-friendly" dir="ltr">${esc(preview)}</pre>`
        : `<div class="result-empty">${esc(t('batch.emptyOutput'))}</div>`;
    } else {
      contentHtml = `<pre class="result-code" dir="ltr">${esc(preview)}</pre>`;
    }
    host.innerHTML = `
      <div class="result-head">
        <div class="result-title">
          <span class="result-check" aria-hidden="true">${ICON.check}</span>
          <div>
            <h2>${esc(t('batch.resultsTitle'))}</h2>
            <div class="result-saved">${savedHtml}</div>
          </div>
        </div>
        <button type="button" class="btn btn-ghost btn-sm" id="btn-open-folder">${ICON.folder}<span>${esc(t('batch.openFolder'))}</span></button>
      </div>
      <div class="metric-grid result-metrics">${tilesHtml}</div>
      <div class="result-tabs-row">
        <div class="result-tabs" role="tablist" aria-label="${esc(t('batch.previewTabAria'))}">${tabsHtml}</div>
        <div class="result-actions">
          <button type="button" class="btn btn-ghost btn-sm" id="btn-copy-result">${ICON.copy}<span>${esc(t('batch.copy'))}</span></button>
          <a class="btn btn-ghost btn-sm" id="btn-download-result" href="${esc(file.download || '#')}" download="${esc(file.name || '')}">${ICON.download}<span>${esc(t('batch.download'))} ${cur.toUpperCase()}</span></a>
        </div>
      </div>
      <div class="result-content" role="tabpanel">${contentHtml}</div>`;

    $$('.result-tab', host).forEach((btn) => {
      btn.addEventListener('click', () => { b.tab = btn.dataset.tab; renderBatch(); });
    });
    const resultText = $('#batch-result-text', host);
    if (resultText) {
      bindLearningContainer(resultText, (tok, info) => {
        const idx = tok ? (Number(tok.dataset.i) || 0) : (info ? info.offset : 0);
        return {
          context: findSentence(preview, idx, (tok && tok.dataset.w ? tok.dataset.w.length : (info ? info.text.length : 0))),
          contextTime: '',
          source: md.input_name || (state.file && state.file.name) || ''
        };
      });
    }
    const copyBtn = $('#btn-copy-result', host);
    if (copyBtn) copyBtn.addEventListener('click', async () => {
      const ok = await copyText(preview);
      if (ok) {
        toast(t('toast.copied'), 'success');
        const label = copyBtn.querySelector('span');
        if (label) { const prev = label.textContent; label.textContent = t('batch.copied'); setTimeout(() => { label.textContent = prev; }, 1500); }
      } else {
        toast(t('toast.copyFailed'), 'error');
      }
    });
    const openBtn = $('#btn-open-folder', host);
    if (openBtn) openBtn.addEventListener('click', () => openFolder(relDir));
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true; }
    } catch (_) { /* fall through to legacy path */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = text; ta.setAttribute('readonly', '');
      ta.style.position = 'fixed'; ta.style.top = '-1000px'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      return ok;
    } catch (_) { return false; }
  }

  async function openFolder(path) {
    try {
      const res = await fetch('/api/open-folder', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: path }) });
      const data = await safeJson(res);
      if (!res.ok) throw apiErrorFrom(res, data);
      toast(t('toast.folderOpened'), 'success');
    } catch (err) {
      toast(`${t('toast.openFolderFailed')} ${detailMessage(err)}`, 'error');
    }
  }

  // ------------------------------------------------------------------ live mode

  function joinLiveWords(words) {
    let out = '';
    for (const w of words || []) {
      const raw = String(w && w.text != null ? w.text : '').replace(/[\r\n]+/g, ' ').trim();
      if (!raw) continue;
      if (!out) out = raw;
      else if (w.join) out += raw;
      else out += ' ' + raw;
    }
    return out;
  }

  // -- language / direction helpers (independent of the UI language toggle) -- #

  function liveLanguage() {
    const L = state.live;
    const candidates = [
      L.language,
      L.ready && L.ready.language,
      state.detected && state.detected.lang,
      state.settings.lang !== 'auto' ? state.settings.lang : null
    ];
    for (const c of candidates) if (c === 'fa' || c === 'en') return c;
    return null;
  }

  // Spoken/detected language decides direction: fa -> rtl, en -> ltr (text script only when unknown).
  function dirForText(text, lang) {
    if (lang === 'fa') return 'rtl';
    if (lang === 'en') return 'ltr';
    return hasRtl(text) ? 'rtl' : 'ltr';
  }

  // Word/phrase tokenizer for interactive English learning text.
  const WORD_TOKEN_RE = /[A-Za-z0-9]+(?:['’\-][A-Za-z0-9]+)*/g;
  function tokenizeHtml(text) {
    const src = String(text == null ? '' : text);
    let out = '', last = 0, m;
    WORD_TOKEN_RE.lastIndex = 0;
    while ((m = WORD_TOKEN_RE.exec(src)) !== null) {
      if (m.index > last) out += esc(src.slice(last, m.index));
      const word = m[0];
      out += `<span class="wtok" data-w="${esc(word)}" data-i="${m.index}">${esc(word)}</span>`;
      last = m.index + word.length;
    }
    if (last < src.length) out += esc(src.slice(last));
    return out;
  }

  // Find the sentence around a character offset (used for batch-text context sentences).
  function findSentence(text, index, length) {
    const src = String(text || '');
    if (!src.trim()) return '';
    const idx = clamp(Number(index) || 0, 0, Math.max(0, src.length - 1));
    const isBoundary = (ch) => /[.!?…؟۔\n]/.test(ch);
    let start = idx;
    while (start > 0) {
      const ch = src[start - 1];
      if (isBoundary(ch)) {
        // keep abbreviations / decimals from splitting too aggressively
        break;
      }
      start--;
    }
    let end = idx + Math.max(1, Number(length) || 0);
    while (end < src.length && !isBoundary(src[end])) end++;
    if (end < src.length && isBoundary(src[end]) && src[end] !== '\n') end++;
    let sentence = src.slice(start, end).replace(/\s+/g, ' ').trim();
    if (sentence.length < 2) {
      // Fallback for very long unpunctuated previews: ±160 characters around the word.
      const a = Math.max(0, idx - 160), b = Math.min(src.length, idx + 200);
      sentence = src.slice(a, b).replace(/\s+/g, ' ').trim();
    }
    if (sentence.length > 600) sentence = sentence.slice(0, 600).trim();
    return sentence;
  }

  function teardownLive() {
    const L = state.live;
    closeLiveSocket();
    stopTicker();
    stopVizLoop();
    if (isFullscreen()) toggleFullscreen(false);
    closeLookup();
    closeAiTutor();
    clearTimeout(L.fsTimer);
    L.fsTimer = null;
    if (playerShell) playerShell.classList.remove('tools-idle');
    try { videoEl.pause(); } catch (_) { /* ignore */ }
    try { audioEl.pause(); } catch (_) { /* ignore */ }
    try { videoEl.removeAttribute('src'); videoEl.load(); } catch (_) { /* ignore */ }
    try { audioEl.removeAttribute('src'); audioEl.load(); } catch (_) { /* ignore */ }
    L.wsState = 'idle'; L.wsError = null; L.ready = null; L.finished = false; L.hasPlayed = false;
    L.language = null;
    L.cues = []; L.partial = { open: [], tail: [] }; L.partialText = ''; L.activeIdx = -2;
    L.overlayText = ''; L.overlayDir = null; L.overlayCueStart = null; L.lastPartialStart = null;
    L.playerKind = null; L.srcKey = ''; L.fallbackAudio = false; L.mediaError = false; L.banner = false;
    L.autoScroll = true; L.progUntil = 0; L.isProgrammaticScroll = false; L.pointerScrolling = false; L.userScrolling = false; L.streamWarning = null;
    clearTimeout(L.progTimer); L.progTimer = null;
    clearTimeout(L.userScrollTimer); L.userScrollTimer = null;
    $('#player-banner').hidden = true;
    $('#player-error').hidden = true;
    scheduleTempRefresh();
  }

  function ensureLive() {
    if (state.mode !== 'live' || !state.file) return;
    setupMediaForFile();
    connectLiveSocket();
  }

  function setupMediaForFile() {
    const f = state.file, L = state.live;
    if (!f) return;
    const key = `${f.id}:${L.fallbackAudio ? 'wav' : 'orig'}`;
    if (L.srcKey === key) return;
    stopTicker();
    stopVizLoop();
    try { videoEl.pause(); } catch (_) { /* ignore */ }
    try { audioEl.pause(); } catch (_) { /* ignore */ }
    try { videoEl.removeAttribute('src'); videoEl.load(); } catch (_) { /* ignore */ }
    try { audioEl.removeAttribute('src'); audioEl.load(); } catch (_) { /* ignore */ }
    L.srcKey = key;
    L.mediaError = false;
    L.wsError = null;
    L.banner = false;
    L.language = null;
    L.overlayDir = null; L.overlayCueStart = null; L.lastPartialStart = null;
    L.cues = []; L.partial = { open: [], tail: [] }; L.partialText = ''; L.activeIdx = -2; L.overlayText = ''; L.finished = false; L.hasPlayed = false;
    L.autoScroll = true; L.progUntil = 0; L.isProgrammaticScroll = false; L.pointerScrolling = false; L.userScrolling = false; L.streamWarning = null;
    const useAudio = f.kind === 'audio' || L.fallbackAudio;
    L.playerKind = useAudio ? 'audio' : 'video';
    if (useAudio) {
      L.banner = f.kind === 'video' && L.fallbackAudio;
      audioEl.src = (f.kind === 'video' && L.fallbackAudio) ? f.audio_url : f.url;
      audioEl.load();
    } else {
      videoEl.src = f.url;
      videoEl.load();
    }
    L.duration = Number(f.duration) || 0;
    $('#audio-title').textContent = f.name;
    $('#audio-title').title = f.name;
    $('#audio-kind-badge').textContent = t('file.kind.audio');
    updatePlayerShell();
    applyOverlayStyle();
    renderTranscript();
    updateOverlay(true);
    updateTranscriptActive(true);
    renderLive();
  }

  function updatePlayerShell() {
    const L = state.live;
    const shell = $('#player-shell');
    const p = activePlayer();
    const playing = !!(p && !p.paused && !p.ended) && !L.mediaError;
    shell.classList.toggle('audio-mode', L.playerKind === 'audio');
    shell.classList.toggle('video-mode', L.playerKind === 'video');
    shell.classList.toggle('has-banner', !!L.banner && !L.mediaError);
    shell.classList.toggle('is-playing', playing);
    // Audio-only: subtitles flow between the visualizer and the native audio controls.
    const overlay = $('#subtitle-overlay');
    const audioCard = $('#audio-card');
    if (L.playerKind === 'audio' && !L.mediaError) {
      if (overlay.parentElement !== audioCard) audioCard.insertBefore(overlay, audioEl);
    } else if (overlay.parentElement !== shell) {
      shell.insertBefore(overlay, $('#player-tools'));
    }
    applyOverlayPosition();
    $('#player-banner').hidden = !L.banner || L.mediaError;
    $('#player-error').hidden = !L.mediaError;
    videoEl.hidden = L.playerKind !== 'video' || L.mediaError;
    audioEl.hidden = L.playerKind !== 'audio' || L.mediaError;
    if (L.playerKind === 'audio' && !L.mediaError) drawViz();
  }

  function closeLiveSocket() {
    const L = state.live;
    clearTimeout(L.reconnectTimer);
    L.reconnectTimer = null;
    if (L.ws) {
      const ws = L.ws;
      L.ws = null;
      try { ws.onmessage = null; ws.onclose = null; ws.onerror = null; ws.onopen = null; ws.close(); } catch (_) { /* ignore */ }
    }
    L.wsState = 'idle';
    L.ready = null;
  }

  function connectLiveSocket() {
    const f = state.file, L = state.live;
    if (!f) return;
    if (L.ws && (L.ws.readyState === WebSocket.OPEN || L.ws.readyState === WebSocket.CONNECTING)) return;
    closeLiveSocket();
    const threads = state.settings.threads || (state.health ? state.health.recommended_threads : 4);
    const params = new URLSearchParams({
      lang: state.settings.lang,
      beam: String(state.settings.beam),
      threads: String(threads),
      para: state.settings.paragraphs ? '1' : '0'
    });
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    let ws;
    try {
      ws = new WebSocket(`${proto}//${location.host}/ws/live/${encodeURIComponent(f.id)}?${params.toString()}`);
    } catch (err) {
      L.wsState = 'error'; L.wsError = String(err && err.message ? err.message : err);
      renderLive();
      return;
    }
    L.ws = ws;
    L.wsState = 'preparing'; L.wsError = null; L.ready = null;
    L.language = null;
    L.cues = []; L.partial = { open: [], tail: [] }; L.partialText = ''; L.activeIdx = -2; L.overlayText = ''; L.overlayDir = null; L.overlayCueStart = null; L.finished = false; L.hasPlayed = false;
    L.lastPartialStart = null;
    L.autoScroll = true; L.isProgrammaticScroll = false; L.pointerScrolling = false; L.userScrolling = false; L.streamWarning = null;
    renderTranscript(); updateOverlay(true); renderLive(); updateJumpButton();

    ws.onmessage = (evt) => {
      if (L.ws !== ws) return;
      let msg = null;
      try { msg = JSON.parse(evt.data); } catch (_) { return; }
      if (msg && typeof msg === 'object') handleLiveMessage(msg);
    };
    ws.onclose = () => {
      if (L.ws !== ws) return;
      L.ws = null;
      if (L.wsState === 'error') { renderLive(); return; }
      L.wsState = 'closed';
      L.ready = null;
      renderLive();
      if (state.mode === 'live' && state.file) {
        clearTimeout(L.reconnectTimer);
        L.reconnectTimer = setTimeout(() => {
          if (state.mode === 'live' && state.file && !L.ws) connectLiveSocket();
        }, 1800);
      }
    };
    ws.onerror = () => { /* onclose follows and handles reconnection */ };
  }

  function reconnectLive() {
    if (state.mode !== 'live' || !state.file) return;
    closeLiveSocket();
    const L = state.live;
    L.language = null;
    L.cues = []; L.partial = { open: [], tail: [] }; L.partialText = ''; L.activeIdx = -2; L.overlayText = ''; L.overlayDir = null; L.overlayCueStart = null; L.lastPartialStart = null; L.finished = false; L.hasPlayed = false;
    L.ready = null; L.wsError = null;
    L.autoScroll = true; L.isProgrammaticScroll = false; L.pointerScrolling = false; L.userScrolling = false; L.streamWarning = null;
    renderTranscript(); updateOverlay(true); renderLive(); updateJumpButton();
    connectLiveSocket();
  }

  function handleLiveMessage(msg) {
    const L = state.live;
    switch (msg.type) {
      case 'status': {
        if (L.wsState !== 'error') L.wsState = 'preparing';
        renderLive();
        break;
      }
      case 'ready': {
        L.wsState = 'ready';
        L.ready = msg;
        L.wsError = null;
        L.streamWarning = null;
        L.finished = false;
        if (msg.language === 'fa' || msg.language === 'en') L.language = msg.language;
        if (typeof msg.duration === 'number' && msg.duration > 0) {
          L.duration = msg.duration;
          if (state.file) { state.file.duration = msg.duration; renderFileCard(); }
        }
        if (state.settings.lang === 'auto' && msg.language) {
          state.detected = {
            lang: msg.language,
            prob: msg.lid && msg.lid.used ? msg.lid.probability : null,
            source: msg.language_source || 'tinylid'
          };
          renderFileCard();
        }
        // The detected language may change subtitle direction / interactivity.
        renderTranscript();
        updateOverlay(true);
        renderLive();
        scheduleTempRefresh();
        const p = activePlayer();
        if (p && !p.paused && !p.ended) sendWs({ type: 'sync', time: p.currentTime, playing: true });
        break;
      }
      case 'partial': {
        L.streamWarning = null;
        if (L.wsState === 'error') { L.wsState = L.ready ? 'ready' : L.wsState; L.wsError = null; }
        L.partial = { open: Array.isArray(msg.open) ? msg.open : [], tail: Array.isArray(msg.tail) ? msg.tail : [] };
        if (msg.language === 'fa' || msg.language === 'en') L.language = msg.language;
        L.partialText = joinLiveWords(L.partial.open.concat(L.partial.tail));
        updateTranscriptPartial();
        updateOverlay();
        updateTranscriptActive();
        if (L.autoScroll) scheduleTranscriptScroll();
        updateJumpButton();
        break;
      }
      case 'cues': {
        L.streamWarning = null;
        if (L.wsState === 'error') { L.wsState = L.ready ? 'ready' : L.wsState; L.wsError = null; }
        L.cues = Array.isArray(msg.cues) ? msg.cues : [];
        if (msg.language === 'fa' || msg.language === 'en') L.language = msg.language;
        L.activeIdx = -2;
        renderTranscript();
        updateOverlay(true);
        updateTranscriptActive(true);
        renderLivePillOnly();
        if (L.autoScroll) scheduleTranscriptScroll();
        updateJumpButton();
        break;
      }
      case 'reset': {
        L.streamWarning = null;
        L.partial = { open: [], tail: [] };
        L.partialText = '';
        L.lastPartialStart = null;
        L.overlayCueStart = null;
        updateTranscriptPartial();
        updateOverlay(true);
        updateTranscriptActive(true);
        break;
      }
      case 'finished': {
        if (Array.isArray(msg.cues)) L.cues = msg.cues;
        if (msg.language === 'fa' || msg.language === 'en') L.language = msg.language;
        L.finished = true;
        L.partial = { open: [], tail: [] };
        L.partialText = '';
        L.activeIdx = -2;
        renderTranscript();
        updateOverlay(true);
        updateTranscriptActive(true);
        renderLive();
        scheduleTempRefresh();
        break;
      }
      case 'warning': {
        // Defensive live-stream notice (e.g. ffmpeg buffering stalled) without killing the stream.
        L.streamWarning = msg.code || msg.message || 'warning';
        renderLive();
        toast(errorMessage(msg.code || 'live_error', msg.message || '', 0), 'info');
        break;
      }
      case 'error': {
        L.wsState = 'error';
        L.wsError = msg.message || msg.code || 'error';
        L.streamWarning = null;
        renderLive();
        toast(errorMessage(msg.code || 'live_error', msg.message || '', 0), 'error');
        break;
      }
      default:
        break;
    }
  }

  function sendWs(payload) {
    const L = state.live;
    if (!L.ws || L.ws.readyState !== WebSocket.OPEN || L.wsState !== 'ready') return;
    try { L.ws.send(JSON.stringify(payload)); } catch (_) { /* ignore */ }
  }

  function startTicker() {
    stopTicker();
    state.live.ticker = setInterval(() => {
      const p = activePlayer();
      if (!p || p.paused || p.ended) return;
      sendWs({ type: 'sync', time: p.currentTime, playing: true });
    }, 100);
  }
  function stopTicker() {
    if (state.live.ticker) { clearInterval(state.live.ticker); state.live.ticker = null; }
  }

  function computeLiveView() {
    const L = state.live;
    const p = activePlayer();
    const playing = !!(p && !p.paused && !p.ended && !L.mediaError);
    let dot = 'ready', pillClass = 'ready', pillKey = 'live.pillReady', statusKey = 'live.engineReady';
    if (L.mediaError) {
      dot = 'error'; pillClass = 'error'; pillKey = 'live.pillError'; statusKey = 'live.engineError';
    } else if (L.wsState === 'error') {
      dot = 'error'; pillClass = 'error'; pillKey = 'live.pillError'; statusKey = 'live.engineError';
    } else if (L.wsState === 'closed') {
      dot = 'loading'; pillClass = 'loading'; pillKey = 'live.pillLoading'; statusKey = 'live.reconnecting';
    } else if (L.wsState === 'ready') {
      if (playing) { dot = 'live'; pillClass = 'live'; pillKey = 'live.pillLive'; statusKey = 'live.enginePlaying'; }
      else if (L.finished) { dot = 'ready'; pillClass = 'ready'; pillKey = 'live.pillReady'; statusKey = 'live.engineFinished'; }
      else if (L.hasPlayed) { dot = 'ready'; pillClass = 'paused'; pillKey = 'live.pillPaused'; statusKey = 'live.enginePaused'; }
    } else {
      dot = 'loading'; pillClass = 'loading'; pillKey = 'live.pillLoading'; statusKey = 'live.enginePreparing';
    }
    return { dot, pillClass, pillKey, statusKey, playing };
  }

  function renderLivePillOnly() {
    const v = computeLiveView();
    const L = state.live;
    const dot = $('#live-dot');
    dot.className = `live-dot ${v.dot || ''}`.trim();
    $('#live-status-text').textContent = t(v.statusKey) + (v.statusKey === 'live.engineError' && L.wsError && L.wsState === 'error' ? ` — ${L.wsError}` : '');
    const pill = $('#live-pill');
    pill.className = `live-pill ${v.pillClass}`;
    $('#live-pill-text').textContent = t(v.pillKey);
  }

  function renderLive() {
    const L = state.live;
    const hasFile = !!state.file;
    $('#live-empty').hidden = hasFile;
    $('#live-content').hidden = !hasFile;
    if (!hasFile) {
      $('#live-empty-title').textContent = t('live.waitingTitle');
      $('#live-empty-text').textContent = t('live.waitingText');
      $('#live-empty-title').dataset.i18n = 'live.waitingTitle';
      $('#live-empty-text').dataset.i18n = 'live.waitingText';
      return;
    }
    if ($('#live-empty-title').dataset.i18n) { delete $('#live-empty-title').dataset.i18n; delete $('#live-empty-text').dataset.i18n; }
    const v = computeLiveView();
    const dot = $('#live-dot');
    dot.className = `live-dot ${v.dot || ''}`.trim();
    let statusText = t(v.statusKey);
    if (v.statusKey === 'live.engineError') {
      if (L.wsState === 'error' && L.wsError) statusText += ` — ${L.wsError}`;
      else if (L.mediaError) statusText = t('live.mediaError');
    } else if (L.streamWarning) {
      statusText += ` — ${errorMessage(L.streamWarning, '', 0)}`;
    }
    $('#live-status-text').textContent = statusText;
    const pill = $('#live-pill');
    pill.className = `live-pill ${v.pillClass}`;
    $('#live-pill-text').textContent = t(v.pillKey);
    const info = $('#live-model-info');
    if (L.ready) {
      const langText = langLabel(L.ready.language);
      info.textContent = `${langText} · ${L.ready.model} · beam ${L.ready.beam} · ${t('controls.threadsValue', { n: L.ready.threads })}`;
      info.dir = 'auto';
    } else {
      info.textContent = '';
    }
    updatePlayerShell();
    updateLiveExportButtons();
  }

  function renderTranscript() {
    const L = state.live;
    const list = $('#cue-list');
    const lang = liveLanguage();
    const interactive = lang === 'en';
    const listDir = lang === 'fa' ? 'rtl' : lang === 'en' ? 'ltr' : 'auto';
    list.setAttribute('dir', listDir);
    list.classList.toggle('interactive', interactive);
    // Lexical cues are focusable divs (not <button>) so words inside stay selectable for lookup.
    list.innerHTML = L.cues.map((cue, i) => {
      const label = t('live.clickToSeek', { time: formatClock(cue.start) });
      const dir = dirForText(cue.text, lang);
      const textHtml = interactive ? tokenizeHtml(cue.text) : esc(cue.text);
      return `<div class="cue${i === L.activeIdx ? ' active' : ''}" role="button" tabindex="0" data-index="${i}" data-start="${Number(cue.start).toFixed(3)}" dir="${dir}" title="${esc(label)}" aria-label="${esc(label)} — ${esc(cue.text)}"><span class="cue-time" dir="ltr">${esc(formatClock(cue.start))}</span><span class="cue-text" dir="${dir}">${textHtml}</span></div>`;
    }).join('');
    updateTranscriptPartial();
    updateLiveExportButtons();
    const count = $('#transcript-count');
    count.textContent = L.cues.length ? (L.cues.length === 1 ? t('live.segmentsOne') : t('live.segments', { n: L.cues.length })) : '';
    if (L.autoScroll) scheduleTranscriptScroll();
    updateJumpButton();
  }

  function updateTranscriptPartial() {
    const L = state.live;
    const el = $('#cue-partial');
    if (!L.partialText) {
      el.hidden = true;
      $('#partial-text').innerHTML = '';
      const empty = $('#transcript-empty');
      if (empty) empty.hidden = L.cues.length > 0;
      updateLiveExportButtons();
      updateJumpButton();
      return;
    }
    el.hidden = false;
    const lang = liveLanguage();
    const dir = dirForText(L.partialText, lang);
    const textEl = $('#partial-text');
    el.setAttribute('dir', dir);
    textEl.setAttribute('dir', dir);
    el.classList.toggle('interactive', lang === 'en');
    if (lang === 'en') textEl.innerHTML = tokenizeHtml(L.partialText);
    else textEl.textContent = L.partialText;
    const first = L.partial.open[0] || L.partial.tail[0];
    const p = activePlayer();
    const startT = first && typeof first.start === 'number' ? first.start : (p ? p.currentTime : 0);
    $('#partial-time').textContent = formatClock(startT);
    const empty = $('#transcript-empty');
    if (empty) empty.hidden = true;
    updateLiveExportButtons();
  }

  function updateLiveExportButtons() {
    const L = state.live;
    const hasContent = L.cues.length > 0 || !!L.partialText;
    const srt = $('#btn-export-srt'), txt = $('#btn-export-txt');
    if (srt) srt.disabled = !hasContent;
    if (txt) txt.disabled = !hasContent;
  }

  // -- smart auto-scroll for the live transcript ----------------------------- #
  //
  // Only genuine user scroll-up gestures (wheel up, touch drag, scrollbar drag, keys) pause
  // auto-scroll. Programmatic scrolls and dynamic height changes never flip autoScroll off.

  const AUTO_SCROLL_BOTTOM_PX = 60;

  function transcriptBox() { return $('#transcript-scroll'); }

  function transcriptDistanceFromBottom(box) {
    if (!box) return 0;
    return box.scrollHeight - box.scrollTop - box.clientHeight;
  }

  function updateJumpButton() {
    const btn = $('#btn-jump-latest');
    const box = transcriptBox();
    if (!btn || !box) return;
    const L = state.live;
    const overflow = box.scrollHeight > box.clientHeight + 24;
    const nearBottom = transcriptDistanceFromBottom(box) <= AUTO_SCROLL_BOTTOM_PX;
    btn.hidden = !(L.autoScroll === false && overflow && !nearBottom);
  }

  function setAutoScroll(on) {
    const L = state.live;
    L.autoScroll = !!on;
    if (on) L.progUntil = 0;
    updateJumpButton();
  }

  function scrollTranscriptToLatest(force = false) {
    const box = transcriptBox();
    const L = state.live;
    if (!box) return;
    if (!force && !L.autoScroll) return;
    L.progUntil = Date.now() + 700;
    L.isProgrammaticScroll = true;
    clearTimeout(L.progTimer);
    L.progTimer = setTimeout(() => { L.isProgrammaticScroll = false; }, 480);
    try {
      box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' });
    } catch (_) {
      box.scrollTop = box.scrollHeight;
    }
    updateJumpButton();
  }

  function scheduleTranscriptScroll() {
    const L = state.live;
    if (!L.autoScroll || L.scrollRaf) return;
    L.scrollRaf = requestAnimationFrame(() => {
      L.scrollRaf = 0;
      if (L.autoScroll) scrollTranscriptToLatest();
    });
  }

  function markUserScrolling(ms = 420) {
    const L = state.live;
    L.userScrolling = true;
    clearTimeout(L.userScrollTimer);
    L.userScrollTimer = setTimeout(() => { L.userScrolling = false; }, ms);
  }

  // Scroll events never pause auto-scroll on their own (programmatic scrolling / height changes
  // fire them too). They only resume when the reader is back near the bottom.
  function onTranscriptScroll() {
    const L = state.live;
    const box = transcriptBox();
    if (!box) return;
    const dist = transcriptDistanceFromBottom(box);
    if (L.isProgrammaticScroll) {
      if (dist <= AUTO_SCROLL_BOTTOM_PX && L.autoScroll === false) L.autoScroll = true;
      L.lastScrollTop = box.scrollTop;
      updateJumpButton();
      return;
    }
    if (dist <= AUTO_SCROLL_BOTTOM_PX) {
      if (L.autoScroll === false) setAutoScroll(true); // back at the bottom -> resume + hide button
      else updateJumpButton();
      L.lastScrollTop = box.scrollTop;
      return;
    }
    // Above the latest cue: pause only when there is real user scroll-up intent.
    const movedUp = box.scrollTop < L.lastScrollTop - 1;
    if (movedUp && (L.pointerScrolling || L.userScrolling) && L.autoScroll) {
      setAutoScroll(false);
    }
    L.lastScrollTop = box.scrollTop;
    updateJumpButton();
  }

  function pauseAutoScrollForReading() {
    const L = state.live;
    L.progUntil = 0;
    if (L.autoScroll) setAutoScroll(false);
    updateJumpButton();
  }

  function resumeAutoScroll() {
    const L = state.live;
    L.pointerScrolling = false;
    L.userScrolling = false;
    setAutoScroll(true);
    scrollTranscriptToLatest(true);
    updateJumpButton();
  }

  function updateTranscriptActive(force = false) {
    const L = state.live;
    const p = activePlayer();
    const now = p ? p.currentTime : 0;
    let idx = -1;
    for (let i = 0; i < L.cues.length; i++) {
      const c = L.cues[i];
      if (now >= c.start - 0.08 && now <= c.end + 0.05) { idx = i; break; }
    }
    if (idx === L.activeIdx && !force) return;
    L.activeIdx = idx;
    const buttons = $$('#cue-list .cue');
    buttons.forEach((b, i) => {
      const active = i === idx;
      b.classList.toggle('active', active);
      if (active) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
    });
    const partial = $('#cue-partial');
    if (idx >= 0 || (partial && !partial.hidden)) scheduleTranscriptScroll();
  }

  function updateOverlay(force = false) {
    const L = state.live;
    const p = activePlayer();
    const now = p ? p.currentTime : 0;
    let text = L.partialText || '';
    let cueStart = null;
    if (!text) {
      const cues = L.cues;
      let cue = null;
      for (let i = 0; i < cues.length; i++) {
        const c = cues[i];
        if (now >= c.start - 0.08 && now <= c.end + 0.22) { cue = c; break; }
      }
      if (cue) { text = cue.text; cueStart = cue.start; }
      else {
        let prev = null;
        for (let i = cues.length - 1; i >= 0; i--) { if (cues[i].end <= now) { prev = cues[i]; break; } }
        if (prev && now - prev.end <= 1.6) { text = prev.text; cueStart = prev.start; }
      }
    } else {
      const first = L.partial.open[0] || L.partial.tail[0];
      cueStart = first && typeof first.start === 'number' ? first.start : null;
    }
    // Direction follows the spoken/detected language (fa -> rtl, en -> ltr), not the UI toggle.
    const lang = liveLanguage();
    const dir = dirForText(text, lang);
    if (!force && text === L.overlayText && dir === L.overlayDir) return;
    L.overlayText = text;
    L.overlayDir = dir;
    L.overlayCueStart = cueStart;
    const overlay = $('#subtitle-overlay');
    const span = $('#subtitle-text');
    if (text) {
      const rtl = dir === 'rtl';
      overlay.classList.add('visible');
      overlay.classList.toggle('rtl', rtl);
      overlay.classList.toggle('ltr', !rtl);
      overlay.setAttribute('dir', dir);
      span.setAttribute('dir', dir);
      span.setAttribute('lang', lang === 'fa' ? 'fa' : 'en');
      if (lang === 'en') {
        span.classList.add('interactive');
        span.innerHTML = tokenizeHtml(text);
      } else {
        span.classList.remove('interactive');
        span.textContent = text;
      }
    } else {
      overlay.classList.remove('visible');
      span.classList.remove('interactive');
      span.textContent = '';
      span.removeAttribute('lang');
    }
    applyOverlayPosition();
  }

  function applyOverlayStyle() {
    const L = state.live;
    const overlay = $('#subtitle-overlay');
    overlay.style.setProperty('--sub-size', `${L.overlaySize}px`);
    overlay.style.setProperty('--sub-backdrop', (L.overlayBackdrop / 100).toFixed(2));
    const sizeOut = $('#overlay-size-out'), backdropOut = $('#overlay-backdrop-out');
    sizeOut.textContent = `${L.overlaySize}px`;
    backdropOut.textContent = `${L.overlayBackdrop}%`;
    const sizeInput = $('#overlay-size'), backdropInput = $('#overlay-backdrop');
    sizeInput.value = String(L.overlaySize); backdropInput.value = String(L.overlayBackdrop);
    setRangeFill(sizeInput); setRangeFill(backdropInput);
    applyOverlayPosition();
  }

  // -- draggable subtitle overlay (position saved as center fractions of #player-shell) -------- #

  function applyOverlayPosition() {
    const L = state.live;
    const overlay = $('#subtitle-overlay');
    const shell = playerShell || $('#player-shell');
    if (!overlay || !shell) return;
    const isAudio = L.playerKind === 'audio' && !L.mediaError;
    const custom = !isAudio && !!L.overlayPos;
    overlay.classList.toggle('custom-pos', custom);
    const handle = $('#subtitle-drag-handle');
    if (handle) handle.hidden = isAudio;
    if (!custom) {
      overlay.style.left = '';
      overlay.style.top = '';
      overlay.style.right = '';
      overlay.style.bottom = '';
      return;
    }
    const sr = shell.getBoundingClientRect();
    const sw = sr.width || shell.clientWidth || window.innerWidth || 1;
    const sh = sr.height || shell.clientHeight || window.innerHeight || 1;
    const ow = overlay.offsetWidth || 0;
    const oh = overlay.offsetHeight || 0;
    const margin = 6;
    const minCx = Math.min(sw / 2, margin + ow / 2);
    const maxCx = Math.max(minCx, sw - margin - ow / 2);
    const minCy = Math.min(sh / 2, margin + oh / 2);
    const maxCy = Math.max(minCy, sh - margin - oh / 2);
    // Keep the saved fraction inside the legal range (clamps after resize/fullscreen changes).
    const cx = clamp(L.overlayPos.x * sw, minCx, maxCx);
    const cy = clamp(L.overlayPos.y * sh, minCy, maxCy);
    // Percentages relative to #player-shell: the same fraction scales cleanly in fullscreen
    // (CSS applies transform: translate(-50%, -50%) for custom-pos).
    overlay.style.left = `${((cx / sw) * 100).toFixed(3)}%`;
    overlay.style.top = `${((cy / sh) * 100).toFixed(3)}%`;
    overlay.style.right = 'auto';
    overlay.style.bottom = 'auto';
  }

  function resetOverlayPosition() {
    state.live.overlayPos = null;
    state.live.dragging = false;
    const overlay = $('#subtitle-overlay');
    if (overlay) {
      overlay.classList.remove('custom-pos', 'dragging');
      overlay.style.left = '';
      overlay.style.top = '';
      overlay.style.right = '';
      overlay.style.bottom = '';
    }
    document.body.classList.remove('subtitle-dragging');
    saveState();
    applyOverlayPosition();
    toast(t('toast.overlayReset'), 'info');
  }

  function initOverlayDrag() {
    const overlay = $('#subtitle-overlay');
    const handle = $('#subtitle-drag-handle');
    const shell = playerShell || $('#player-shell');
    if (!overlay || !handle || !shell) return;
    let drag = null;

    const canDrag = () => state.live.playerKind !== 'audio' && !state.live.mediaError && overlay.classList.contains('visible');

    const startDrag = (e, viaHandle) => {
      if (!canDrag()) return;
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      if (!viaHandle && e.target !== overlay) return; // never steal clicks/selection from the text
      const sr = shell.getBoundingClientRect();
      const or = overlay.getBoundingClientRect();
      if (!sr.width || !sr.height) return;
      const centerX = or.left + or.width / 2;
      const centerY = or.top + or.height / 2;
      drag = {
        pointerId: e.pointerId,
        dx: centerX - e.clientX,
        dy: centerY - e.clientY
      };
      state.live.dragging = true;
      overlay.classList.add('dragging');
      document.body.classList.add('subtitle-dragging');
      try { (viaHandle ? handle : overlay).setPointerCapture(e.pointerId); } catch (_) { /* ignore */ }
      e.preventDefault();
      e.stopPropagation();
    };

    const onMove = (e) => {
      if (!drag) return;
      if (drag.pointerId != null && e.pointerId !== drag.pointerId) return;
      const sr = shell.getBoundingClientRect();
      if (!sr.width || !sr.height) return;
      const ow = overlay.offsetWidth || 0;
      const oh = overlay.offsetHeight || 0;
      const margin = 6;
      const rawCx = e.clientX + drag.dx - sr.left;
      const rawCy = e.clientY + drag.dy - sr.top;
      const minCx = Math.min(sr.width / 2, margin + ow / 2);
      const maxCx = Math.max(minCx, sr.width - margin - ow / 2);
      const minCy = Math.min(sr.height / 2, margin + oh / 2);
      const maxCy = Math.max(minCy, sr.height - margin - oh / 2);
      const cx = clamp(rawCx, minCx, maxCx);
      const cy = clamp(rawCy, minCy, maxCy);
      state.live.overlayPos = { x: clamp(cx / sr.width, 0, 1), y: clamp(cy / sr.height, 0, 1) };
      applyOverlayPosition();
      e.preventDefault();
    };

    const endDrag = (e) => {
      if (!drag) return;
      if (e && drag.pointerId != null && e.pointerId !== undefined && e.pointerId !== drag.pointerId) return;
      drag = null;
      state.live.dragging = false;
      overlay.classList.remove('dragging');
      document.body.classList.remove('subtitle-dragging');
      saveState();
    };

    handle.addEventListener('pointerdown', (e) => startDrag(e, true));
    overlay.addEventListener('pointerdown', (e) => { if (e.target === overlay) startDrag(e, false); });
    window.addEventListener('pointermove', onMove, { passive: false });
    window.addEventListener('pointerup', endDrag);
    window.addEventListener('pointercancel', endDrag);
    // The handle is a button: keep clicks from triggering a lookup/seek.
    handle.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); });
    handle.addEventListener('dblclick', (e) => { e.preventDefault(); e.stopPropagation(); });
  }

  // -- media element events -------------------------------------------------

  function isActiveTarget(target) {
    if (state.mode !== 'live' || !state.file) return false;
    return target === activePlayer();
  }

  function onMediaPlay(e) {
    if (!isActiveTarget(e.target)) return;
    const L = state.live;
    L.finished = false; L.hasPlayed = true;
    ensureVisualizer();
    startTicker();
    sendWs({ type: 'sync', time: e.target.currentTime, playing: true });
    updatePlayerShell();
    renderLive();
    if (L.autoScroll) scheduleTranscriptScroll();
  }

  function onMediaPause(e) {
    if (!isActiveTarget(e.target)) return;
    const L = state.live;
    stopTicker();
    sendWs({ type: 'sync', time: e.target.currentTime, playing: false });
    stopVizLoop();
    drawViz();
    updatePlayerShell();
    renderLive();
  }

  function onMediaEnded(e) {
    if (!isActiveTarget(e.target)) return;
    stopTicker();
    stopVizLoop();
    sendWs({ type: 'ended' });
    updatePlayerShell();
    renderLive();
  }

  function onMediaSeeked(e) {
    if (!isActiveTarget(e.target)) return;
    const L = state.live;
    // Reset every stale client-side streaming/clock fragment so the fresh server session's
    // partials and cues are accepted immediately (small and long videos alike).
    stopTicker();
    L.partial = { open: [], tail: [] };
    L.partialText = '';
    L.activeIdx = -2;
    L.overlayText = '';
    L.overlayDir = null;
    L.overlayCueStart = null;
    L.lastPartialStart = null;
    L.finished = false;
    L.streamWarning = null;
    L.isProgrammaticScroll = false;
    L.autoScroll = true;
    L.progUntil = 0;
    renderTranscript();
    updateOverlay(true);
    updateTranscriptActive(true);
    updateTranscriptPartial();
    // An explicit seek resumes the auto-scroll (the reader asked to follow from this point).
    setAutoScroll(true);
    const playing = !e.target.paused && !e.target.ended;
    if (L.ws && L.ws.readyState === WebSocket.OPEN && L.wsState === 'error') {
      L.wsState = L.ready ? 'ready' : 'preparing';
      L.wsError = null;
    }
    // Tell the backend to kill the old ffmpeg stream, recreate the TinyASR session and start
    // streaming from the new timestamp; then restart the sync ticker from the exact new time.
    sendWs({ type: 'seek', time: e.target.currentTime, playing: playing });
    if (playing) {
      sendWs({ type: 'sync', time: e.target.currentTime, playing: true });
      startTicker();
    }
    updateJumpButton();
  }

  function onMediaTimeUpdate(e) {
    if (!isActiveTarget(e.target)) return;
    updateOverlay();
    updateTranscriptActive();
    updatePartialTime();
  }

  function updatePartialTime() {
    const L = state.live;
    if (!L.partialText) return;
    const p = activePlayer();
    const first = L.partial.open[0] || L.partial.tail[0];
    if (!first && p) $('#partial-time').textContent = formatClock(p.currentTime);
  }

  function onMediaLoadedMetadata(e) {
    if (!isActiveTarget(e.target)) return;
    const d = e.target.duration;
    if (isFinite(d) && d > 0) {
      state.live.duration = d;
      if (state.file && !state.file.duration) {
        state.file.duration = Math.round(d * 100) / 100;
        renderFileCard();
      }
    }
  }

  function onMediaErrorEvent(e) {
    const L = state.live;
    const expected = L.playerKind === 'video' ? videoEl : (L.playerKind === 'audio' ? audioEl : null);
    if (!expected || e.target !== expected) return;
    if (state.mode !== 'live' || !state.file) return;
    if (!L.fallbackAudio) {
      // Try the extracted WAV fallback (handles MKV/AVI/FLAC etc. that the browser cannot decode).
      stopTicker();
      stopVizLoop();
      L.fallbackAudio = true;
      L.srcKey = '';
      setupMediaForFile();
      return;
    }
    stopTicker();
    stopVizLoop();
    L.mediaError = true;
    updatePlayerShell();
    renderLive();
  }

  function seekTo(seconds) {
    const p = activePlayer();
    if (!p) return;
    const dur = isFinite(p.duration) && p.duration > 0 ? p.duration : (state.live.duration || 0);
    const target = clamp(Number(seconds) || 0, 0, dur > 0 ? Math.max(0, dur - 0.03) : Number(seconds) || 0);
    setAutoScroll(true);
    try { p.currentTime = target; } catch (_) { /* ignore */ }
  }

  // -- audio visualizer -----------------------------------------------------

  function ensureVisualizer() {
    const L = state.live;
    if (L.playerKind !== 'audio' || L.mediaError) return;
    try {
      if (!L.audioCtx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (AC) {
          L.audioCtx = new AC();
          L.srcNode = L.audioCtx.createMediaElementSource(audioEl);
          L.analyser = L.audioCtx.createAnalyser();
          L.analyser.fftSize = 128;
          L.analyser.smoothingTimeConstant = 0.82;
          L.srcNode.connect(L.analyser);
          L.analyser.connect(L.audioCtx.destination);
          L.vizData = new Uint8Array(L.analyser.frequencyBinCount);
        }
      }
      if (L.audioCtx && L.audioCtx.state === 'suspended') L.audioCtx.resume().catch(() => {});
    } catch (_) { /* visualizer is optional; audio keeps playing without it */ }
    startVizLoop();
  }

  function startVizLoop() {
    const L = state.live;
    if (L.vizRaf) return;
    const step = () => {
      L.vizRaf = 0;
      if (state.mode !== 'live' || L.playerKind !== 'audio' || L.mediaError) { drawViz(); return; }
      drawViz();
      if (!audioEl.paused && !audioEl.ended) L.vizRaf = requestAnimationFrame(step);
    };
    L.vizRaf = requestAnimationFrame(step);
  }

  function stopVizLoop() {
    const L = state.live;
    if (L.vizRaf) { cancelAnimationFrame(L.vizRaf); L.vizRaf = 0; }
  }

  function drawViz() {
    const canvas = $('#viz-canvas');
    if (!canvas) return;
    const L = state.live;
    if (L.playerKind !== 'audio') return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = Math.max(1, Math.round(rect.width * dpr)), h = Math.max(1, Math.round(rect.height * dpr));
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, w, h);
    const bars = 44, gap = 3 * dpr, bw = (w - gap * (bars - 1)) / bars;
    let data = null;
    try { if (L.analyser && L.vizData) { L.analyser.getByteFrequencyData(L.vizData); data = L.vizData; } } catch (_) { data = null; }
    const playing = !audioEl.paused && !audioEl.ended && !L.mediaError;
    const time = performance.now() / 1000;
    const grad = ctx.createLinearGradient(0, 0, w, 0);
    grad.addColorStop(0, '#6a5bff'); grad.addColorStop(0.55, '#a35cf6'); grad.addColorStop(1, '#22d3ee');
    ctx.fillStyle = grad;
    for (let i = 0; i < bars; i++) {
      let v;
      if (data && playing) {
        const idx = Math.min(data.length - 1, Math.floor((i / bars) * data.length * 0.72));
        v = Math.pow((data[idx] || 0) / 255, 1.35);
      } else if (playing) {
        v = 0.2 + 0.24 * Math.abs(Math.sin(time * 2.3 + i * 0.52)) + 0.11 * Math.abs(Math.sin(time * 4.2 + i * 1.31));
      } else {
        v = 0.08 + 0.05 * Math.abs(Math.sin(i * 0.55));
      }
      const bh = Math.max(3 * dpr, Math.min(h - 4 * dpr, v * (h - 8 * dpr)));
      const x = i * (bw + gap), y = (h - bh) / 2;
      ctx.beginPath();
      if (typeof ctx.roundRect === 'function') ctx.roundRect(x, y, bw, bh, Math.min(bw / 2, bh / 2));
      else ctx.rect(x, y, bw, bh);
      ctx.fill();
    }
  }

  // -- live export ----------------------------------------------------------

  function buildExportCues() {
    const L = state.live;
    const cues = L.cues.map((c) => ({ start: Number(c.start) || 0, end: Number(c.end) || 0, text: String(c.text || '') }));
    if (L.partialText) {
      const words = L.partial.open.concat(L.partial.tail);
      const starts = words.map((w) => Number(w.start)).filter((n) => Number.isFinite(n));
      const ends = words.map((w) => Number(w.end)).filter((n) => Number.isFinite(n));
      const p = activePlayer();
      const now = p ? p.currentTime : 0;
      const start = starts.length ? Math.min.apply(null, starts) : now;
      let end = ends.length ? Math.max.apply(null, ends.concat([now])) : now + 1.2;
      end = Math.max(end, start + 0.5);
      cues.push({ start: start, end: end, text: L.partialText });
    }
    cues.sort((a, b) => a.start - b.start || a.end - b.end);
    let prevEnd = 0;
    for (const c of cues) {
      if (c.start < prevEnd) c.start = prevEnd;
      if (c.end <= c.start) c.end = c.start + 0.05;
      prevEnd = c.end;
    }
    return cues;
  }

  function downloadText(filename, content, mime) {
    const blob = new Blob([content], { type: `${mime};charset=utf-8` });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = filename; a.style.display = 'none';
    document.body.appendChild(a); a.click();
    setTimeout(() => { a.remove(); URL.revokeObjectURL(url); }, 800);
  }

  function exportLive(fmt) {
    if (!state.file) return;
    const cues = buildExportCues();
    if (!cues.length) { toast(t('live.exportEmpty'), 'error'); return; }
    let content;
    if (fmt === 'srt') {
      content = cues.map((c, i) => `${i + 1}\n${formatSrtTime(c.start)} --> ${formatSrtTime(c.end)}\n${String(c.text).replace(/[\r\n]+/g, ' ').trim()}\n`).join('\n');
    } else {
      content = cues.map((c) => String(c.text).trim()).join('\n') + '\n';
    }
    const filename = `${baseName(state.file.name)}.live.${fmt}`;
    downloadText(filename, content, fmt === 'srt' ? 'application/x-subrip' : 'text/plain');
    toast(t('live.exported', { name: filename }), 'success');
  }

  function clearLiveTranscript() {
    if (!state.file) return;
    if (state.live.wsState === 'ready' || state.live.wsState === 'preparing') {
      reconnectLive();
    } else {
      state.live.cues = []; state.live.partial = { open: [], tail: [] }; state.live.partialText = ''; state.live.overlayText = ''; state.live.overlayDir = null; state.live.activeIdx = -2;
      state.live.overlayCueStart = null;
      renderTranscript(); updateOverlay(true); renderLive(); setAutoScroll(true);
    }
    setAutoScroll(true);
    toast(t('toast.liveCleared'), 'info');
  }

  // ------------------------------------------------------------------ fullscreen (player wrapper)

  function isFullscreen() {
    return document.fullscreenElement === playerShell
      || document.webkitFullscreenElement === playerShell
      || playerShell.classList.contains('faux-fullscreen')
      || playerShell.classList.contains('electron-fullscreen');
  }

  // Electron native window fullscreen (F11 / main-process toggle): treat the live player as the
  // fullscreen stage so the video fills the window exactly like the DOM fullscreen modes.
  function syncElectronFullscreen() {
    if (!playerShell) return;
    const active = !!state.electron.windowFullscreen && state.mode === 'live' && !!state.file;
    const changed = playerShell.classList.contains('electron-fullscreen') !== active;
    playerShell.classList.toggle('electron-fullscreen', active);
    if (active || changed) onFullscreenChange();
  }

  function updateFullscreenButton() {
    const btn = $('#btn-fullscreen');
    if (!btn) return;
    const active = isFullscreen();
    const label = t(active ? 'live.exitFullscreen' : 'live.fullscreen');
    btn.title = label;
    btn.setAttribute('aria-label', label);
  }

  async function toggleFullscreen(force) {
    const want = typeof force === 'boolean' ? force : !isFullscreen();
    if (want) {
      if (!state.file || state.mode !== 'live') return;
      const req = playerShell.requestFullscreen || playerShell.webkitRequestFullscreen || playerShell.msRequestFullscreen;
      if (req) {
        try {
          const result = req.call(playerShell);
          if (result && typeof result.then === 'function') await result;
          playerShell.classList.remove('faux-fullscreen');
        } catch (_) {
          // Fallback when the Fullscreen API is unavailable/denied: fixed full-viewport wrapper.
          playerShell.classList.add('faux-fullscreen');
        }
      } else {
        playerShell.classList.add('faux-fullscreen');
      }
    } else {
      playerShell.classList.remove('faux-fullscreen', 'electron-fullscreen');
      if (document.exitFullscreen && document.fullscreenElement) {
        try { await document.exitFullscreen(); } catch (_) { /* ignore */ }
      } else if (document.webkitExitFullscreen && document.webkitFullscreenElement) {
        try { document.webkitExitFullscreen(); } catch (_) { /* ignore */ }
      }
      if (state.electron.windowFullscreen && window.electronAPI && typeof window.electronAPI.setWindowFullscreen === 'function') {
        state.electron.windowFullscreen = false;
        try { await window.electronAPI.setWindowFullscreen(false); } catch (_) { /* ignore */ }
      }
    }
    onFullscreenChange();
  }

  function onFullscreenChange() {
    const active = isFullscreen();
    playerShell.classList.toggle('is-fullscreen', active);
    document.body.classList.toggle('fs-lock', active);
    mountOverlayPanels();
    updateFullscreenButton();
    scheduleToolsHide();
    applyOverlayPosition();
    requestAnimationFrame(() => { applyOverlayPosition(); if (state.lookup.open) positionLookupPopover(); });
    if (active && state.live.playerKind === 'audio') drawViz();
  }

  function scheduleToolsHide() {
    clearTimeout(state.live.fsTimer);
    state.live.fsTimer = null;
    if (!playerShell) return;
    playerShell.classList.remove('tools-idle');
    if (!isFullscreen()) return;
    state.live.fsTimer = setTimeout(() => {
      if (isFullscreen()) playerShell.classList.add('tools-idle');
    }, 2800);
  }

  function handleFullscreenChangeEvent() {
    const fsEl = document.fullscreenElement || document.webkitFullscreenElement;
    // If the native controls full-screened the bare <video>/<audio>, immediately move fullscreen
    // to the player wrapper so the subtitle overlay and tools stay visible.
    if ((fsEl === videoEl || fsEl === audioEl) && fsEl && fsEl !== playerShell) {
      const finish = () => {
        const req = playerShell.requestFullscreen || playerShell.webkitRequestFullscreen || playerShell.msRequestFullscreen;
        if (!req) return;
        try {
          const r = req.call(playerShell);
          if (r && r.catch) r.catch(() => {});
        } catch (_) { /* ignore */ }
      };
      try {
        let p = null;
        if (document.exitFullscreen) p = document.exitFullscreen();
        else if (document.webkitExitFullscreen) p = document.webkitExitFullscreen();
        if (p && typeof p.then === 'function') p.then(finish).catch(finish);
        else finish();
      } catch (_) { finish(); }
      return;
    }
    onFullscreenChange();
  }

  // ------------------------------------------------------------------ lookup popover (free dictionary + translation)

  let lastSelectionLookupAt = 0;

  function toPlainRect(r) {
    if (!r) return null;
    return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
  }

  function getSelectionInfo(container) {
    const sel = window.getSelection ? window.getSelection() : null;
    if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
    const range = sel.getRangeAt(0);
    const ancestor = range.commonAncestorContainer;
    if (!container.contains(ancestor) && ancestor !== container) return null;
    let text = String(sel.toString() || '').replace(/\s+/g, ' ').trim();
    if (!text) return null;
    if (text.length > 300) text = text.slice(0, 300).trim();
    let startEl = range.startContainer;
    if (startEl && startEl.nodeType !== 1) startEl = startEl.parentElement;
    const startTok = startEl && startEl.closest ? startEl.closest('.wtok') : null;
    const tok = startTok && container.contains(startTok) ? startTok : null;
    return {
      text, tok, hostEl: startEl,
      offset: tok ? (Number(tok.dataset.i) || 0) : 0,
      rect: range.getBoundingClientRect()
    };
  }

  function handleTokenActivate(tok, container, getCtx) {
    const sel = window.getSelection ? window.getSelection() : null;
    if (sel && !sel.isCollapsed && String(sel.toString() || '').trim()) {
      const anc = sel.anchorNode;
      const ancEl = anc && anc.nodeType === 1 ? anc : (anc ? anc.parentElement : null);
      if (ancEl && container.contains(ancEl)) return true; // text selection wins over single-word click
    }
    if (Date.now() - lastSelectionLookupAt < 350) return true;
    const query = tok.dataset.w || tok.textContent || '';
    if (!String(query).trim()) return false;
    openLookup(Object.assign({ query, anchorEl: tok }, getCtx(tok, null) || {}));
    return true;
  }

  function handleSelectionLookup(container, getCtx) {
    const info = getSelectionInfo(container);
    if (!info) return false;
    lastSelectionLookupAt = Date.now();
    openLookup(Object.assign(
      { query: info.text, anchorEl: info.tok || null, rect: info.rect },
      getCtx(info.tok || null, info) || {}
    ));
    return true;
  }

  // Delegate clicks on .wtok tokens + text-selection lookups inside a persistent container.
  function bindLearningContainer(container, getCtx) {
    if (!container) return;
    container.addEventListener('click', (e) => {
      if (!container.classList.contains('interactive')) return;
      const tok = e.target.closest ? e.target.closest('.wtok') : null;
      if (!tok || !container.contains(tok)) return;
      if (handleTokenActivate(tok, container, getCtx)) { e.preventDefault(); e.stopPropagation(); }
    });
    const onSel = () => setTimeout(() => {
      if (!container.classList.contains('interactive')) return;
      handleSelectionLookup(container, getCtx);
    }, 0);
    container.addEventListener('mouseup', onSel);
    container.addEventListener('keyup', (e) => { if (e.key === 'Shift' || e.shiftKey) onSel(); });
  }

  function liveSourceName() { return state.file ? state.file.name : ''; }

  function overlayLookupContext() {
    const L = state.live;
    const p = activePlayer();
    const t0 = L.overlayCueStart != null ? L.overlayCueStart : (p ? p.currentTime : 0);
    return { context: L.overlayText || '', contextTime: formatClock(t0), source: liveSourceName() };
  }

  function partialLookupContext() {
    const L = state.live;
    const p = activePlayer();
    const first = L.partial.open[0] || L.partial.tail[0];
    const t0 = first && typeof first.start === 'number' ? first.start : (p ? p.currentTime : 0);
    return { context: L.partialText || '', contextTime: formatClock(t0), source: liveSourceName() };
  }

  function cueLookupContext(tok, info) {
    const L = state.live;
    const cueEl = (tok && tok.closest ? tok.closest('.cue') : null)
      || (info && info.hostEl && info.hostEl.closest ? info.hostEl.closest('.cue') : null);
    if (cueEl && cueEl.id === 'cue-partial') return partialLookupContext();
    const idx = cueEl ? Number(cueEl.dataset.index) : -1;
    const cue = idx >= 0 && L.cues[idx] ? L.cues[idx] : null;
    if (cue) return { context: String(cue.text || ''), contextTime: formatClock(cue.start), source: liveSourceName() };
    return overlayLookupContext();
  }

  // Keep the lookup popover and AI tutor panel inside #player-shell while live (native fullscreen
  // only renders descendants of the fullscreen element). In batch/vocab modes they float on body.
  function mountOverlayPanels() {
    const lookupHost = $('#lookup-popover');
    const aiHost = $('#ai-tutor-panel');
    const shell = $('#player-shell');
    const target = (state.mode === 'live' && shell) ? shell : document.body;
    [lookupHost, aiHost].forEach((el) => {
      if (el && el.parentElement !== target) target.appendChild(el);
    });
  }

  let lookupSeq = 0;

  function emptyLookupState() {
    return {
      open: false, loading: false, saving: false, query: '', context: '', contextTime: '', source: '',
      data: null, error: null, saved: false, reqId: 0, controller: null,
      anchorEl: null, rect: null, attemptingAudio: null
    };
  }

  function syncLookupTop() {
    const stack = state.lookupStack;
    state.lookup = stack.length ? stack[stack.length - 1] : emptyLookupState();
  }

  function hideLookupHost() {
    const host = $('#lookup-popover');
    if (!host) return;
    host.hidden = true;
    host.innerHTML = '';
    host.classList.remove('has-stack');
    delete host.dataset.depth;
    host.style.left = '';
    host.style.top = '';
  }

  function openLookup(opts, options) {
    const o = opts || {};
    const stacked = !!(options && options.stacked);
    let query = String(o.query || '').replace(/\s+/g, ' ').trim();
    if (!query) return;
    if (query.length > 300) query = query.slice(0, 300).trim();
    const context = String(o.context || '').replace(/\s+/g, ' ').trim();
    // Optional learning aid: pause playback while the popover is open.
    if (state.settings.autoPauseLookup && state.mode === 'live') {
      const p = activePlayer();
      if (p && !p.paused && !p.ended) { try { p.pause(); } catch (_) { /* ignore */ } }
    }
    if (!stacked) {
      closeLookup();
    } else {
      // Nested lookup: keep every lower layer intact, only stop audio of the current top.
      stopLookupAudio();
    }
    let rect = o.rect || null;
    if (!rect && o.anchorEl && o.anchorEl.getBoundingClientRect) {
      const r = o.anchorEl.getBoundingClientRect();
      if (r.width || r.height) rect = r;
    }
    if (stacked && !rect) {
      const parent = state.lookupStack[state.lookupStack.length - 1];
      if (parent && parent.rect) rect = parent.rect;
      else {
        const host = $('#lookup-popover');
        if (host && !host.hidden && host.getBoundingClientRect) {
          const hr = host.getBoundingClientRect();
          if (hr.width || hr.height) rect = hr;
        }
      }
    }
    const layer = {
      open: true, loading: true, saving: false, query, context,
      contextTime: o.contextTime || '', source: o.source || '',
      data: null, error: null, saved: false, reqId: ++lookupSeq,
      controller: typeof AbortController !== 'undefined' ? new AbortController() : null,
      anchorEl: stacked ? null : (o.anchorEl || null),
      rect: toPlainRect(rect), attemptingAudio: null
    };
    state.lookupStack.push(layer);
    syncLookupTop();
    mountOverlayPanels();
    renderLookupPopover();
    positionLookupPopover();
    runLookupRequest(layer);
  }

  async function runLookupRequest(layer) {
    const L = layer || state.lookup;
    if (!L || !L.open) return;
    const reqId = L.reqId;
    try {
      const res = await fetch('/api/lookup', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query: L.query, context: L.context, context_time: L.contextTime, source: L.source,
          translation_mode: state.settings.translationMode,
          translation_engine: state.settings.translationEngine,
          allow_online_fallback: !!state.settings.translationFallback
        }),
        signal: L.controller ? L.controller.signal : undefined
      });
      const data = await safeJson(res);
      if (!res.ok) throw apiErrorFrom(res, data);
      if (!L.open || L.reqId !== reqId) return;
      L.data = data;
      L.loading = false;
      L.error = null;
      L.saved = !!(data && data.saved);
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      if (!L.open || L.reqId !== reqId) return;
      L.loading = false;
      L.error = err instanceof ApiError ? detailMessage(err) : t('lookup.error');
    }
    if (state.settings.translationMode === 'offline') {
      const st = state.translate.status;
      if (!st || !st.loaded) refreshTranslateStatus();
    }
    renderLookupPopover();
    positionLookupPopover();
  }

  function retryLookup(layer) {
    const L = layer || state.lookup;
    if (!L || !L.open) return;
    if (L.controller) { try { L.controller.abort(); } catch (_) { /* ignore */ } }
    L.reqId = ++lookupSeq;
    L.loading = true; L.error = null; L.data = null; L.saved = false;
    L.controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    renderLookupPopover();
    positionLookupPopover();
    runLookupRequest(L);
  }

  function stopLookupAudio() {
    const L = state.lookup;
    if (L.attemptingAudio) {
      try { L.attemptingAudio.onerror = null; L.attemptingAudio.pause(); } catch (_) { /* ignore */ }
      L.attemptingAudio = null;
    }
    try { if ('speechSynthesis' in window) window.speechSynthesis.cancel(); } catch (_) { /* ignore */ }
  }

  function speakText(text) {
    try {
      if (!('speechSynthesis' in window) || !text) return;
      const u = new SpeechSynthesisUtterance(String(text));
      u.lang = 'en-US'; u.rate = 0.9;
      const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
      const en = voices.find((v) => /^en[-_]US/i.test(v.lang)) || voices.find((v) => /^en/i.test(v.lang));
      if (en) u.voice = en;
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(u);
    } catch (_) { /* speech synthesis is optional */ }
  }

  // Play the Dictionary API audio URL, falling back to the browser's speechSynthesis.
  function playPronunciation(data) {
    const word = (data && (data.query || (data.entry && data.entry.word))) || '';
    const url = data && (data.audioUrl || data.audio_url || (data.dictionary && data.dictionary.audio) || '');
    stopLookupAudio();
    if (url) {
      try {
        const audio = new Audio(url);
        state.lookup.attemptingAudio = audio;
        const fallback = () => {
          if (state.lookup.attemptingAudio === audio) {
            state.lookup.attemptingAudio = null;
            if (word) speakText(word);
          }
        };
        audio.onerror = fallback;
        const pr = audio.play();
        if (pr && pr.catch) pr.catch(fallback);
        return;
      } catch (_) { /* fall through to speech synthesis */ }
    }
    if (word) speakText(word);
  }

  /** Close the whole lookup stack (mode switch, outside click, file change). */
  function closeLookup() {
    const stack = state.lookupStack;
    if (!stack.length && !state.lookup.open) { hideLookupHost(); return; }
    stopLookupAudio();
    stack.forEach((L) => {
      L.open = false;
      if (L.controller) { try { L.controller.abort(); } catch (_) { /* ignore */ } }
    });
    state.lookupStack = [];
    syncLookupTop();
    hideLookupHost();
  }

  /** Close only the topmost popover layer; reveal the previous layer intact. */
  function closeLookupTop() {
    const stack = state.lookupStack;
    if (!stack.length) return;
    stopLookupAudio();
    const layer = stack.pop();
    layer.open = false;
    if (layer.controller) { try { layer.controller.abort(); } catch (_) { /* ignore */ } }
    syncLookupTop();
    if (!stack.length) { hideLookupHost(); return; }
    renderLookupPopover();
    positionLookupPopover();
  }

  /** Pop nested layers down to a breadcrumb index (inclusive). */
  function closeLookupTo(index) {
    const stack = state.lookupStack;
    if (!stack.length || index < 0 || index >= stack.length - 1) return;
    stopLookupAudio();
    while (stack.length - 1 > index) {
      const layer = stack.pop();
      layer.open = false;
      if (layer.controller) { try { layer.controller.abort(); } catch (_) { /* ignore */ } }
    }
    syncLookupTop();
    renderLookupPopover();
    positionLookupPopover();
  }

  function renderLookupSubhead(L) {
    const d = L.data && L.data.dictionary ? L.data.dictionary : null;
    const kind = L.data ? (L.data.kind === 'phrase' ? t('lookup.kindPhrase') : t('lookup.kindWord')) : '';
    const bits = [];
    if (d && d.phonetic) bits.push(`<span class="lk-phonetic" dir="ltr">${esc(d.phonetic)}</span>`);
    if (d && d.part_of_speech) bits.push(`<span class="lk-pos-chip" dir="ltr">${esc(d.part_of_speech)}</span>`);
    if (kind) bits.push(`<span class="lk-kind">${esc(kind)}</span>`);
    if (L.data && L.data.cached) bits.push(`<span class="lk-cached" title="${esc(t('lookup.cachedTitle'))}">${esc(t('lookup.cached'))}</span>`);
    return bits.length ? `<div class="lk-subhead">${bits.join('')}</div>` : '';
  }

  function renderLookupBody(data, L) {
    if (!data) return '';
    const d = data.dictionary || {};
    const ctx = data.context || null;
    const parts = [];
    const trMode = data.translation_mode === 'offline' ? 'offline' : 'online';
    const trErr = data.translation_error || null;
    const trEngine = data.translation_engine_label || data.translation_engine || 'Marian EN-FA';
    const offlineChip = (trMode === 'offline' && (data.translation || trErr))
      ? `<span class="lk-mode-chip offline" dir="auto">${esc(t('lookup.translationOffline', { engine: trEngine }))}</span>`
      : '';
    let translationHtml = '';
    if (data.translation) {
      translationHtml = `<div class="lk-translation" dir="rtl" lang="fa">${esc(data.translation)}</div>`;
      if (trMode === 'offline' && data.translation_fallback) {
        translationHtml += `<div class="lk-notice warn" role="status">${esc(t('lookup.translationOnlineFallback'))}</div>`;
      }
    } else if (trMode === 'offline' && trErr) {
      translationHtml = `<div class="lk-error" role="alert">${esc(translationErrorText(trErr, trEngine))}${data.translation_error_detail ? `<div class="translate-error-detail">${esc(data.translation_error_detail)}</div>` : ''}<div class="lk-error-actions"><button type="button" class="btn btn-ghost btn-sm" data-lk="use-online">${esc(t('lookup.useOnline'))}</button></div></div>`;
    } else {
      translationHtml = `<div class="lk-note">${esc(t('lookup.translationUnavailable'))}</div>`;
    }
    parts.push(`<section class="lk-section">
      <div class="lk-label">${esc(t('lookup.translationLabel'))}${offlineChip}</div>
      ${translationHtml}
    </section>`);
    if (data.kind === 'word' && d.found) {
      const defs = [];
      (d.entries || []).forEach((entry) => {
        (entry.definitions || []).slice(0, 2).forEach((def) => {
          // English definitions are interactive: click a word or select a phrase to nest a lookup.
          defs.push(`<div class="lk-def">${entry.part_of_speech ? `<span class="lk-pos" dir="ltr">${esc(entry.part_of_speech)}</span>` : ''}<span class="lk-def-text interactive-text" dir="ltr" lang="en">${tokenizeHtml(def.definition || '')}</span></div>`);
        });
      });
      parts.push(`<section class="lk-section">
        <div class="lk-label">${esc(t('lookup.dictionaryLabel'))}</div>
        <div class="lk-defs">${defs.join('')}</div>
      </section>`);
    } else if (data.kind === 'word' && d.reason === 'unavailable') {
      parts.push(`<section class="lk-section"><div class="lk-note">${esc(t('lookup.dictionaryUnavailable'))}</div></section>`);
    } else if (data.kind === 'word') {
      parts.push(`<section class="lk-section"><div class="lk-note">${esc(t('lookup.noDictionary'))}</div></section>`);
    } else {
      parts.push(`<section class="lk-section"><div class="lk-note">${esc(t('lookup.phraseNote'))}</div></section>`);
    }
    const examples = (d.examples || []).filter((ex) => ex && ex.en);
    if (examples.length) {
      parts.push(`<section class="lk-section">
        <div class="lk-label">${esc(t('lookup.examplesLabel'))}</div>
        <div class="lk-examples">${examples.map((ex) => `<div class="lk-example"><p class="lk-ex-en interactive-text" dir="ltr" lang="en">${tokenizeHtml(ex.en)}</p>${ex.fa ? `<p class="lk-ex-fa" dir="rtl" lang="fa">${esc(ex.fa)}</p>` : ''}</div>`).join('')}</div>
      </section>`);
    }
    if (ctx && ctx.text) {
      parts.push(`<section class="lk-section lk-context">
        <div class="lk-label">${esc(t('lookup.contextLabel'))}${ctx.timestamp ? ` <span class="lk-time" dir="ltr">${esc(ctx.timestamp)}</span>` : ''}</div>
        <p class="lk-ctx-en interactive-text" dir="ltr" lang="en">${tokenizeHtml(ctx.text)}</p>
        ${ctx.translation
          ? `<p class="lk-ctx-fa" dir="rtl" lang="fa">${esc(ctx.translation)}</p>`
          : `<p class="lk-note">${esc((ctx.translation_error || trErr) ? translationErrorText(ctx.translation_error || trErr, trEngine) : t('lookup.translationUnavailable'))}</p>`}
      </section>`);
    }
    const saved = !!(L.saved || data.saved);
    parts.push(`<div class="lk-actions">
      <button type="button" class="btn btn-primary btn-sm${saved ? ' is-saved' : ''}" data-lk="save" ${saved || L.saving ? 'disabled' : ''}>
        ${saved ? ICON.check : ICON.book}<span>${esc(saved ? t('lookup.saved') : (L.saving ? t('lookup.saving') : t('lookup.save')))}</span>
      </button>
      <button type="button" class="btn btn-ghost btn-sm lk-ai-btn" data-lk="ai" title="${esc(t('ai.askTitle'))}">
        ${ICON.sparkles}<span>${esc(t('ai.ask'))}</span>
      </button>
    </div>`);
    return parts.join('');
  }

  function renderLookupPopover() {
    const host = $('#lookup-popover');
    if (!host) return;
    const stack = state.lookupStack;
    const L = state.lookup;
    if (!stack.length || !L.open) {
      host.hidden = true;
      host.innerHTML = '';
      host.classList.remove('has-stack');
      delete host.dataset.depth;
      return;
    }
    const depth = stack.length;
    host.hidden = false;
    host.classList.toggle('has-stack', depth > 1);
    host.dataset.depth = String(depth);
    host.setAttribute('aria-label', t('lookup.title'));

    let stackBar = '';
    if (depth > 1) {
      const crumbs = stack.map((layer, idx) => {
        const last = idx === stack.length - 1;
        const sep = idx ? '<span class="lk-crumb-sep" aria-hidden="true">›</span>' : '';
        if (last) return `${sep}<span class="lk-crumb current" aria-current="true" dir="auto">${esc(layer.query)}</span>`;
        return `${sep}<button type="button" class="lk-crumb" data-lk-jump="${idx}" title="${esc(t('lookup.backTo', { word: layer.query }))}" dir="auto">${esc(layer.query)}</button>`;
      }).join('');
      stackBar = `<div class="lk-stack-bar">
        <button type="button" class="lk-back-btn" data-lk="back" title="${esc(t('lookup.back'))}" aria-label="${esc(t('lookup.back'))}">${ICON.back}<span>${esc(t('lookup.back'))}</span></button>
        <span class="lk-breadcrumbs" aria-label="${esc(t('lookup.crumbsAria'))}">${crumbs}</span>
        <span class="lk-depth-badge">${esc(t('lookup.stackDepth', { n: depth }))}</span>
      </div>`;
    }
    const underlays = depth > 1
      ? `<div class="lk-underlay lk-underlay-1" aria-hidden="true"></div>${depth > 2 ? '<div class="lk-underlay lk-underlay-2" aria-hidden="true"></div>' : ''}`
      : '';
    const head = `
      <div class="lk-head">
        <div class="lk-head-main">
          <div class="lk-word" id="lookup-word" dir="ltr" lang="en">${esc(L.query)}</div>
          ${renderLookupSubhead(L)}
        </div>
        <div class="lk-head-actions">
          <button type="button" class="lk-icon-btn" data-lk="audio" title="${esc(t('lookup.listen'))}" aria-label="${esc(t('lookup.listen'))}">${ICON.speaker}</button>
          <button type="button" class="lk-icon-btn" data-lk="close" title="${esc(t('lookup.close'))}" aria-label="${esc(t('lookup.close'))}">${ICON.close}</button>
        </div>
      </div>`;
    let body = '';
    if (L.loading) {
      const offlineLoading = state.settings.translationMode === 'offline'
        && !(state.translate.status && state.translate.status.loaded);
      const loadingLabel = offlineLoading
        ? t('lookup.loadingOffline', { word: L.query })
        : t('lookup.loading', { word: L.query });
      body = `<div class="lk-loading"><span class="spinner" aria-hidden="true"></span><span>${esc(loadingLabel)}</span></div>`;
    } else if (L.error && !L.data) {
      body = `<div class="lk-error" role="alert">${esc(L.error)}</div>
        <div class="lk-actions"><button type="button" class="btn btn-ghost btn-sm" data-lk="retry">${esc(t('lookup.retry'))}</button></div>`;
    } else {
      body = renderLookupBody(L.data, L);
    }
    host.innerHTML = `${underlays}<section class="lk-layer" role="document">${stackBar}${head}${body}</section>`;
  }

  function positionLookupPopover() {
    const host = $('#lookup-popover');
    const L = state.lookup;
    if (!host || !L.open || host.hidden) return;
    let rect = L.rect;
    if (L.anchorEl && L.anchorEl.isConnected && L.anchorEl.getBoundingClientRect) {
      const r = L.anchorEl.getBoundingClientRect();
      if (r.width || r.height) { rect = toPlainRect(r); L.rect = rect; }
    }
    if (!rect) {
      rect = { left: window.innerWidth / 2, top: window.innerHeight / 3, right: window.innerWidth / 2, bottom: window.innerHeight / 3, width: 0, height: 0 };
    }
    const vw = window.innerWidth, vh = window.innerHeight;
    const pw = host.offsetWidth || 340, ph = host.offsetHeight || 200;
    const gap = 10, margin = 10;
    let left = rect.left + rect.width / 2 - pw / 2;
    left = clamp(left, margin, Math.max(margin, vw - pw - margin));
    let top = rect.bottom + gap;
    if (top + ph > vh - margin) {
      const above = rect.top - gap - ph;
      top = above >= margin ? above : Math.max(margin, vh - ph - margin);
    }
    top = clamp(top, margin, Math.max(margin, vh - ph - margin));
    host.style.left = `${Math.round(left)}px`;
    host.style.top = `${Math.round(top)}px`;
  }

  async function saveLookupWord() {
    const L = state.lookup;
    const data = L.data;
    if (!data || L.saving || L.saved || data.saved) return;
    L.saving = true;
    renderLookupPopover();
    const d = data.dictionary || {};
    const ctx = data.context || {};
    const payload = {
      word: data.query || L.query,
      translation: data.translation || '',
      part_of_speech: d.part_of_speech || '',
      phonetic: d.phonetic || '',
      audio_url: d.audio || '',
      context_en: ctx.text || '',
      context_fa: ctx.translation || '',
      context_time: ctx.timestamp || '',
      examples: (d.examples || []).filter((ex) => ex && ex.en).map((ex) => ({ en: ex.en, fa: ex.fa || '' })),
      source: data.source || L.source || liveSourceName()
    };
    try {
      const res = await fetch('/api/vocab', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      const body = await safeJson(res);
      if (!res.ok) throw apiErrorFrom(res, body);
      L.saving = false;
      L.saved = true;
      if (L.data) L.data.saved = true;
      if (L.open && state.lookup === L) renderLookupPopover();
      toast(t(body && body.duplicate ? 'lookup.alreadySavedToast' : 'lookup.savedToast', { word: data.query }), 'success');
      refreshVocabAfterChange();
    } catch (err) {
      L.saving = false;
      if (L.open && state.lookup === L) renderLookupPopover();
      toast(`${t('lookup.saveFailed')} ${detailMessage(err)}`, 'error');
    }
  }

  // ------------------------------------------------------------------ Ollama (local AI tutor)

  const AI_CHIP_KEYS = {
    explain_context: 'ai.chipExplain',
    grammar: 'ai.chipGrammar',
    examples: 'ai.chipExamples',
    check_sentence: 'ai.chipCheck'
  };

  function ollamaModels() {
    const st = state.ollama.status;
    return st && st.available && Array.isArray(st.models) ? st.models.filter((m) => typeof m === 'string' && m) : [];
  }

  function ollamaAvailable() {
    return !!(state.ollama.status && state.ollama.status.available && ollamaModels().length);
  }

  function selectedOllamaModel() {
    const models = ollamaModels();
    if (!models.length) return '';
    const st = state.ollama.status || {};
    const savedModel = state.settings.ollamaModel;
    if (savedModel && models.includes(savedModel)) return savedModel;
    if (st.recommended && models.includes(st.recommended)) return st.recommended;
    return models[0];
  }

  function renderOllamaSettings() {
    const st = state.ollama.status;
    const loading = state.ollama.loading;
    const available = !!(st && st.available);
    const models = ollamaModels();
    const wrap = $('#ollama-settings');
    const badge = $('#ollama-status-badge');
    const textEl = $('#ollama-status-text');
    const sel = $('#ollama-model-select');
    const hint = $('#ollama-hint');
    const refresh = $('#btn-ollama-refresh');
    if (wrap) wrap.classList.toggle('is-offline', !loading && !available);
    if (badge) badge.className = `ollama-badge ${loading && !st ? 'checking' : (available ? 'online' : 'offline')}`;
    if (textEl) textEl.textContent = (loading && !st) ? t('ai.statusChecking') : (available ? t('ai.statusOnline') : t('ai.statusOffline'));
    if (refresh) {
      refresh.disabled = loading;
      refresh.classList.toggle('is-loading', loading);
    }
    if (hint) hint.textContent = !loading && !available ? t('ai.settingsOfflineHint') : t('ai.settingsHint');
    if (sel) {
      const model = selectedOllamaModel();
      if (available && model && model !== state.settings.ollamaModel) {
        state.settings.ollamaModel = model;
        saveState();
      }
      if (!available || !models.length) {
        sel.innerHTML = `<option value="">${esc(t(available ? 'ai.noModels' : 'ai.modelPlaceholder'))}</option>`;
        sel.value = '';
        sel.disabled = true;
      } else {
        sel.innerHTML = models.map((m) => {
          const rec = st && st.recommended === m;
          return `<option value="${esc(m)}">${esc(m)}${rec ? ` · ${esc(t('ai.recommended'))}` : ''}</option>`;
        }).join('');
        sel.value = model;
        sel.disabled = loading;
      }
    }
  }

  async function refreshOllamaStatus() {
    const reqId = ++state.ollama.reqId;
    state.ollama.loading = true;
    renderOllamaSettings();
    renderAiTutor();
    let status = null;
    try {
      const res = await fetch('/api/ollama/status');
      const data = await safeJson(res);
      if (res.ok && data && typeof data.available === 'boolean') status = data;
      else status = { available: false, models: [], recommended: '', error: 'status_failed' };
    } catch (_) {
      status = { available: false, models: [], recommended: '', error: 'network' };
    }
    if (reqId !== state.ollama.reqId) return state.ollama.status;
    state.ollama.status = status;
    state.ollama.loading = false;
    state.ollama.checkedAt = Date.now();
    const models = ollamaModels();
    if (models.length && !models.includes(state.settings.ollamaModel)) {
      state.settings.ollamaModel = (status && models.includes(status.recommended)) ? status.recommended : models[0];
      saveState();
    }
    renderOllamaSettings();
    renderAiTutor();
    return status;
  }

  async function ensureOllamaStatus(maxAgeMs = 5000) {
    if (state.ollama.status && !state.ollama.loading && (Date.now() - state.ollama.checkedAt) < maxAgeMs) {
      return state.ollama.status;
    }
    if (state.ollama.loading) {
      const started = Date.now();
      while (state.ollama.loading && (Date.now() - started) < 4000) {
        await new Promise((resolve) => setTimeout(resolve, 80));
      }
      if (state.ollama.status) return state.ollama.status;
    }
    return await refreshOllamaStatus();
  }

  function aiFormatText(text) {
    const blocks = [];
    let src = String(text == null ? '' : text);
    src = src.replace(/```([\s\S]*?)```/g, (_m, code) => {
      const clean = String(code).replace(/^[A-Za-z0-9_+-]*\n/, '');
      blocks.push(clean);
      return `\u0000B${blocks.length - 1}\u0000`;
    });
    const inline = [];
    src = src.replace(/`([^`\n]+)`/g, (_m, code) => {
      inline.push(String(code));
      return `\u0000I${inline.length - 1}\u0000`;
    });
    const lines = src.split('\n').map((line) => {
      let prefix = '';
      let body = line;
      let heading = false;
      if (/^\s*[-*\u2022]\s+/.test(body)) {
        prefix = '\u2022 ';
        body = body.replace(/^\s*[-*\u2022]\s+/, '');
      }
      if (/^#{1,4}\s+/.test(body)) {
        heading = true;
        body = body.replace(/^#{1,4}\s+/, '');
      }
      // Every English word in the answer becomes an interactive .wtok (same tokenizer as subtitles
      // and lookup popovers), while simple markdown (**bold**, lists, headings) stays readable.
      let out = '';
      let last = 0;
      const boldRe = /\*\*([^*\n]+)\*\*/g;
      let m;
      while ((m = boldRe.exec(body)) !== null) {
        if (m.index > last) out += tokenizeHtml(body.slice(last, m.index));
        out += `<strong>${tokenizeHtml(m[1])}</strong>`;
        last = m.index + m[0].length;
      }
      if (last < body.length) out += tokenizeHtml(body.slice(last));
      if (heading) out = `<strong class="ai-h">${out}</strong>`;
      return prefix + out;
    });
    let html = lines.join('<br>');
    html = html.replace(/\u0000B(\d+)\u0000/g, (_m, idx) => `<pre class="ai-code"><code>${esc(blocks[Number(idx)] || '')}</code></pre>`);
    html = html.replace(/\u0000I(\d+)\u0000/g, (_m, idx) => `<code>${esc(inline[Number(idx)] || '')}</code>`);
    return html;
  }
  function aiMessageHtml(m, idx) {
    const isUser = m.role === 'user';
    const canCopy = !isUser && !!m.content && !m.streaming;
    const meta = `<div class="ai-msg-meta">
      <span>${esc(isUser ? t('ai.you') : t('ai.tutor'))}</span>
      ${canCopy ? `<span class="ai-msg-tools"><button type="button" class="ai-copy-btn" data-ai-copy="${idx}" title="${esc(t('ai.copy'))}" aria-label="${esc(t('ai.copy'))}">${ICON.copy}</button></span>` : ''}
    </div>`;
    let inner = '';
    if (!isUser && m.thinking) {
      inner += `<details class="ai-thinking"><summary>${esc(t('ai.thinking'))}</summary><div class="ai-thinking-body">${esc(m.thinking)}</div></details>`;
    }
    if (!isUser && m.cpuFallback) {
      inner += `<div class="ai-fallback-note" role="note">${ICON.cpu}<span>${esc(t('ai.cpuFallback'))}</span></div>`;
    }
    if (!isUser && m.notice) {
      inner += `<div class="ai-notice-note" role="note">${esc(t('ai.thinkOnlyNotice'))}</div>`;
    }
    if (m.content) inner += `<div class="ai-answer-text">${aiFormatText(m.content)}</div>`;
    if (m.streaming) {
      inner += m.content ? '<span class="ai-cursor" aria-hidden="true"></span>' : '<span class="ai-typing" aria-hidden="true"><span></span><span></span><span></span></span>';
    } else if (m.cancelled && !m.content) {
      inner += `<span class="ai-cancelled-note">${esc(t('ai.cancelled'))}</span>`;
    }
    if (m.error) inner += `<div class="ai-error-text">${esc(m.errorText || t('ai.error'))}</div>`;
    return `<div class="ai-msg ${isUser ? 'user' : 'assistant'}" data-ai-idx="${idx}">${meta}<div class="ai-bubble${m.error ? ' error' : ''}">${inner}</div></div>`;
  }

  function renderAiMessages() {
    const A = state.ai;
    const host = $('#ai-messages');
    if (!host) return;
    if (!A.messages.length) {
      host.innerHTML = `<div class="ai-empty">${esc(t('ai.empty'))}</div>`;
      return;
    }
    host.innerHTML = A.messages.map(aiMessageHtml).join('');
    host.scrollTop = host.scrollHeight;
  }

  function scheduleAiMessagesRender() {
    const A = state.ai;
    if (A.renderRaf) return;
    A.renderRaf = requestAnimationFrame(() => {
      A.renderRaf = 0;
      renderAiMessages();
    });
  }

  function renderAiTutor() {
    const A = state.ai;
    const panel = $('#ai-tutor-panel');
    if (!panel) return;
    panel.hidden = !A.open;
    if (!A.open) return;
    const st = state.ollama.status;
    const loading = state.ollama.loading;
    const available = !!(st && st.available);
    const models = ollamaModels();
    const badge = $('#ai-panel-badge');
    const statusText = $('#ai-panel-status');
    const modelTag = $('#ai-model-tag');
    if (badge) badge.className = `ai-panel-badge ${loading && !st ? 'checking' : (available ? 'online' : 'offline')}`;
    if (statusText) statusText.textContent = (loading && !st) ? t('ai.statusChecking') : (available ? t('ai.statusOnline') : t('ai.statusOffline'));
    if (modelTag) modelTag.textContent = selectedOllamaModel() || '';
    const ctx = $('#ai-context');
    if (ctx) {
      const hasCtx = !!(A.word || A.context);
      ctx.hidden = !hasCtx;
      const wordEl = $('#ai-context-word');
      const sentEl = $('#ai-context-sentence');
      if (wordEl) { wordEl.textContent = A.word || ''; wordEl.hidden = !A.word; }
      if (sentEl) { sentEl.textContent = A.context || ''; sentEl.hidden = !A.context; }
    }
    const statusLine = $('#ai-status-line');
    if (statusLine) {
      if (!loading && st && !available) {
        statusLine.hidden = false;
        statusLine.textContent = t('ai.offlineBanner');
      } else if (!loading && available && !models.length) {
        statusLine.hidden = false;
        statusLine.textContent = t('ai.noModelHint');
      } else {
        statusLine.hidden = true;
        statusLine.textContent = '';
      }
    }
    $$('#ai-chips .ai-chip').forEach((chip) => {
      chip.classList.toggle('active', A.mode === chip.dataset.aiMode && A.streaming);
    });
    const input = $('#ai-input');
    if (input) input.placeholder = A.mode === 'check_sentence' ? t('ai.placeholderCheck') : t('ai.placeholder');
    const stopBtn = $('#ai-stop');
    if (stopBtn) stopBtn.hidden = !A.streaming;
    renderAiMessages();
  }

  function abortAiRequest(markCancelled = true) {
    const A = state.ai;
    if (A.controller) {
      try { A.controller.abort(); } catch (_) { /* ignore */ }
      A.controller = null;
    }
    if (A.streaming) {
      A.streaming = false;
      const last = A.messages[A.messages.length - 1];
      if (last && last.role === 'assistant' && last.streaming) {
        last.streaming = false;
        if (!last.content && !last.thinking && markCancelled) last.cancelled = true;
      }
    }
    if (A.renderRaf) {
      cancelAnimationFrame(A.renderRaf);
      A.renderRaf = 0;
    }
  }

  function autoGrowAiInput() {
    const el = $('#ai-input');
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(120, Math.max(38, el.scrollHeight || 38))}px`;
  }

  function openAiTutor(opts) {
    const o = opts || {};
    const lookup = state.lookup;
    const dataCtx = lookup.data && lookup.data.context ? lookup.data.context.text : '';
    const word = String(o.word || lookup.query || '').trim();
    const context = String(o.context || dataCtx || lookup.context || '').trim();
    const contextTime = o.contextTime || lookup.contextTime || '';
    const source = o.source || lookup.source || '';
    abortAiRequest(false);
    const A = state.ai;
    A.open = true;
    A.word = word;
    A.context = context.replace(/\s+/g, ' ').trim();
    A.contextTime = contextTime;
    A.source = source;
    A.mode = null;
    A.messages = [];
    A.streaming = false;
    A.controller = null;
    A.reqId += 1;
    // Keep any existing lookup stack intact so nested lookups opened from AI answers can
    // show Back/breadcrumbs over the previous word layer.
    mountOverlayPanels();
    renderAiTutor();
    if (!state.ollama.status || (Date.now() - state.ollama.checkedAt) > 12000) refreshOllamaStatus();
    const input = $('#ai-input');
    if (input) {
      input.value = '';
      autoGrowAiInput();
      setTimeout(() => { try { input.focus(); } catch (_) { /* ignore */ } }, 30);
    }
  }

  function closeAiTutor() {
    const A = state.ai;
    if (!A.open && !A.messages.length) return;
    abortAiRequest(true);
    A.open = false;
    A.reqId += 1;
    A.streaming = false;
    A.controller = null;
    const panel = $('#ai-tutor-panel');
    if (panel) panel.hidden = true;
  }

  async function sendAiPrompt(mode, question, displayText) {
    const A = state.ai;
    if (!A.open) return;
    abortAiRequest(true);
    const q = String(question || '').trim();
    const history = [];
    A.messages.forEach((m) => {
      if ((m.role === 'user' || m.role === 'assistant') && !m.streaming && !m.error && !m.cancelled && m.content) {
        history.push({ role: m.role, content: m.content });
      }
    });
    const userText = String(displayText || q || '').trim();
    A.messages.push({ role: 'user', content: userText, thinking: '', streaming: false });
    const assistant = { role: 'assistant', content: '', thinking: '', streaming: true, error: false, errorText: '', cpuFallback: false, notice: '' };
    A.messages.push(assistant);
    const reqId = ++A.reqId;
    A.streaming = true;
    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    A.controller = controller;
    renderAiTutor();
    try {
      const status = await ensureOllamaStatus(3000);
      if (!A.open || reqId !== A.reqId) return;
      const model = selectedOllamaModel();
      if (!status || !status.available) throw new ApiError('ollama_offline', '', 503);
      if (!model) throw new ApiError('ollama_no_model', '', 400);
      const res = await fetch('/api/ollama/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'text/event-stream' },
        body: JSON.stringify({
          model,
          word_or_phrase: A.word,
          context_sentence: A.context,
          question: q,
          mode,
          history: history.slice(-10)
        }),
        signal: controller ? controller.signal : undefined
      });
      if (!res.ok) {
        const data = await safeJson(res);
        throw apiErrorFrom(res, data);
      }
      const consumeBlock = (block) => {
        if (!block || reqId !== A.reqId) return;
        block.split(/\r?\n/).forEach((line) => {
          if (reqId !== A.reqId) return;
          if (!line.startsWith('data:')) return;
          const payload = line.slice(5).trim();
          if (!payload) return;
          let ev = null;
          try { ev = JSON.parse(payload); } catch (_) { return; }
          if (!ev || typeof ev !== 'object') return;
          if (ev.type === 'fallback') {
            assistant.cpuFallback = true;
            scheduleAiMessagesRender();
          } else if (ev.type === 'notice') {
            assistant.notice = ev.code || 'notice';
            scheduleAiMessagesRender();
          } else if (ev.type === 'thinking' && ev.delta) {
            assistant.thinking += String(ev.delta);
            scheduleAiMessagesRender();
          } else if ((ev.type === 'token' || ev.type === 'content') && ev.delta) {
            assistant.content += String(ev.delta);
            scheduleAiMessagesRender();
          } else if (ev.type === 'done') {
            if (ev.cpu_fallback) assistant.cpuFallback = true;
            if (ev.unclosed_think || ev.think_only) {
              if (ev.content) assistant.content = String(ev.content);
              assistant.thinking = '';
              assistant.notice = assistant.notice || 'think_only';
            } else if (!assistant.content && ev.content) {
              assistant.content = String(ev.content);
            }
            assistant.streaming = false;
          } else if (ev.type === 'error') {
            assistant.error = true;
            assistant.errorText = String(ev.message || t('ai.error'));
            assistant.streaming = false;
          }
        });
      };
      const reader = res.body && typeof res.body.getReader === 'function' ? res.body.getReader() : null;
      if (reader) {
        const decoder = new TextDecoder('utf-8');
        let buf = '';
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          if (reqId !== A.reqId) { try { reader.cancel(); } catch (_) { /* ignore */ } return; }
          buf += decoder.decode(value, { stream: true });
          buf = buf.replace(/\r\n/g, '\n');
          let idx;
          while ((idx = buf.indexOf('\n\n')) >= 0) {
            const block = buf.slice(0, idx);
            buf = buf.slice(idx + 2);
            consumeBlock(block);
          }
        }
        buf += decoder.decode();
        if (buf.trim()) consumeBlock(buf);
      } else {
        const text = await res.text();
        text.replace(/\r\n/g, '\n').split('\n\n').forEach(consumeBlock);
      }
      if (reqId !== A.reqId) return;
      assistant.streaming = false;
      // Never leave the learner with only an empty collapsed "Thinking" box: if the model
      // ended inside reasoning with no final answer, promote that text to the answer.
      if (!assistant.error && !assistant.content && assistant.thinking) {
        assistant.content = assistant.thinking;
        assistant.thinking = '';
        assistant.notice = assistant.notice || 'think_only';
      }
      if (!assistant.error && !assistant.content && !assistant.thinking) {
        assistant.error = true;
        assistant.errorText = t('ai.error');
      }
    } catch (err) {
      if (reqId !== A.reqId) return;
      assistant.streaming = false;
      if (err && err.name === 'AbortError') {
        if (!assistant.content && !assistant.thinking) assistant.cancelled = true;
      } else {
        assistant.error = true;
        assistant.errorText = err instanceof ApiError ? errorMessage(err.code, err.message, err.status) : t('ai.error');
      }
    } finally {
      if (reqId === A.reqId) {
        A.streaming = false;
        A.controller = null;
        if (A.mode === mode) A.mode = null;
        if (A.renderRaf) { cancelAnimationFrame(A.renderRaf); A.renderRaf = 0; }
        renderAiTutor();
      }
    }
  }

  function triggerAiChip(mode) {
    const A = state.ai;
    if (!A.open || !AI_CHIP_KEYS[mode]) return;
    const input = $('#ai-input');
    const typed = input ? input.value.trim() : '';
    if (mode === 'check_sentence' && !typed) {
      abortAiRequest(true);
      A.mode = 'check_sentence';
      A.reqId += 1;
      A.messages.push({
        role: 'assistant',
        content: t('ai.checkPrompt', { word: A.word || t('ai.thisWord') }),
        thinking: '', streaming: false
      });
      renderAiTutor();
      if (input) {
        input.placeholder = t('ai.placeholderCheck');
        try { input.focus(); } catch (_) { /* ignore */ }
      }
      return;
    }
    if (input) { input.value = ''; autoGrowAiInput(); }
    A.mode = mode;
    const question = mode === 'check_sentence' ? typed : '';
    const displayText = typed || t(AI_CHIP_KEYS[mode]) || '';
    sendAiPrompt(mode, question, displayText);
  }

  function handleAiSubmit() {
    const A = state.ai;
    const input = $('#ai-input');
    if (!A.open || !input) return;
    const text = input.value.replace(/\s+$/g, '').trim();
    if (!text) return;
    const mode = A.mode === 'check_sentence' ? 'check_sentence' : 'chat';
    input.value = '';
    autoGrowAiInput();
    sendAiPrompt(mode, text, text);
  }

  // ------------------------------------------------------------------ vocabulary notebook

  function refreshVocabAfterChange() {
    if (state.mode === 'vocab') loadVocab();
    else refreshVocabStats();
  }

  function refreshVocabStats() {
    fetch('/api/vocab?limit=1')
      .then((res) => safeJson(res).then((data) => ({ res, data })))
      .then(({ res, data }) => {
        if (!res.ok || !data || !data.stats) return;
        state.vocab.stats = data.stats;
        if (!state.vocab.loaded) state.vocab.total = Number(data.stats.all) || 0;
        renderVocabBadge();
      })
      .catch(() => { /* offline is fine */ });
  }

  function renderVocabBadge() {
    const badge = $('#vocab-tab-count');
    if (!badge) return;
    const total = state.vocab.stats ? Number(state.vocab.stats.all) || 0 : 0;
    badge.hidden = total <= 0;
    badge.textContent = String(total);
  }

  async function loadVocab() {
    const V = state.vocab;
    const reqId = ++V.reqId;
    V.loading = true;
    V.error = null;
    renderVocab();
    try {
      const params = new URLSearchParams({ q: V.q, filter: V.filter, limit: '300' });
      const res = await fetch(`/api/vocab?${params.toString()}`);
      const data = await safeJson(res);
      if (reqId !== V.reqId) return;
      if (!res.ok) throw apiErrorFrom(res, data);
      V.items = Array.isArray(data.items) ? data.items : [];
      V.total = Number(data.total) || V.items.length;
      V.stats = data.stats || V.stats;
      V.loaded = true;
    } catch (err) {
      if (reqId !== V.reqId) return;
      V.error = err instanceof ApiError ? detailMessage(err) : t('vocab.loadFailed');
    }
    if (reqId !== V.reqId) return;
    V.loading = false;
    renderVocab();
    renderVocabBadge();
  }

  function formatVocabDate(iso) {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso || '');
    try {
      return d.toLocaleDateString(state.uiLang === 'fa' ? 'fa-IR' : 'en-GB', { year: 'numeric', month: 'short', day: 'numeric' });
    } catch (_) { return d.toISOString().slice(0, 10); }
  }

  function vocabItemHtml(it) {
    const examples = Array.isArray(it.examples) ? it.examples.filter((ex) => ex && ex.en) : [];
    const kindLabel = t(it.kind === 'phrase' ? 'vocab.kindPhrase' : 'vocab.kindWord');
    const playLabel = t('vocab.play'), delLabel = t('vocab.delete');
    const contextHtml = it.context_en
      ? `<div class="vocab-context">
          <div class="vocab-ctx-head"><span>${esc(t('vocab.context'))}</span>${it.context_time ? `<span class="vocab-ctx-time" dir="ltr">${esc(it.context_time)}</span>` : ''}</div>
          <p class="vocab-ctx-en" dir="ltr" lang="en">${esc(it.context_en)}</p>
          ${it.context_fa ? `<p class="vocab-ctx-fa" dir="rtl" lang="fa">${esc(it.context_fa)}</p>` : ''}
        </div>` : '';
    const examplesHtml = examples.length
      ? `<div class="vocab-examples"><div class="vocab-ex-head">${esc(t('vocab.examples'))}</div>${examples.map((ex) => `<div class="vocab-ex"><p class="vocab-ex-en" dir="ltr" lang="en">${esc(ex.en)}</p>${ex.fa ? `<p class="vocab-ex-fa" dir="rtl" lang="fa">${esc(ex.fa)}</p>` : ''}</div>`).join('')}</div>`
      : '';
    const date = formatVocabDate(it.created_at);
    return `<article class="vocab-item" data-id="${it.id}">
      <div class="vocab-item-main">
        <div class="vocab-item-top">
          <span class="vocab-word" dir="ltr" lang="en">${esc(it.word)}</span>
          ${it.phonetic ? `<span class="vocab-phonetic" dir="ltr">${esc(it.phonetic)}</span>` : ''}
          ${it.part_of_speech ? `<span class="vocab-pos" dir="ltr">${esc(it.part_of_speech)}</span>` : ''}
          <span class="vocab-kind">${esc(kindLabel)}</span>
        </div>
        <div class="vocab-translation" dir="rtl" lang="fa">${esc(it.translation || '—')}</div>
        ${contextHtml}
        ${examplesHtml}
        <div class="vocab-meta">
          <span>${esc(t('vocab.addedOn', { date }))}</span>
          ${it.source ? `<span class="vocab-source">· ${esc(t('vocab.source'))}: <span dir="auto">${esc(it.source)}</span></span>` : ''}
        </div>
      </div>
      <div class="vocab-item-actions">
        <button type="button" class="icon-btn btn-sm" data-vocab-action="ai" title="${esc(t('ai.askTitle'))}" aria-label="${esc(t('ai.ask'))}">${ICON.sparkles}</button>
        <button type="button" class="icon-btn btn-sm" data-vocab-action="play" title="${esc(playLabel)}" aria-label="${esc(playLabel)}">${ICON.speaker}</button>
        <button type="button" class="icon-btn btn-sm danger" data-vocab-action="delete" title="${esc(delLabel)}" aria-label="${esc(delLabel)}">${ICON.trash}</button>
      </div>
    </article>`;
  }

  function renderVocab() {
    const V = state.vocab;
    const list = $('#vocab-list');
    if (!list) return;
    const summary = $('#vocab-summary');
    if (summary) summary.textContent = t('vocab.summary', { total: V.stats.all || 0, words: V.stats.words || 0, phrases: V.stats.phrases || 0 });
    $$('#vocab-filters .filter-chip').forEach((chip) => {
      const active = chip.dataset.filter === V.filter;
      chip.classList.toggle('active', active);
      chip.setAttribute('aria-pressed', String(active));
    });
    const loadingEl = $('#vocab-loading'), errorEl = $('#vocab-error'), emptyEl = $('#vocab-empty');
    const emptyTitle = $('#vocab-empty-title'), emptyText = $('#vocab-empty-text');
    if (loadingEl) loadingEl.hidden = !(V.loading && !V.loaded);
    if (errorEl) { errorEl.hidden = !V.error; errorEl.textContent = V.error || ''; }
    const hasItems = V.items.length > 0;
    if (emptyEl) {
      emptyEl.hidden = hasItems || !!V.error || (V.loading && !V.loaded);
      if (!emptyEl.hidden) {
        const statsAll = Number(V.stats.all) || 0;
        if (V.q) { emptyTitle.textContent = t('vocab.noMatchTitle'); emptyText.textContent = t('vocab.noMatchText', { q: V.q }); }
        else if (statsAll === 0) { emptyTitle.textContent = t('vocab.emptyTitle'); emptyText.textContent = t('vocab.emptyText'); }
        else { emptyTitle.textContent = t('vocab.noneInFilterTitle'); emptyText.textContent = t('vocab.noneInFilterText'); }
      }
    }
    list.innerHTML = hasItems ? V.items.map(vocabItemHtml).join('') : '';
  }

  async function deleteVocabEntry(id) {
    const it = state.vocab.items.find((x) => Number(x.id) === Number(id));
    try {
      const res = await fetch(`/api/vocab/${encodeURIComponent(id)}`, { method: 'DELETE' });
      const data = await safeJson(res);
      if (!res.ok) throw apiErrorFrom(res, data);
      toast(t('vocab.deleted', { word: it ? it.word : '' }), 'info');
      await loadVocab();
    } catch (err) {
      toast(`${t('vocab.deleteFailed')} ${detailMessage(err)}`, 'error');
    }
  }

  function exportVocab(format) {
    if (!(Number(state.vocab.stats.all) > 0)) { toast(t('vocab.exportEmpty'), 'info'); return; }
    const fname = format === 'json' ? 'tinyasr_vocabulary.json' : 'tinyasr_vocabulary.csv';
    const a = document.createElement('a');
    a.href = `/api/vocab/export?format=${encodeURIComponent(format)}`;
    a.download = fname;
    a.style.display = 'none';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => a.remove(), 500);
    toast(t('vocab.exported', { name: fname }), 'success');
  }

  // ------------------------------------------------------------------ temp storage widget

  function scheduleTempRefresh(delay = 350) {
    clearTimeout(state.temp.timer);
    state.temp.timer = setTimeout(() => { refreshTempStatus(); }, delay);
  }

  async function refreshTempStatus() {
    const reqId = ++state.temp.reqId;
    try {
      const res = await fetch('/api/temp-status');
      const data = await safeJson(res);
      if (reqId !== state.temp.reqId || !res.ok || !data) return;
      state.temp.data = data;
      renderTemp();
    } catch (_) { /* server may be offline */ }
  }

  function renderTemp() {
    const d = state.temp.data;
    const val = $('#temp-usage'), pathEl = $('#temp-path'), btn = $('#btn-temp-clean'), label = $('#btn-temp-clean-label');
    if (!val) return;
    if (!d) { val.textContent = '—'; if (pathEl) pathEl.textContent = ''; return; }
    val.textContent = formatBytes(Number(d.total_bytes) || 0);
    val.title = t('storage.usageTitle');
    if (pathEl) { pathEl.textContent = d.path || ''; pathEl.title = d.path || ''; }
    if (btn) btn.disabled = state.temp.cleaning || !(Number(d.total_bytes) > 0);
    if (label) label.textContent = state.temp.cleaning ? t('storage.cleaning') : t('storage.clean');
  }

  async function cleanTempNow() {
    if (state.temp.cleaning) return;
    state.temp.cleaning = true;
    renderTemp();
    try {
      const res = await fetch('/api/temp-clean', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ keep_file_id: state.file ? state.file.id : null })
      });
      const data = await safeJson(res);
      if (!res.ok) throw apiErrorFrom(res, data);
      if (data && data.status) state.temp.data = data.status;
      toast(t('storage.cleaned', { size: formatBytes(Number(data && data.freed_bytes) || 0) }), 'success');
    } catch (err) {
      toast(`${t('err.temp_clean_failed')} ${detailMessage(err)}`, 'error');
    }
    state.temp.cleaning = false;
    renderTemp();
    refreshTempStatus();
  }

  // ------------------------------------------------------------------ events

  function bindEvents() {
    // header
    $$('#ui-lang-switch .lang-btn').forEach((btn) => btn.addEventListener('click', () => setUiLang(btn.dataset.uilang)));
    $('#theme-toggle').addEventListener('click', toggleTheme);

    // upload / dropzone
    const openFilePicker = () => {
      if (state.upload.active) return;
      if (hasElectronBridge()) pickLocalFileElectron();
      else fileInput.click();
    };
    $('#dropzone').addEventListener('click', openFilePicker);
    $('#dropzone').addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openFilePicker(); }
    });
    fileInput.addEventListener('click', (e) => e.stopPropagation());
    fileInput.addEventListener('change', () => {
      const f = fileInput.files && fileInput.files[0];
      fileInput.value = '';
      if (f) uploadFile(f);
    });
    $('#btn-change-file').addEventListener('click', () => { if (!isBatchBusy()) openFilePicker(); });
    $('#btn-remove-file').addEventListener('click', removeFile);

    const hasFiles = (e) => !!(e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files'));
    const setDragging = (on) => {
      uploadCard.classList.toggle('dragging', on);
      const title = $('#dropzone .dz-title');
      if (title) title.textContent = t(on ? 'upload.dragging' : 'upload.title');
    };
    window.addEventListener('dragover', (e) => { if (hasFiles(e)) e.preventDefault(); });
    window.addEventListener('drop', (e) => { if (hasFiles(e)) e.preventDefault(); });
    uploadCard.addEventListener('dragenter', (e) => { if (hasFiles(e)) { e.preventDefault(); setDragging(true); } });
    uploadCard.addEventListener('dragover', (e) => { if (hasFiles(e)) { e.preventDefault(); if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy'; setDragging(true); } });
    uploadCard.addEventListener('dragleave', (e) => { if (!uploadCard.contains(e.relatedTarget)) setDragging(false); });
    uploadCard.addEventListener('drop', (e) => {
      e.preventDefault(); e.stopPropagation();
      setDragging(false);
      const files = e.dataTransfer ? e.dataTransfer.files : null;
      if (!files || !files.length) return;
      if (files.length > 1) toast(t('upload.onlyOne'), 'info');
      const dropped = files[0];
      if (hasElectronBridge() && typeof window.electronAPI.getPathForFile === 'function') {
        let localPath = '';
        try { localPath = window.electronAPI.getPathForFile(dropped) || ''; } catch (_) { localPath = ''; }
        if (localPath) {
          const prevId = state.file ? state.file.id : null;
          adoptLocalPath(localPath, prevId);
          return;
        }
      }
      uploadFile(dropped);
    });

    // mode tabs
    $$('#mode-tabs .mode-tab').forEach((tab) => tab.addEventListener('click', () => setMode(tab.dataset.mode)));

    // settings
    $('#lang-select').addEventListener('change', onLanguageChanged);
    $$('#format-grid input[data-format]').forEach((cb) => cb.addEventListener('change', () => {
      state.settings.formats[cb.dataset.format] = cb.checked;
      saveState();
      renderSettings();
    }));
    $('#output-dir').addEventListener('input', (e) => { state.settings.outputDir = e.target.value; saveState(); });
    $('#output-dir').addEventListener('change', (e) => {
      state.settings.outputDir = e.target.value.trim() || 'output/ui';
      e.target.value = state.settings.outputDir;
      saveState();
    });
    $('#threads-range').addEventListener('input', (e) => {
      state.settings.threads = clamp(Number(e.target.value) || 1, 1, state.health ? state.health.max_threads : 64);
      setRangeFill(e.target);
      $('#threads-value').textContent = t('controls.threadsValue', { n: state.settings.threads });
      saveState();
    });
    $('#threads-range').addEventListener('change', scheduleLiveReconnect);
    $$('#beam-seg .seg-btn').forEach((btn) => btn.addEventListener('click', () => {
      const beam = Number(btn.dataset.beam);
      if (![1, 2, 4].includes(beam) || state.settings.beam === beam) return;
      state.settings.beam = beam;
      saveState();
      renderSettings();
      scheduleLiveReconnect();
    }));
    $('#para-toggle').addEventListener('change', (e) => {
      state.settings.paragraphs = !!e.target.checked;
      saveState();
      scheduleLiveReconnect();
    });

    // batch actions
    $('#btn-start').addEventListener('click', startBatch);
    $('#btn-cancel').addEventListener('click', cancelBatch);

    // direct URL input
    $('#btn-load-url').addEventListener('click', loadDirectUrl);
    $('#url-input').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); loadDirectUrl(); }
    });
    $('#url-input').addEventListener('input', () => setUrlError(null));

    // temp storage widget
    $('#btn-temp-clean').addEventListener('click', cleanTempNow);

    // live controls
    $('#overlay-size').addEventListener('input', (e) => { state.live.overlaySize = clamp(Number(e.target.value) || 28, 16, 56); applyOverlayStyle(); saveState(); });
    $('#overlay-backdrop').addEventListener('input', (e) => { state.live.overlayBackdrop = clamp(Number(e.target.value) || 0, 0, 90); applyOverlayStyle(); saveState(); });
    $('#btn-reset-overlay-pos').addEventListener('click', resetOverlayPosition);
    initOverlayDrag();
    $('#auto-pause-toggle').addEventListener('change', (e) => { state.settings.autoPauseLookup = !!e.target.checked; saveState(); });

    // translation mode (Online / Offline local model) settings
    const translationSelect = $('#translation-mode-select');
    if (translationSelect) translationSelect.addEventListener('change', (e) => setTranslationChoice(e.target.value));
    const fallbackToggle = $('#translate-fallback-toggle');
    if (fallbackToggle) fallbackToggle.addEventListener('change', (e) => { state.settings.translationFallback = !!e.target.checked; saveState(); });
    const translateSettings = $('#translate-settings');
    if (translateSettings) {
      translateSettings.addEventListener('click', (e) => {
        const actionBtn = e.target.closest ? e.target.closest('[data-translate-action]') : null;
        if (!actionBtn) return;
        const action = actionBtn.dataset.translateAction;
        if (action === 'refresh') refreshTranslateStatus();
        else if (action === 'online') setTranslationMode('online');
      });
    }

    // Ollama local AI tutor settings
    $('#btn-ollama-refresh').addEventListener('click', () => { refreshOllamaStatus(); });
    $('#ollama-model-select').addEventListener('change', (e) => {
      state.settings.ollamaModel = String(e.target.value || '');
      saveState();
      renderAiTutor();
    });

    // AI tutor panel
    const aiPanel = $('#ai-tutor-panel');
    if (aiPanel) {
      aiPanel.addEventListener('click', (e) => {
        const copyBtn = e.target.closest ? e.target.closest('[data-ai-copy]') : null;
        if (copyBtn) {
          const idx = Number(copyBtn.dataset.aiCopy);
          const msg = state.ai.messages[idx];
          if (msg && msg.content) {
            copyText(msg.content).then((ok) => toast(t(ok ? 'ai.copied' : 'toast.copyFailed'), ok ? 'success' : 'error'));
          }
          return;
        }
        const chip = e.target.closest ? e.target.closest('[data-ai-mode]') : null;
        if (chip) { triggerAiChip(chip.dataset.aiMode); return; }
        const actBtn = e.target.closest ? e.target.closest('[data-ai]') : null;
        if (!actBtn) return;
        const act = actBtn.dataset.ai;
        if (act === 'close') closeAiTutor();
        else if (act === 'refresh') refreshOllamaStatus();
      });
    }
    const aiForm = $('#ai-form');
    if (aiForm) {
      aiForm.addEventListener('submit', (e) => { e.preventDefault(); handleAiSubmit(); });
    }
    const aiInput = $('#ai-input');
    if (aiInput) {
      aiInput.addEventListener('input', autoGrowAiInput);
      aiInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
          e.preventDefault();
          handleAiSubmit();
        }
      });
    }
    const aiStop = $('#ai-stop');
    if (aiStop) {
      aiStop.addEventListener('click', () => {
        abortAiRequest(true);
        state.ai.reqId += 1;
        renderAiTutor();
      });
    }
    // Clickable words + selectable phrases inside AI tutor answers -> stacked lookup popover.
    const aiMessagesEl = $('#ai-messages');
    if (aiMessagesEl) {
      const aiAnswerElFor = (node) => {
        if (!node) return null;
        const el = node.nodeType === 1 ? node : node.parentElement;
        return el && el.closest ? (el.closest('.ai-answer-text') || el.closest('.ai-bubble')) : null;
      };
      aiMessagesEl.addEventListener('click', (e) => {
        const tok = e.target.closest ? e.target.closest('.wtok') : null;
        if (!tok) return;
        const answerEl = tok.closest('.ai-answer-text');
        if (!answerEl) return;
        const sel = window.getSelection ? window.getSelection() : null;
        if (sel && !sel.isCollapsed && String(sel.toString() || '').trim() && answerEl.contains(sel.anchorNode)) return;
        let before = 0;
        try {
          const r = document.createRange();
          r.selectNodeContents(answerEl);
          if (tok.firstChild) r.setEnd(tok.firstChild, 0); else r.setEndBefore(tok);
          before = r.toString().length;
        } catch (_) { before = 0; }
        const word = tok.dataset.w || tok.textContent || '';
        if (!word) return;
        const context = findSentence(answerEl.textContent || '', before, word.length);
        const rect = tok.getBoundingClientRect ? tok.getBoundingClientRect() : null;
        openLookup({
          query: word,
          context: context || '',
          contextTime: state.ai.contextTime || '',
          source: state.ai.source || liveSourceName(),
          rect: rect
        }, { stacked: true });
        e.preventDefault();
        e.stopPropagation();
      });
      let aiSelTimer = 0;
      const scheduleAiSelectionLookup = () => {
        clearTimeout(aiSelTimer);
        aiSelTimer = setTimeout(() => {
          const sel = window.getSelection ? window.getSelection() : null;
          if (!sel || sel.isCollapsed || !sel.rangeCount) return;
          const range = sel.getRangeAt(0);
          let text = String(sel.toString() || '').replace(/\s+/g, ' ').trim();
          if (!text) return;
          if (text.length > 300) text = text.slice(0, 300).trim();
          const answerEl = aiAnswerElFor(range.startContainer);
          if (!answerEl || !aiMessagesEl.contains(answerEl)) return;
          if (!(answerEl === range.startContainer || answerEl.contains(range.startContainer))) return;
          let before = 0;
          try {
            const r = document.createRange();
            r.selectNodeContents(answerEl);
            r.setEnd(range.startContainer, range.startOffset);
            before = r.toString().length;
          } catch (_) { before = 0; }
          const context = findSentence(answerEl.textContent || '', before, text.length);
          lastSelectionLookupAt = Date.now();
          openLookup({
            query: text,
            context: context || '',
            contextTime: state.ai.contextTime || '',
            source: state.ai.source || liveSourceName(),
            rect: range.getBoundingClientRect()
          }, { stacked: true });
        }, 10);
      };
      aiMessagesEl.addEventListener('mouseup', (e) => {
        if (e.target.closest && e.target.closest('[data-ai-copy]')) return;
        scheduleAiSelectionLookup();
      });
      aiMessagesEl.addEventListener('keyup', (e) => {
        if (e.key === 'Shift' || e.shiftKey) scheduleAiSelectionLookup();
      });
    }
    $('#btn-export-srt').addEventListener('click', () => exportLive('srt'));
    $('#btn-export-txt').addEventListener('click', () => exportLive('txt'));
    $('#btn-live-clear').addEventListener('click', clearLiveTranscript);

    // fullscreen: the PLAYER WRAPPER (video + subtitle overlay) goes fullscreen, never the bare video
    $('#btn-fullscreen').addEventListener('click', (e) => {
      toggleFullscreen();
      if (e.currentTarget && e.currentTarget.blur) e.currentTarget.blur();
    });
    playerShell.addEventListener('dblclick', (e) => { if (e.target === videoEl) toggleFullscreen(); });
    // Focusing inputs inside the shell must never scroll the wrapper (overflow:hidden is still
    // programmatically scrollable in fullscreen): snap it back so the video/overlay stay aligned.
    playerShell.addEventListener('scroll', () => {
      if (playerShell.scrollTop !== 0) playerShell.scrollTop = 0;
      if (playerShell.scrollLeft !== 0) playerShell.scrollLeft = 0;
    }, { passive: true });
    playerShell.addEventListener('mousemove', () => { if (isFullscreen()) scheduleToolsHide(); }, { passive: true });
    playerShell.addEventListener('touchstart', () => { if (isFullscreen()) scheduleToolsHide(); }, { passive: true });
    document.addEventListener('fullscreenchange', handleFullscreenChangeEvent);
    document.addEventListener('webkitfullscreenchange', handleFullscreenChangeEvent);

    // "Jump to latest ↓" resumes auto-scroll after the reader scrolled up
    $('#btn-jump-latest').addEventListener('click', (e) => {
      resumeAutoScroll();
      if (e.currentTarget && e.currentTarget.blur) e.currentTarget.blur();
    });

    // live transcript: click a word for lookup, click a cue background / press Enter to seek
    const cueList = $('#cue-list');
    cueList.addEventListener('click', (e) => {
      const sel = window.getSelection ? window.getSelection() : null;
      if (sel && !sel.isCollapsed && String(sel.toString() || '').trim() && cueList.contains(sel.anchorNode)) return;
      const tok = e.target.closest ? e.target.closest('.wtok') : null;
      if (tok && cueList.classList.contains('interactive')) {
        if (handleTokenActivate(tok, cueList, cueLookupContext)) { e.preventDefault(); e.stopPropagation(); return; }
      }
      const cue = e.target.closest('.cue');
      if (!cue) return;
      const start = Number(cue.dataset.start);
      if (e.detail > 0) { try { cue.blur(); } catch (_) { /* ignore */ } }
      if (Number.isFinite(start)) seekTo(start + 0.01);
    });
    cueList.addEventListener('keydown', (e) => {
      const cue = e.target.closest ? e.target.closest('.cue') : null;
      if (!cue || e.target !== cue) return;
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault(); e.stopPropagation();
        const start = Number(cue.dataset.start);
        if (Number.isFinite(start)) seekTo(start + 0.01);
      }
    });
    const onCueSelection = () => setTimeout(() => {
      if (!cueList.classList.contains('interactive')) return;
      handleSelectionLookup(cueList, cueLookupContext);
    }, 0);
    cueList.addEventListener('mouseup', onCueSelection);
    cueList.addEventListener('keyup', (e) => { if (e.key === 'Shift' || e.shiftKey) onCueSelection(); });

    // interactive English words inside the overlay and the partial cue
    bindLearningContainer($('#subtitle-text'), () => overlayLookupContext());
    bindLearningContainer($('#partial-text'), () => partialLookupContext());

    // smart auto-scroll for the live transcript: only genuine user scroll-up pauses it
    const scrollBox = $('#transcript-scroll');
    scrollBox.addEventListener('scroll', onTranscriptScroll, { passive: true });
    scrollBox.addEventListener('wheel', (e) => {
      if (e.deltaY < 0) {
        markUserScrolling(500);
        pauseAutoScrollForReading();
      }
    }, { passive: true });
    let touchStartY = null;
    scrollBox.addEventListener('touchstart', (e) => {
      state.live.progUntil = 0;
      touchStartY = e.touches && e.touches[0] ? e.touches[0].clientY : null;
      markUserScrolling(700);
    }, { passive: true });
    scrollBox.addEventListener('touchmove', (e) => {
      const y = e.touches && e.touches[0] ? e.touches[0].clientY : null;
      if (touchStartY != null && y != null && y > touchStartY + 4) {
        markUserScrolling(700);
        pauseAutoScrollForReading();
      }
      touchStartY = y;
    }, { passive: true });
    scrollBox.addEventListener('touchend', () => { touchStartY = null; }, { passive: true });
    scrollBox.addEventListener('pointerdown', () => {
      state.live.progUntil = 0;
      state.live.pointerScrolling = true;
      state.live.lastScrollTop = scrollBox.scrollTop;
    }, { passive: true });
    const endPointerScroll = () => { state.live.pointerScrolling = false; };
    scrollBox.addEventListener('pointerup', endPointerScroll, { passive: true });
    scrollBox.addEventListener('pointercancel', endPointerScroll, { passive: true });
    window.addEventListener('pointerup', endPointerScroll, { passive: true });
    scrollBox.addEventListener('keydown', (e) => {
      if (['PageUp', 'ArrowUp', 'Home'].includes(e.key)) {
        markUserScrolling(600);
        state.live.lastScrollTop = scrollBox.scrollTop;
      }
    });

    // lookup popover (supports nested/stacked lookup cards)
    const pop = $('#lookup-popover');
    pop.addEventListener('click', (e) => {
      const jumpBtn = e.target.closest ? e.target.closest('[data-lk-jump]') : null;
      if (jumpBtn) {
        const idx = Number(jumpBtn.dataset.lkJump);
        if (Number.isFinite(idx)) closeLookupTo(idx);
        e.preventDefault();
        return;
      }
      const btn = e.target.closest ? e.target.closest('[data-lk]') : null;
      if (btn) {
        const act = btn.dataset.lk;
        if (act === 'close' || act === 'back') closeLookupTop();
        else if (act === 'audio') { if (state.lookup.data) playPronunciation(state.lookup.data); }
        else if (act === 'retry') retryLookup();
        else if (act === 'use-online') { setTranslationMode('online'); retryLookup(); }
        else if (act === 'save') saveLookupWord();
        else if (act === 'ai') {
          const L = state.lookup;
          const ctx = (L.data && L.data.context) || null;
          openAiTutor({
            word: L.query,
            context: (ctx && ctx.text) || L.context || '',
            contextTime: (ctx && ctx.timestamp) || L.contextTime || '',
            source: L.source
          });
        }
        return;
      }
      // Clicking an English word inside definitions / examples / the movie context opens a
      // nested lookup layer on top of the current card (the parent stays intact underneath).
      const tok = e.target.closest ? e.target.closest('.lk-layer .wtok') : null;
      if (!tok) return;
      const layerEl = pop.querySelector('.lk-layer');
      const sel = window.getSelection ? window.getSelection() : null;
      if (sel && !sel.isCollapsed && String(sel.toString() || '').trim() && layerEl && layerEl.contains(sel.anchorNode)) return;
      const L = state.lookup;
      if (!L || !L.open) return;
      const box = tok.closest('.lk-def-text, .lk-ex-en, .lk-ctx-en');
      const ctx = box ? String(box.textContent || '').replace(/\s+/g, ' ').trim() : (L.context || '');
      openLookup({
        query: tok.dataset.w || tok.textContent || '',
        context: ctx,
        contextTime: L.contextTime || '',
        source: L.source || ''
      }, { stacked: true });
      e.preventDefault();
      e.stopPropagation();
    });
    // Selecting an English phrase inside the popover also opens a nested lookup layer.
    let lookupSelTimer = 0;
    const scheduleLookupSelection = () => {
      clearTimeout(lookupSelTimer);
      lookupSelTimer = setTimeout(() => {
        if (!state.lookupStack.length) return;
        const layerEl = pop.querySelector('.lk-layer');
        if (!layerEl) return;
        const sel = window.getSelection ? window.getSelection() : null;
        if (!sel || sel.isCollapsed || !sel.rangeCount) return;
        const anc = sel.getRangeAt(0).commonAncestorContainer;
        if (!layerEl.contains(anc) && anc !== layerEl) return;
        const info = getSelectionInfo(layerEl);
        if (!info) return;
        const L = state.lookup;
        if (!L || !L.open) return;
        const hostEl = info.hostEl;
        const box = hostEl && hostEl.closest ? hostEl.closest('.lk-def-text, .lk-ex-en, .lk-ctx-en') : null;
        const ctx = box ? String(box.textContent || '').replace(/\s+/g, ' ').trim() : (L.context || '');
        lastSelectionLookupAt = Date.now();
        openLookup({
          query: info.text,
          context: ctx,
          contextTime: L.contextTime || '',
          source: L.source || '',
          rect: info.rect
        }, { stacked: true });
      }, 10);
    };
    pop.addEventListener('mouseup', (e) => {
      if (e.target.closest && e.target.closest('[data-lk], [data-lk-jump]')) return;
      scheduleLookupSelection();
    });
    pop.addEventListener('keyup', (e) => {
      if (e.key === 'Shift' || e.shiftKey) scheduleLookupSelection();
    });
    document.addEventListener('pointerdown', (e) => {
      if (!state.lookup.open) return;
      if (pop.contains(e.target)) return;
      const aiPanelEl = $('#ai-tutor-panel');
      if (aiPanelEl && aiPanelEl.contains(e.target)) return;
      if (e.target.closest && e.target.closest('#subtitle-drag-handle')) return;
      if (e.target.closest && e.target.closest('.wtok')) return; // clicking another word switches the lookup
      closeLookup();
    });
    window.addEventListener('scroll', () => { if (state.lookup.open) positionLookupPopover(); }, true);
    window.addEventListener('resize', () => { if (state.lookup.open) positionLookupPopover(); });

    // vocabulary notebook
    $('#vocab-search').addEventListener('input', (e) => {
      const q = e.target.value || '';
      clearTimeout(state.vocab.searchTimer);
      state.vocab.searchTimer = setTimeout(() => {
        state.vocab.q = q.trim();
        loadVocab();
      }, 220);
    });
    $$('#vocab-filters .filter-chip').forEach((chip) => chip.addEventListener('click', () => {
      const f = ['all', 'words', 'phrases'].includes(chip.dataset.filter) ? chip.dataset.filter : 'all';
      if (state.vocab.filter === f) return;
      state.vocab.filter = f;
      loadVocab();
    }));
    $('#vocab-list').addEventListener('click', (e) => {
      const btn = e.target.closest ? e.target.closest('[data-vocab-action]') : null;
      if (!btn) return;
      const item = btn.closest('.vocab-item');
      if (!item) return;
      const id = Number(item.dataset.id);
      const entry = state.vocab.items.find((x) => Number(x.id) === id);
      if (btn.dataset.vocabAction === 'play') {
        if (entry) playPronunciation({ query: entry.word, audioUrl: entry.audio_url });
      } else if (btn.dataset.vocabAction === 'delete') {
        deleteVocabEntry(id);
      } else if (btn.dataset.vocabAction === 'ai') {
        if (entry) openAiTutor({
          word: entry.word,
          context: entry.context_en || '',
          contextTime: entry.context_time || '',
          source: entry.source || ''
        });
      }
    });
    $('#btn-vocab-export-csv').addEventListener('click', () => exportVocab('csv'));
    $('#btn-vocab-export-json').addEventListener('click', () => exportVocab('json'));

    // media element events
    [videoEl, audioEl].forEach((el) => {
      el.addEventListener('play', onMediaPlay);
      el.addEventListener('pause', onMediaPause);
      el.addEventListener('ended', onMediaEnded);
      el.addEventListener('seeked', onMediaSeeked);
      el.addEventListener('timeupdate', onMediaTimeUpdate);
      el.addEventListener('loadedmetadata', onMediaLoadedMetadata);
      el.addEventListener('durationchange', onMediaLoadedMetadata);
      el.addEventListener('error', onMediaErrorEvent);
    });

    // keyboard shortcuts (ignored while typing in inputs / text fields)
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && state.lookup.open) { e.preventDefault(); closeLookupTop(); return; }
      if (e.key === 'Escape' && state.ai.open) { e.preventDefault(); closeAiTutor(); return; }
      if (e.key === 'Escape' && playerShell.classList.contains('faux-fullscreen') && !document.fullscreenElement) {
        // Browsers exit native fullscreen on Esc themselves; the CSS fallback needs a nudge.
        toggleFullscreen(false);
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const target = e.target;
      const typing = !!(target && target.closest && target.closest('input, textarea, select, [contenteditable="true"], [contenteditable=""]'));
      if (typing) return;
      if (state.mode !== 'live' || !state.file) return;
      const p = activePlayer();
      if (!p) return;
      if (e.key === 'f' || e.key === 'F') {
        if (e.repeat) return;
        e.preventDefault();
        toggleFullscreen();
        return;
      }
      const interactive = !!(target && target.closest && target.closest('button, a, summary, video, audio, [role="button"]'));
      if (interactive) return;
      if (e.key === ' ' || e.code === 'Space') {
        e.preventDefault();
        if (p.paused || p.ended) { const pr = p.play(); if (pr && pr.catch) pr.catch(() => {}); }
        else p.pause();
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault(); seekTo((p.currentTime || 0) - 5);
      } else if (e.key === 'ArrowRight') {
        e.preventDefault(); seekTo((p.currentTime || 0) + 5);
      }
    });

    // page close: cancel Ollama streams, close the live socket and have the backend terminate
    // any running ffmpeg/job for this media and delete its tmp/ folder immediately.
    const sendSessionCloseBeacon = () => {
      try {
        const payload = JSON.stringify({ reason: 'pageclose' });
        if (navigator.sendBeacon) navigator.sendBeacon('/api/session/close', payload);
        else fetch('/api/session/close', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: payload, keepalive: true }).catch(() => {});
      } catch (_) { /* ignore */ }
    };
    window.addEventListener('pagehide', () => {
      try { abortAiRequest(true); } catch (_) { /* ignore */ }
      try { closeLiveSocket(); } catch (_) { /* ignore */ }
      sendSessionCloseBeacon();
    });
    window.addEventListener('beforeunload', () => {
      sendSessionCloseBeacon();
    });

    window.addEventListener('resize', () => {
      if (state.mode === 'live' && state.live.playerKind === 'audio') drawViz();
      applyOverlayPosition();
      updateJumpButton();
    });
  }

  // ------------------------------------------------------------------ init

  function initElectronBridge() {
    const api = window.electronAPI;
    if (!api || !api.isElectron) return;
    document.documentElement.classList.add('is-electron');
    const sub = $('#dropzone .dz-sub');
    if (sub) sub.dataset.i18n = 'upload.subtitleElectron';
    if (typeof api.onWindowFullscreen === 'function') {
      api.onWindowFullscreen((active) => {
        state.electron.windowFullscreen = !!active;
        syncElectronFullscreen();
      });
    }
    if (typeof api.getWindowFullscreen === 'function') {
      Promise.resolve(api.getWindowFullscreen()).then((active) => {
        state.electron.windowFullscreen = !!active;
        syncElectronFullscreen();
      }).catch(() => { /* ignore */ });
    }
  }

  async function init() {
    initElectronBridge();
    applyStaticI18n();
    applyTheme();
    applyOverlayStyle();
    bindEvents();
    renderAll();
    refreshTempStatus();
    refreshVocabStats();
    refreshOllamaStatus();
    if (state.settings.translationMode === 'offline') refreshTranslateStatus();
    try {
      const res = await fetch('/api/health');
      const data = await safeJson(res);
      if (res.ok && data) state.health = data;
    } catch (_) { state.health = null; }

    if (state.health) {
      const maxT = state.health.max_threads || 12, rec = state.health.recommended_threads || 4;
      if (state.settings.threads == null || state.settings.threads < 1 || state.settings.threads > maxT) state.settings.threads = rec;
      if (!state.health.ffmpeg) toast(t('err.ffmpeg_unavailable'), 'error');
    } else {
      if (!state.settings.threads) state.settings.threads = 4;
      toast(t('err.network'), 'error');
    }
    renderAll();
    applyOverlayPosition();
    refreshTempStatus();
    // Keep the temp usage badge fresh while the page is open.
    setInterval(() => { if (!document.hidden) refreshTempStatus(); }, 15000);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
