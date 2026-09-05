const { app, BrowserWindow, ipcMain, Menu, shell } = require("electron");
const path = require("path");
const fs = require("fs");
const os = require("os");
const { spawn } = require("child_process");
const net = require("net");
const { pathToFileURL } = require("url");

const isDev = !app.isPackaged;

// Windows 部分显卡/远程桌面下硬件加速会导致整窗黑屏/空白
if (!isDev) {
  app.disableHardwareAcceleration();
}
const BASE_PORT = 8765;
/** 最多同时开几个客户端（各有独立引擎/浏览器，可并行改价） */
const MAX_INSTANCES = 4;

let mainWindow = null;
let engineProc = null;
let engineStopping = false;
let engineRestartTimer = null;
let engineRestartAttempts = 0;
let instanceSlot = 0;
let instanceLockPath = null;
let ENGINE_PORT = BASE_PORT;

const slotsRoot = path.join(
  process.env.APPDATA || path.join(os.homedir(), "AppData", "Roaming"),
  "Guadan"
);
try {
  fs.mkdirSync(slotsRoot, { recursive: true });
} catch (_) {
  /* ignore */
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function pidAlive(pid) {
  if (!pid || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (_) {
    return false;
  }
}

/**
 * 申请空闲实例位：端口 = 8765+slot，数据目录独立 → 多客户端可并行改价。
 * 必须在 app.setPath / ready 之前完成。
 */
function claimInstanceSlot() {
  for (let i = 0; i < MAX_INSTANCES; i++) {
    const lockPath = path.join(slotsRoot, `instance-${i}.lock`);
    try {
      if (fs.existsSync(lockPath)) {
        let oldPid = 0;
        try {
          oldPid = parseInt(fs.readFileSync(lockPath, "utf8").trim(), 10);
        } catch (_) {
          oldPid = 0;
        }
        if (pidAlive(oldPid)) continue;
        try {
          fs.unlinkSync(lockPath);
        } catch (_) {
          /* ignore */
        }
      }
      const fd = fs.openSync(lockPath, "wx");
      fs.writeFileSync(fd, String(process.pid));
      try {
        fs.closeSync(fd);
      } catch (_) {
        /* ignore */
      }
      return { slot: i, lockPath };
    } catch (_) {
      /* 被抢，试下一位 */
    }
  }
  return null;
}

function releaseInstanceSlot() {
  if (!instanceLockPath) return;
  try {
    if (fs.existsSync(instanceLockPath)) {
      const raw = fs.readFileSync(instanceLockPath, "utf8").trim();
      if (raw === String(process.pid)) fs.unlinkSync(instanceLockPath);
    }
  } catch (_) {
    /* ignore */
  }
  instanceLockPath = null;
}

const claimed = claimInstanceSlot();
if (!claimed) {
  console.error(`[app] 已达最大客户端数 ${MAX_INSTANCES}，无法再开`);
  app.exit(1);
} else {
  instanceSlot = claimed.slot;
  instanceLockPath = claimed.lockPath;
  ENGINE_PORT = BASE_PORT + instanceSlot;
  // 每实例独立 Electron userData，避免多进程抢同一配置目录
  const clientData = path.join(slotsRoot, `client-${instanceSlot}`);
  try {
    fs.mkdirSync(clientData, { recursive: true });
  } catch (_) {
    /* ignore */
  }
  app.setPath("userData", clientData);
  console.log(
    `[app] instance=${instanceSlot} port=${ENGINE_PORT} userData=${clientData}`
  );
}

function engineDir() {
  if (isDev) {
    return path.join(__dirname, "..", "..", "engine");
  }
  return path.join(process.resourcesPath, "engine");
}

function engineExecutable() {
  const dir = engineDir();
  const exe = path.join(dir, "guadan-engine.exe");
  if (fs.existsSync(exe)) return { cmd: exe, args: [], cwd: dir };
  return {
    cmd: process.env.GUADAN_PYTHON || "python",
    args: ["main.py"],
    cwd: dir,
  };
}

function isPortOpen(port) {
  return new Promise((resolve) => {
    const socket = net.connect({ host: "127.0.0.1", port }, () => {
      socket.end();
      resolve(true);
    });
    socket.on("error", () => resolve(false));
    socket.setTimeout(800, () => {
      socket.destroy();
      resolve(false);
    });
  });
}

async function waitForPort(port, ms) {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    if (await isPortOpen(port)) return true;
    await sleep(250);
  }
  return isPortOpen(port);
}

function scheduleEngineRestart() {
  if (engineStopping || engineRestartTimer) return;
  engineRestartAttempts += 1;
  const delay = Math.min(8000, 1000 * engineRestartAttempts);
  console.log(`[engine] will restart in ${delay}ms (attempt ${engineRestartAttempts})`);
  engineRestartTimer = setTimeout(() => {
    engineRestartTimer = null;
    startEngine();
  }, delay);
}

function chromiumBrowsersReady(dir) {
  if (!dir || !fs.existsSync(dir)) return false;
  try {
    return fs.readdirSync(dir).some((name) => {
      if (!name.startsWith("chromium-")) return false;
      return fs.existsSync(
        path.join(dir, name, "chrome-win64", "chrome.exe")
      );
    });
  } catch (_) {
    return false;
  }
}

function resolvePlaywrightBrowsersPath(engineCwd) {
  const candidates = [
    path.join(engineCwd, "dist", "guadan-engine", "ms-playwright"),
    path.join(engineCwd, "ms-playwright"),
  ];
  for (const dir of candidates) {
    if (chromiumBrowsersReady(dir)) return dir;
  }
  return candidates[candidates.length - 1];
}

function installDir() {
  if (!app.isPackaged) {
    return path.join(__dirname, "..", "..");
  }
  const portable = process.env.PORTABLE_EXECUTABLE_DIR;
  if (portable) return portable;
  return path.dirname(process.execPath);
}

function engineDataDir() {
  return (
    process.env.GUADAN_DATA_DIR ||
    path.join(slotsRoot, `engine-data-${instanceSlot}`)
  );
}

async function startEngine() {
  if (engineProc || engineStopping) return;

  // 本实例端口已有服务（异常残留）→ 直接连，不起第二份
  if (await isPortOpen(ENGINE_PORT)) {
    console.log(`[engine] port ${ENGINE_PORT} already up — connect only`);
    return;
  }

  const { cmd, args, cwd } = engineExecutable();
  if (!fs.existsSync(cwd)) {
    console.error(`[engine] missing dir: ${cwd}`);
    scheduleEngineRestart();
    return;
  }
  if (cmd.endsWith(".exe") && !fs.existsSync(cmd)) {
    console.error(`[engine] missing exe: ${cmd}`);
    scheduleEngineRestart();
    return;
  }

  // 每实例独立引擎数据 + Chromium 配置，互不影响、可并行改价
  const dataDir = engineDataDir();
  try {
    fs.mkdirSync(dataDir, { recursive: true });
  } catch (_) {
    /* ignore */
  }
  const env = {
    ...process.env,
    PLAYWRIGHT_BROWSERS_PATH:
      process.env.PLAYWRIGHT_BROWSERS_PATH ||
      resolvePlaywrightBrowsersPath(cwd),
    GUADAN_DATA_DIR: dataDir,
    GUADAN_ENGINE_PORT: String(ENGINE_PORT),
    GUADAN_INSTANCE_SLOT: String(instanceSlot),
    GUADAN_INSTALL_DIR: installDir(),
    PORTABLE_EXECUTABLE_DIR: process.env.PORTABLE_EXECUTABLE_DIR || "",
  };
  console.log(
    `[engine] starting slot=${instanceSlot} port=${ENGINE_PORT}: ${cmd} ${args.join(" ")}`
  );
  engineProc = spawn(cmd, args, {
    cwd,
    env,
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: false,
  });
  engineProc.stdout.on("data", (d) => {
    const text = String(d);
    console.log(`[engine] ${text}`);
    if (text.includes(`ws://127.0.0.1:${ENGINE_PORT}`)) {
      engineRestartAttempts = 0;
    }
  });
  engineProc.stderr.on("data", (d) => console.error(`[engine] ${d}`));
  engineProc.on("exit", (code) => {
    console.log(`[engine] exit ${code}`);
    engineProc = null;
    if (!engineStopping) scheduleEngineRestart();
  });
  engineProc.on("error", (err) => {
    console.error(`[engine] spawn error: ${err}`);
    engineProc = null;
    if (!engineStopping) scheduleEngineRestart();
  });

  await waitForPort(ENGINE_PORT, 25000);
}

function stopEngine() {
  engineStopping = true;
  if (engineRestartTimer) {
    clearTimeout(engineRestartTimer);
    engineRestartTimer = null;
  }
  if (engineProc && !engineProc.killed) {
    try {
      engineProc.kill();
    } catch (_) {
      /* ignore */
    }
  }
  engineProc = null;
}

function uiIndexPath() {
  return path.join(__dirname, "..", "dist", "index.html");
}

function showLoadError(win, detail) {
  const safe = String(detail || "unknown").replace(/[<>&]/g, (c) =>
    ({ "<": "&lt;", ">": "&gt;", "&": "&amp;" }[c])
  );
  win.loadURL(
    `data:text/html;charset=utf-8,${encodeURIComponent(`<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>加载失败</title>
<style>
body{margin:0;background:#2a2a2a;color:#f0f0f0;font-family:"Segoe UI","Microsoft YaHei",sans-serif;
display:flex;align-items:center;justify-content:center;height:100vh}
.box{max-width:560px;padding:24px;border:1px solid #4a4a4a;border-radius:10px;background:#333}
h1{font-size:18px;margin:0 0 12px}pre{white-space:pre-wrap;color:#fca5a5;font-size:12px}
</style></head><body><div class="box">
<h1>界面加载失败</h1>
<p>请重新安装，或把下面信息发给开发者。</p>
<pre>${safe}</pre>
</div></body></html>`)}`
  );
}

function appIconPath() {
  return path.join(__dirname, "..", "ico", "icon.ico");
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1100,
    minHeight: 700,
    icon: appIconPath(),
    backgroundColor: "#2a2a2a",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
    title: `挂单助手 #${instanceSlot + 1}`,
    show: true,
  });

  if (!mainWindow) mainWindow = win;
  win.on("closed", () => {
    if (mainWindow === win) mainWindow = BrowserWindow.getAllWindows()[0] || null;
  });

  win.webContents.on("did-fail-load", (_e, code, desc, url, isMainFrame) => {
    if (!isMainFrame) return;
    console.error(`[ui] did-fail-load code=${code} desc=${desc} url=${url}`);
    showLoadError(win, `code=${code}\n${desc}\n${url}`);
  });
  win.webContents.on("render-process-gone", (_e, details) => {
    console.error(`[ui] render-process-gone`, details);
    showLoadError(win, `render gone: ${details?.reason || "?"} exit=${details?.exitCode}`);
  });
  win.webContents.on("console-message", (_e, level, message, line, sourceId) => {
    if (level >= 2) console.error(`[ui-console] ${message} (${sourceId}:${line})`);
  });

  if (isDev) {
    win.loadURL("http://127.0.0.1:5173");
    win.webContents.openDevTools({ mode: "detach" });
  } else {
    const indexHtml = uiIndexPath();
    if (!fs.existsSync(indexHtml)) {
      console.error(`[ui] missing ${indexHtml}`);
      showLoadError(win, `找不到界面文件:\n${indexHtml}`);
    } else {
      // file:// + asar 比 loadFile 在部分环境下更稳
      const url = pathToFileURL(indexHtml).href;
      console.log(`[ui] load ${url}`);
      win.loadURL(url).catch((err) => {
        console.error(`[ui] loadURL failed`, err);
        showLoadError(win, String(err));
      });
    }
  }
  return win;
}

app.whenReady().then(async () => {
  Menu.setApplicationMenu(null);
  const { requireLicenseElectron } = require("./license");
  const licensed = await requireLicenseElectron("suite", "挂单助手");
  if (!licensed) {
    app.quit();
    return;
  }
  engineStopping = false;
  await startEngine();
  createWindow();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  stopEngine();
  releaseInstanceSlot();
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", () => {
  stopEngine();
  releaseInstanceSlot();
});

ipcMain.handle("engine:port", () => ENGINE_PORT);
ipcMain.handle("engine:slot", () => instanceSlot);
ipcMain.handle("app:open-data-dir", () => {
  const dir = engineDataDir();
  try {
    fs.mkdirSync(dir, { recursive: true });
  } catch (_) {
    /* ignore */
  }
  shell.openPath(dir);
  return dir;
});
