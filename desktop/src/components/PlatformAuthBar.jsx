import React from "react";

/** 登录 + 启动/关闭浏览器 + 登录状态（自动上架页等） */
export default function PlatformAuthBar({
  platform,
  platformLabel,
  loggedIn,
  username,
  busy,
  browserBusy,
  onLogin,
  onStartBrowser,
  onStopBrowser,
  onOpenDataDir,
}) {
  return (
    <div className="al-actions">
      <button
        className="al-btn al-btn-light"
        onClick={onOpenDataDir}
        disabled={busy}
        title="打开 credentials.json 所在文件夹"
      >
        账号配置
      </button>
      <button
        className="al-btn al-btn-light"
        onClick={onLogin}
        disabled={busy}
      >
        {loggedIn ? `已登 · 重新登录` : `登录 ${platformLabel}`}
      </button>
      <button
        className="al-btn al-btn-light"
        onClick={() => onStartBrowser(platform)}
        disabled={browserBusy}
        title="浏览器被关闭时可重新打开，无需重启客户端"
      >
        启动浏览器
      </button>
      <button
        className="al-btn al-btn-light"
        onClick={() => onStopBrowser(platform)}
        disabled={browserBusy}
        title="关闭浏览器并停止自动重开"
      >
        关闭浏览器
      </button>
      <span className={`al-status ${loggedIn ? "on" : ""}`}>
        ● {loggedIn ? `已登录 ${username || ""}` : "未登录"}
      </span>
    </div>
  );
}
