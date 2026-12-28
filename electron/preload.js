'use strict';

const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('electronAPI', {
  isElectron: true,
  // Native file picker: returns { canceled, path, name, size } (path is the real file on disk).
  pickMediaFile: () => ipcRenderer.invoke('dialog:pick-media'),
  // For drag & drop of local files: resolve the real disk path without copying the file.
  getPathForFile: (file) => {
    try {
      return webUtils.getPathForFile(file);
    } catch (_) {
      return '';
    }
  },
  onWindowFullscreen: (callback) => {
    if (typeof callback !== 'function') return () => {};
    const listener = (_event, active) => callback(!!active);
    ipcRenderer.on('window:fullscreen', listener);
    return () => ipcRenderer.removeListener('window:fullscreen', listener);
  },
  getWindowFullscreen: () => ipcRenderer.invoke('window:is-fullscreen'),
  setWindowFullscreen: (flag) => ipcRenderer.invoke('window:set-fullscreen', !!flag),
});
