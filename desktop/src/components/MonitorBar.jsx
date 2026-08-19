import React from "react";

/** 顶部监控条：开始 / 停止 / 立即刷新 */
export default function MonitorBar({
  label,
  url,
  urlEditable = false,
  onUrlChange,
  monitoring,
  statusText,
  busy,
  onStart,
  onStop,
  onRefresh,
  startText = "▶ 开始监控",
  stopText = "■ 停止监控",
  refreshText = "↻ 立即刷新",
  extraActions = null,
}) {
  return (
    <div className="al-monitor-bar">
      <div className="al-url">
        <span className="al-label">{label}</span>
        <input
          className="al-input al-input-url"
          readOnly={!urlEditable}
          value={url}
          onChange={
            urlEditable && onUrlChange
              ? (e) => onUrlChange(e.target.value)
              : undefined
          }
        />
      </div>
      <div className="al-actions">
        {onStart || onStop ? (
          monitoring ? (
            <button
              className="al-btn al-btn-stop"
              onClick={onStop}
              disabled={busy}
            >
              {stopText}
            </button>
          ) : (
            <button
              className="al-btn al-btn-light"
              onClick={onStart}
              disabled={busy}
            >
              {startText}
            </button>
          )
        ) : null}
        {onRefresh ? (
          <button
            className="al-btn al-btn-light"
            onClick={onRefresh}
            disabled={busy}
          >
            {refreshText}
          </button>
        ) : null}
        {extraActions}
        {statusText != null ? (
          <span className={`al-status ${monitoring ? "on" : ""}`}>
            ● {statusText}
          </span>
        ) : null}
      </div>
    </div>
  );
}
