/**
 * 哆啦A梦 AI 伴侣 - Electron 透明无边框桌面悬浮窗主进程 (#5)
 *
 * 功能：
 * - 自动拉起本地 Python FastAPI 后端（若设置 DORAEMON_BACKEND_URL 则直接连接远程后端）
 * - 桌面右下角透明无边框、置顶、可拖拽、空白处鼠标穿透悬浮窗
 * - 系统托盘菜单：显示/隐藏桌宠、打开完整控制台、喂铜锣烧、置顶切换、退出
 * - 全局快捷键 Ctrl+Shift+D 一键唤起
 */

const path = require("path");
const http = require("http");
const fs = require("fs");
const { spawn } = require("child_process");
const {
  app,
  BrowserWindow,
  Tray,
  Menu,
  ipcMain,
  globalShortcut,
  screen,
  nativeImage,
} = require("electron");

const BACKEND_PORT = process.env.DORAEMON_PORT || "8765";
const REMOTE_URL = (process.env.DORAEMON_BACKEND_URL || "").trim().replace(/\/+$/, "");
const BACKEND_URL = REMOTE_URL || `http://127.0.0.1:${BACKEND_PORT}`;
const PROJECT_ROOT = path.resolve(__dirname, "..");

let petWindow = null;
let consoleWindow = null;
let tray = null;
let backendProc = null;
let isAlwaysOnTop = true;

// 内置 16x16 蓝金哆啦A梦 SVG DataURL 托盘图标（零外部图片依赖）
const TRAY_ICON_SVG = `<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">
  <circle cx="16" cy="16" r="14" fill="#0096E6" stroke="#1E293B" stroke-width="2"/>
  <circle cx="16" cy="18" r="10" fill="#FFFFFF"/>
  <circle cx="16" cy="14" r="3" fill="#E63946"/>
  <circle cx="16" cy="27" r="4" fill="#FFD23F" stroke="#1E293B" stroke-width="1.5"/>
</svg>`;

function createTrayIcon() {
  const dataUrl = `data:image/svg+xml;base64,${Buffer.from(TRAY_ICON_SVG).toString("base64")}`;
  return nativeImage.createFromDataURL(dataUrl).resize({ width: 16, height: 16 });
}

function checkBackendHealth(timeoutMs = 1500) {
  return new Promise((resolve) => {
    const req = http.get(`${BACKEND_URL}/api/health`, { timeout: timeoutMs }, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitForBackend(maxTries = 35) {
  for (let i = 0; i < maxTries; i++) {
    if (await checkBackendHealth()) return true;
    await new Promise((r) => setTimeout(r, 350));
  }
  return false;
}

function startLocalBackendIfNeeded() {
  if (REMOTE_URL) return;
  const venvPython = path.join(PROJECT_ROOT, ".venv", "Scripts", "python.exe");
  const pythonBin = fs.existsSync(venvPython) ? venvPython : "python";
  backendProc = spawn(
    pythonBin,
    ["-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", BACKEND_PORT],
    {
      cwd: PROJECT_ROOT,
      stdio: "ignore",
      windowsHide: true,
    }
  );
  backendProc.on("exit", () => {
    backendProc = null;
  });
}

function stopLocalBackend() {
  if (backendProc && !backendProc.killed) {
    try {
      backendProc.kill();
    } catch (_) {}
    backendProc = null;
  }
}

function createPetWindow() {
  const { width, height } = screen.getPrimaryDisplay().workAreaSize;
  const winW = 300;
  const winH = 340;

  petWindow = new BrowserWindow({
    width: winW,
    height: winH,
    x: Math.max(0, width - winW - 24),
    y: Math.max(0, height - winH - 20),
    transparent: true,
    frame: false,
    resizable: false,
    alwaysOnTop: isAlwaysOnTop,
    skipTaskbar: true,
    hasShadow: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  petWindow.setIgnoreMouseEvents(true, { forward: true });
  petWindow.loadURL(`${BACKEND_URL}/?mode=pet`);
  petWindow.on("closed", () => {
    petWindow = null;
  });
}

function openConsoleWindow() {
  if (consoleWindow && !consoleWindow.isDestroyed()) {
    consoleWindow.show();
    consoleWindow.focus();
    return;
  }
  consoleWindow = new BrowserWindow({
    width: 1220,
    height: 780,
    title: "哆啦A梦 AI 伴侣 - 控制台",
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  consoleWindow.loadURL(`${BACKEND_URL}/`);
  consoleWindow.on("closed", () => {
    consoleWindow = null;
  });
}

function setupTray() {
  tray = new Tray(createTrayIcon());
  tray.setToolTip("哆啦A梦 AI 伴侣");

  const rebuildMenu = () => {
    const contextMenu = Menu.buildFromTemplate([
      {
        label: petWindow && petWindow.isVisible() ? "隐藏桌宠" : "显示桌宠",
        click: () => {
          if (!petWindow) return createPetWindow();
          if (petWindow.isVisible()) petWindow.hide();
          else petWindow.show();
          rebuildMenu();
        },
      },
      {
        label: "打开完整控制台",
        click: () => openConsoleWindow(),
      },
      {
        label: "🥯 喂铜锣烧",
        click: () => {
          if (petWindow && !petWindow.isDestroyed()) {
            petWindow.webContents.send("pet:tray-action", "feed_dorayaki");
          }
        },
      },
      {
        label: isAlwaysOnTop ? "取消始终置顶" : "设为始终置顶",
        click: () => {
          isAlwaysOnTop = !isAlwaysOnTop;
          if (petWindow && !petWindow.isDestroyed()) {
            petWindow.setAlwaysOnTop(isAlwaysOnTop);
          }
          rebuildMenu();
        },
      },
      { type: "separator" },
      {
        label: "退出",
        click: () => app.quit(),
      },
    ]);
    tray.setContextMenu(contextMenu);
  };

  rebuildMenu();
  tray.on("double-click", () => openConsoleWindow());
}

ipcMain.on("pet:set-ignore-mouse", (_event, ignore) => {
  if (petWindow && !petWindow.isDestroyed()) {
    petWindow.setIgnoreMouseEvents(!!ignore, { forward: true });
  }
});

ipcMain.on("pet:open-console", () => {
  openConsoleWindow();
});

ipcMain.on("pet:toggle-top", () => {
  isAlwaysOnTop = !isAlwaysOnTop;
  if (petWindow && !petWindow.isDestroyed()) {
    petWindow.setAlwaysOnTop(isAlwaysOnTop);
  }
});

app.whenReady().then(async () => {
  const alreadyUp = await checkBackendHealth(800);
  if (!alreadyUp) {
    startLocalBackendIfNeeded();
    await waitForBackend();
  }
  createPetWindow();
  setupTray();

  // 全局快捷键 Ctrl+Shift+D 唤起/显示桌宠
  globalShortcut.register("CommandOrControl+Shift+D", () => {
    if (!petWindow) return createPetWindow();
    if (petWindow.isVisible()) {
      petWindow.focus();
    } else {
      petWindow.show();
    }
  });
});

app.on("will-quit", () => {
  globalShortcut.unregisterAll();
  stopLocalBackend();
});

app.on("window-all-closed", (e) => {
  // 保持驻留系统托盘
  e.preventDefault();
});
