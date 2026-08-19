import React from "react";

/** Shared run-log panel. Pass ``recent`` to show only the last N lines. */
export default function LogPanel({ logs, busy, onClear, recent }) {
  const all = logs || [];
  const rows = recent ? all.slice(-recent) : all;
  return (
    <section className="al-box al-logs">
      <div className="al-box-title al-list-head">
        <span>
          <span className="al-ico al-ico-log" /> 运行日志
        </span>
        <button
          className="al-btn al-btn-light al-btn-xs"
          onClick={onClear}
          disabled={busy}
        >
          清空
        </button>
      </div>
      <div className="log-body">
        {rows.length === 0 ? (
          <div className="al-muted">暂无日志</div>
        ) : (
          rows.map((l, i) => (
            <div className="log-line" key={`${l.time}-${i}`}>
              <span>[{l.time}]</span>{" "}
              <span>[{l.platform || "sys"}]</span>{" "}
              <span
                className={
                  l.level === "error"
                    ? "err"
                    : l.level === "warn"
                      ? "warn"
                      : "ok"
                }
              >
                {l.success === false ? "✗ " : "✓ "}
                {l.message}
              </span>
            </div>
          ))
        )}
      </div>
    </section>
  );
}
