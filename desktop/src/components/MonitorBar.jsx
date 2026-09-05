import React from "react";

/** 顶部监控条：开始 / 停止 */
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
  startText = "▶ 开始监控",
  stopText = "■ 停止监控",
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
              disabled={false}
              title="随时可停"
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
