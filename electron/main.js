/* PGS-FrameTalk - Electron main process.
 *
 * Spawns the existing Python FastAPI backend on a free localhost port, waits for
 * /api/temp-status, then opens a native BrowserWindow on the local UI.
 *
 * On quit (before-quit) the Python child process tree is killed (taskkill /T /F on Windows)
 * and everything inside <project>/tmp/ is unconditionally removed.
 */
'use strict';

const { app, BrowserWindow, dialog, ipcMain, Menu, shell } = require('electron');
const { spawn, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const http = require('node:http');
const net = require('node:net');
const path = require('node:path');

const PROJECT_ROOT = path.resolve(__dirname, '..');
const TMP_DIR = path.join(PROJECT_ROOT, 'tmp');
const MEDIA_EXTENSIONS = [
  'mp4', 'm4v', 'mkv', 'webm', 'mov', 'avi', 'wmv', 'flv', 'mpeg', 'mpg', 'ts', '3gp', 'ogv',
  'mp3', 'wav', 'ogg', 'oga', 'opus', 'm4a', 'aac', 'flac', 'wma', 'aiff', 'aif', 'amr', 'mka',
];

let mainWindow = null;
let backendProcess = null;
let backendPort = 0;
let backendLogTail = [];
let isQuitting = false;
let cleanupDone = false;

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function logBackend(chunk, stream) {
  const text = String(chunk || '');
  if (!text) return;
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) continue;
    backendLogTail.push(line);
    if (backendLogTail.length > 60) backendLogTail.shift();
    (stream === 'stderr' ? process.stderr : process.stdout).write(`[backend] ${line}\n`);
  }
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const addr = srv.address();
      const port = typeof addr === 'object' && addr ? addr.port : 0;
      srv.close(() => resolve(port));
    });
  });
}

function resolvePython() {
  const explicit = process.env.TINYASR_PYTHON || process.env.PYTHON;
  if (explicit && explicit.trim()) return explicit.trim();
  const candidates = process.platform === 'win32'
    ? ['python', 'py']
    : ['python3', 'python'];
  for (const candidate of candidates) {
    try {
      const args = candidate === 'py' ? ['-3', '--version'] : ['--version'];
      const probe = spawnSync(candidate, args, { windowsHide: true, stdio: 'ignore', timeout: 5000 });
      if (!probe.error && probe.status === 0) {
        return candidate === 'py' ? 'py' : candidate;
      }
    } catch (_) { /* try next */ }
  }
  return candidates[0];
}

function httpGetOk(url, timeoutMs = 1500) {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout: timeoutMs }, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on('timeout', () => { req.destroy(); resolve(false); });
    req.on('error', () => resolve(false));
  });
}

async function waitForBackend(port, timeoutMs = 90000) {
  const started = Date.now();
  const url = `http://127.0.0.1:${port}/api/temp-status`;
  while (Date.now() - started < timeoutMs) {
    if (backendProcess && backendProcess.exitCode !== null) {
      const tail = backendLogTail.slice(-8).join('\n');
      throw new Error(`The Python backend exited early (code ${backendProcess.exitCode}).${tail ? `\n\n${tail}` : ''}`);
    }
    if (await httpGetOk(url)) return true;
    await sleep(250);
  }
  const tail = backendLogTail.slice(-8).join('\n');
  throw new Error(`The Python backend did not respond at ${url} within ${Math.round(timeoutMs / 1000)} s.${tail ? `\n\n${tail}` : ''}`);
}

