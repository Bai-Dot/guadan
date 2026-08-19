/**
 * 软件内授权：只校验 Ed25519 签名，不生成密钥。
 * 密钥由 D:\\项目\\_license\\keygen.py（私钥）签发。
 */
const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { execSync } = require("child_process");

const PUBLIC_KEY_PEM = `-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAgzJ89BWMZTAbQvxcfaGzU2mE2n3xcni68ycwwFrvusw=
-----END PUBLIC KEY-----`;

function normalizeMachine(code) {
  return String(code || "")
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, "");
}

function formatMachine(raw, groups = 4, size = 4) {
  let s = normalizeMachine(raw);
  const need = groups * size;
  s = (s + "0".repeat(need)).slice(0, need);
  const parts = [];
  for (let i = 0; i < need; i += size) parts.push(s.slice(i, i + size));
  return parts.join("-");
}

function safeExec(cmd) {
  try {
    return execSync(cmd, {
      encoding: "utf8",
      timeout: 8000,
      windowsHide: true,
      stdio: ["ignore", "pipe", "ignore"],
    }).trim();
  } catch (_) {
    return "";
  }
}

function regMachineGuid() {
  const out = safeExec(
    'reg query "HKLM\\SOFTWARE\\Microsoft\\Cryptography" /v MachineGuid'
  );
  for (const ln of out.split(/\r?\n/)) {
    if (ln.includes("MachineGuid")) {
      const parts = ln.trim().split(/\s+/);
      return parts[parts.length - 1] || "";
    }
  }
  return "";
}

function wmicValue(query) {
  const out = safeExec(`wmic ${query}`);
  const lines = out
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);
  return lines.length >= 2 ? lines[lines.length - 1] : "";
}

function getMachineCode() {
  const parts = [
    regMachineGuid(),
    wmicValue("csproduct get uuid"),
    wmicValue("baseboard get serialnumber"),
  ].filter(
    (p) =>
      p &&
      !["TO BE FILLED BY O.E.M.", "NONE", "N/A", ""].includes(String(p).toUpperCase())
  );
  const joined = parts.length ? parts.join("|") : `fallback|${os.hostname()}`;
  const digest = crypto.createHash("sha256").update(joined, "utf8").digest("hex").toUpperCase();
  return formatMachine(digest);
}

function licenseMessage(appId, machineCode) {
  return Buffer.from(`${appId}|${normalizeMachine(machineCode)}`, "utf8");
}

function decodeLicense(key) {
  let s = String(key || "")
    .trim()
    .replace(/\s+/g, "");
  if (s.toUpperCase().startsWith("ED1-")) s = s.slice(4);
  const pad = "=".repeat((4 - (s.length % 4)) % 4);
  return Buffer.from(s + pad, "base64url");
}

function verifyLicenseKey(key, appId, machineCode) {
  const mc = machineCode || getMachineCode();
  try {
    const sig = decodeLicense(key);
    return crypto.verify(
      null,
      licenseMessage(appId, mc),
      crypto.createPublicKey(PUBLIC_KEY_PEM),
      sig
    );
  } catch (_) {
    return false;
  }
}

function storePath(appId) {
  return path.join(os.homedir(), ".local_app_licenses", `${appId}.lic`);
}

function isLicensed(appId) {
  const p = storePath(appId);
  if (!fs.existsSync(p)) return false;
  try {
    return verifyLicenseKey(fs.readFileSync(p, "utf8").trim(), appId);
  } catch (_) {
    return false;
  }
}

function saveLicense(key, appId) {
  if (!verifyLicenseKey(key, appId)) return false;
  const p = storePath(appId);
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, String(key).trim(), "utf8");
  return true;
}

function requireLicenseElectron(appId, appTitle) {
  const { BrowserWindow, ipcMain } = require("electron");
  if (isLicensed(appId)) return Promise.resolve(true);

  return new Promise((resolve) => {
    const machine = getMachineCode();
    const win = new BrowserWindow({
      width: 560,
      height: 300,
      resizable: false,
      title: `${appTitle} · 授权`,
      autoHideMenuBar: true,
      webPreferences: {
        nodeIntegration: true,
        contextIsolation: false,
      },
    });

    const html = `<!DOCTYPE html><html><head><meta charset="utf-8"><title>授权</title>
<style>
body{font-family:"Microsoft YaHei UI",sans-serif;margin:0;padding:20px;background:#f6f4ef;color:#1c1a17}
h1{font-size:16px;margin:0 0 8px}p{font-size:12px;color:#5c564c;margin:0 0 12px;line-height:1.5}
label{display:block;font-size:12px;margin:8px 0 4px}
.row{display:flex;gap:8px;align-items:center}
input{flex:1;padding:8px;font:13px Consolas,monospace;border:1px solid #c9c0b0;border-radius:6px}
button{padding:8px 12px;border:1px solid #c9c0b0;border-radius:6px;background:#fff;cursor:pointer}
button.primary{background:#1a2a3a;color:#fff;border-color:#1a2a3a}
.err{color:#8a3a2a;font-size:12px;min-height:18px;margin-top:8px}
.actions{margin-top:16px;display:flex;justify-content:flex-end;gap:8px}
</style></head><body>
<h1>${appTitle} 需要授权</h1>
<p>请复制机器码发给管理员获取密钥。软件内不能自行生成密钥。</p>
<label>机器码</label>
<div class="row"><input id="mc" readonly value="${machine}"/><button id="copy">复制</button></div>
<label>密钥</label>
<div class="row"><input id="key" placeholder="粘贴管理员签发的密钥（ED1-...）"/></div>
<div class="err" id="err"></div>
<div class="actions">
  <button id="cancel">退出</button>
  <button class="primary" id="ok">激活</button>
</div>
<script>
const { ipcRenderer } = require('electron');
document.getElementById('copy').onclick = () => navigator.clipboard.writeText(document.getElementById('mc').value);
document.getElementById('cancel').onclick = () => ipcRenderer.send('license-result', false);
document.getElementById('ok').onclick = async () => {
  const ok = await ipcRenderer.invoke('license-submit', document.getElementById('key').value);
  if (ok) ipcRenderer.send('license-result', true);
  else document.getElementById('err').textContent = '密钥无效，或与本机/本软件不匹配';
};
</script></body></html>`;

    const cleanup = () => {
      ipcMain.removeHandler("license-submit");
      ipcMain.removeListener("license-result", onResult);
    };
    const onResult = (_e, ok) => {
      cleanup();
      try {
        win.close();
      } catch (_) {}
      resolve(!!ok);
    };

    ipcMain.handle("license-submit", (_e, key) => saveLicense(String(key || ""), appId));
    ipcMain.on("license-result", onResult);
    win.on("closed", () => {
      cleanup();
      resolve(false);
    });
    win.loadURL("data:text/html;charset=utf-8," + encodeURIComponent(html));
  });
}

module.exports = {
  getMachineCode,
  verifyLicenseKey,
  isLicensed,
  saveLicense,
  requireLicenseElectron,
  PUBLIC_KEY_PEM,
};

