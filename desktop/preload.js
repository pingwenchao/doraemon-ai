/**
 * Electron Preload 安全桥接脚本：向桌宠页面暴露受限的 IPC 方法。
 */

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("doraemonDesktop", {
  isElectron: true,
  setIgnoreMouse: (ignore) => ipcRenderer.send("pet:set-ignore-mouse", Boolean(ignore)),
  openConsole: () => ipcRenderer.send("pet:open-console"),
  toggleAlwaysOnTop: () => ipcRenderer.send("pet:toggle-top"),
  onTrayAction: (callback) => {
    ipcRenderer.on("pet:tray-action", (_event, action) => {
      if (typeof callback === "function") callback(action);
    });
  },
});