async function startBackend() {
  const port = await getFreePort();
  const python = resolvePython();
  const args = ['app.py', '--host', '127.0.0.1', '--port', String(port)];
  backendLogTail = [];
  console.log(`[desktop] starting backend: ${python} ${args.join(' ')} (cwd=${PROJECT_ROOT})`);
  backendProcess = spawn(python, args, {
    cwd: PROJECT_ROOT,
    env: {
      ...process.env,
      PYTHONUNBUFFERED: '1',
      PYTHONIOENCODING: 'utf-8',
      TINYASR_DESKTOP: '1',
    },
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  backendProcess.stdout.on('data', (chunk) => logBackend(chunk, 'stdout'));
  backendProcess.stderr.on('data', (chunk) => logBackend(chunk, 'stderr'));
  backendProcess.on('error', (err) => {
    backendLogTail.push(String(err && err.message ? err.message : err));
    console.error('[desktop] backend spawn error:', err);
  });
  backendProcess.on('exit', (code, signal) => {
    console.log(`[desktop] backend exited (code=${code}, signal=${signal})`);
    if (!isQuitting) backendProcess = backendProcess && backendProcess.exitCode !== null ? backendProcess : null;
  });
  backendPort = port;
  await waitForBackend(port);
  return port;
}

function killBackendTree() {
  const child = backendProcess;
  const pid = child && child.pid;
  backendProcess = null;
  if (!pid) return;
  try {
    if (process.platform === 'win32') {
      // /T kills the whole tree (python + any ffmpeg children); /F forces termination.
      spawnSync('taskkill', ['/pid', String(pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore', timeout: 10000 });
    } else {
      try { process.kill(pid, 'SIGTERM'); } catch (_) { /* already gone */ }
      spawnSync('pkill', ['-TERM', '-P', String(pid)], { stdio: 'ignore', timeout: 3000 });
    }
  } catch (err) {
    console.error('[desktop] failed to kill backend:', err);
  }
  try { if (child && typeof child.kill === 'function') child.kill(); } catch (_) { /* ignore */ }
}

function cleanTmpDir() {
  // Unconditionally delete EVERY entry inside <project>/tmp/ (not the tmp folder itself).
  for (let attempt = 0; attempt < 6; attempt++) {
    let entries = [];
    try {
      entries = fs.readdirSync(TMP_DIR);
    } catch (err) {
      if (err && err.code === 'ENOENT') return;
      // Directory may still be settling; retry briefly.
      entries = null;
    }
    if (Array.isArray(entries) && entries.length === 0) return;
    let failed = false;
    if (Array.isArray(entries)) {
      for (const name of entries) {
        const target = path.join(TMP_DIR, name);
        try {
          fs.rmSync(target, { recursive: true, force: true, maxRetries: 4, retryDelay: 80 });
        } catch (err) {
          failed = true;
          console.error(`[desktop] tmp cleanup retry for ${target}:`, err && err.message ? err.message : err);
        }
      }
    } else {
      failed = true;
    }
    if (!failed) {
      try {
        if (fs.readdirSync(TMP_DIR).length === 0) return;
      } catch (_) { return; }
    }
    // Blocking sleep between retries (cleanup runs synchronously in before-quit).
    const until = Date.now() + 140;
    while (Date.now() < until) { /* brief wait for Windows file handles */ }
  }
  try {
    for (const name of fs.readdirSync(TMP_DIR)) {
      fs.rmSync(path.join(TMP_DIR, name), { recursive: true, force: true, maxRetries: 8, retryDelay: 120 });
    }
  } catch (err) {
    console.error('[desktop] tmp cleanup finished with errors:', err && err.message ? err.message : err);
  }
}

function cleanupAndQuitHooks() {
  if (cleanupDone) return;
  cleanupDone = true;
  killBackendTree();
  cleanTmpDir();
}

function createWindow(port) {
  mainWindow = new BrowserWindow({
    width: 1480,
    height: 940,
    minWidth: 1080,
    minHeight: 700,
    show: false,
    backgroundColor: '#070a14',
    autoHideMenuBar: true,
    title: 'PGS-FrameTalk',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });

  const baseUrl = `http://127.0.0.1:${port}`;
  mainWindow.once('ready-to-show', () => { if (mainWindow) mainWindow.show(); });
  mainWindow.on('closed', () => { mainWindow = null; });

  mainWindow.on('enter-full-screen', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('window:fullscreen', true);
    }
  });
  mainWindow.on('leave-full-screen', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('window:fullscreen', false);
    }
  });
  mainWindow.webContents.on('did-finish-load', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('window:fullscreen', mainWindow.isFullScreen());
    }
  });

  // F11 toggles native window fullscreen (the renderer mirrors it as the player stage in live mode).
  mainWindow.webContents.on('before-input-event', (event, input) => {
    if (input.type === 'keyDown' && input.key === 'F11' && mainWindow) {
      event.preventDefault();
      mainWindow.setFullScreen(!mainWindow.isFullScreen());
    }
  });

  // Keep the shell on the local backend; external links open in the default browser.
  mainWindow.webContents.on('will-navigate', (event, url) => {
    if (!url.startsWith(baseUrl)) {
      event.preventDefault();
      if (/^https?:\/\//i.test(url)) shell.openExternal(url).catch(() => {});
    }
  });
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) shell.openExternal(url).catch(() => {});
    return { action: 'deny' };
  });

  mainWindow.loadURL(`${baseUrl}/`);
}

function registerIpc() {
  ipcMain.handle('dialog:pick-media', async () => {
    const options = {
      title: 'Open video or audio file',
      properties: ['openFile'],
      filters: [
        { name: 'Video & audio', extensions: MEDIA_EXTENSIONS },
        { name: 'All files', extensions: ['*'] },
      ],
    };
    const result = mainWindow
      ? await dialog.showOpenDialog(mainWindow, options)
      : await dialog.showOpenDialog(options);
    if (result.canceled || !result.filePaths || !result.filePaths.length) {
      return { canceled: true };
    }
    const filePath = result.filePaths[0];
    let size = 0;
    try { size = fs.statSync(filePath).size; } catch (_) { size = 0; }
    return { canceled: false, path: filePath, name: path.basename(filePath), size };
  });

  ipcMain.handle('window:is-fullscreen', () => !!(mainWindow && mainWindow.isFullScreen()));
  ipcMain.handle('window:set-fullscreen', (_event, flag) => {
    if (!mainWindow) return false;
    const wanted = !!flag;
    mainWindow.setFullScreen(wanted);
    // Notify right away (the OS transition also emits enter/leave-full-screen afterwards).
    mainWindow.webContents.send('window:fullscreen', wanted);
    return wanted;
  });
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    Menu.setApplicationMenu(null);
    registerIpc();
    try {
      const port = await startBackend();
      createWindow(port);
    } catch (err) {
      const message = String(err && err.message ? err.message : err);
      dialog.showErrorBox('PGS-FrameTalk could not start', message);
      isQuitting = true;
      cleanupAndQuitHooks();
      app.quit();
    }
  });

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0 && backendPort && !mainWindow) {
      createWindow(backendPort);
    }
  });

  app.on('window-all-closed', () => {
    app.quit();
  });

  app.on('before-quit', () => {
    isQuitting = true;
    cleanupAndQuitHooks();
  });

  app.on('will-quit', () => {
    cleanupAndQuitHooks();
  });
}
