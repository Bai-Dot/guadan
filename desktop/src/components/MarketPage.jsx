import React from "react";
import { GAME_PRESETS } from "../constants/presets";
import { fmt, fmtUnit, listingServer } from "../lib/format";
import PlatformPanel from "./PlatformPanel";
import ComparePanel from "./ComparePanel";
import LogPanel from "./LogPanel";
import MonitorBar from "./MonitorBar";

export default function MarketPage({
  busy,
  logs,
  call,
  clientRef,
  platformStatus,
  accounts,
  orders,
  listings,
  compare,
  monitorUrl,
  setMonitorUrl,
  activePlatform,
  activeJobId,
  fxRates,
  setFxRates,
  fxSaveTimer,
  cumQtyMax,
  startMonitor,
  stopMonitor,
  refreshMonitor,
  selectGame,
  lowestPriceLabel,
  serverLabel,
}) {
  return (
    <div className="market-page auto-listing">
      <div className="al-orders-row">
        <PlatformPanel
          title="Itembay"
          status={platformStatus.itembay}
          account={accounts.itembay}
          orders={orders.itembay}
          busy={busy}
          onLogin={() => call("platform.login", { platform: "itembay" })}
          onStartBrowser={() =>
            call("platform.start_browser", { platform: "itembay" })
          }
          onStop={() => call("platform.stop", { platform: "itembay" })}
          onRefresh={() =>
            call("platform.refresh_orders", { platform: "itembay" })
          }
        />
        <PlatformPanel
          title="Mania"
          status={platformStatus.itemmania}
          account={accounts.itemmania}
          orders={orders.itemmania}
          busy={busy}
          onLogin={() => call("platform.login", { platform: "itemmania" })}
          onStartBrowser={() =>
            call("platform.start_browser", { platform: "itemmania" })
          }
          onStop={() => call("platform.stop", { platform: "itemmania" })}
          onRefresh={() =>
            call("platform.refresh_orders", { platform: "itemmania" })
          }
        />
      </div>

      <MonitorBar
        label="监控地址:"
        urlEditable
        url={monitorUrl}
        onUrlChange={setMonitorUrl}
        monitoring={!!platformStatus[activePlatform]?.monitoring}
        statusText={
          platformStatus[activePlatform]?.monitoring ? "监控中" : "未启动"
        }
        busy={busy}
        onStart={startMonitor}
        onStop={stopMonitor}
        onRefresh={refreshMonitor}
        startText="▶ 开始定时"
        stopText="■ 停止"
      />

      <div className="al-game-row">
        <span className="al-muted">平台游戏</span>
        {["itembay", "itemmania"].map((p) =>
          GAME_PRESETS[p].map((g) => (
            <button
              key={g.id}
              className={`al-chip ${activeJobId === g.id ? "active" : ""}`}
              onClick={() => selectGame(p, g)}
            >
              {p === "itembay" ? "Bay" : "Mania"}·{g.label}
            </button>
          ))
        )}
      </div>

      <section className="al-box al-compare-box">
        <div className="al-box-title al-list-head">
          <span>
            <span className="al-ico al-ico-cfg" /> 行情摘要 · {serverLabel}
          </span>
          <span className="al-count">
            共 {listings.length} 条 · 最低 {lowestPriceLabel}
          </span>
        </div>
        <div className="al-compare-row">
          <div className="al-summary-inline">
            <span>
              平台 <b>{activePlatform}</b>
            </span>
            <span>
              服务器 <b>{serverLabel}</b>
            </span>
            <span>
              共 <b>{listings.length}</b> 条
            </span>
            <span>
              最低单价 <b>{lowestPriceLabel}</b>
            </span>
          </div>
          <ComparePanel
            compare={compare}
            label={serverLabel}
            platform={
              compare?.platform ||
              (activePlatform === "dd373" ? "itembay" : activePlatform)
            }
            rates={fxRates}
            cumQtyMax={cumQtyMax}
            onRateChange={(key, value) => {
              setFxRates((prev) => {
                const next = { ...prev, [key]: value };
                if (fxSaveTimer.current) clearTimeout(fxSaveTimer.current);
                const snapshot = next;
                fxSaveTimer.current = setTimeout(() => {
                  clientRef.current
                    ?.send("settings.update", {
                      fx_rate_itembay: String(snapshot.itembay ?? ""),
                      fx_rate_itemmania: String(snapshot.itemmania ?? ""),
                    })
                    .catch(() => {});
                }, 400);
                return next;
              });
            }}
          />
        </div>
      </section>

      <section className="al-box al-list-box">
        <div className="al-box-title al-list-head">
          <span>
            <span className="al-ico al-ico-bolt" />{" "}
            {serverLabel || "市场"}行情列表（置顶高亮）
          </span>
          <span className="al-count">共 {listings.length} 条</span>
        </div>
        <div className="table-wrap al-table-wrap">
          <table className="al-table">
            <thead>
              <tr>
                <th>序号</th>
                <th>类型</th>
                <th>商品标题</th>
                <th>服务器</th>
                <th>卖家</th>
                <th>评分</th>
                <th>数量</th>
                <th>总价</th>
                <th>单价</th>
                <th>时间</th>
              </tr>
            </thead>
            <tbody>
              {listings.length === 0 ? (
                <tr>
                  <td colSpan={10} className="al-empty">
                    暂无行情 — 选择游戏后点击「立即刷新」
                  </td>
                </tr>
              ) : (
                listings.map((row, i) => (
                  <tr key={row.order_id || i}>
                    <td>{row.index || i + 1}</td>
                    <td>{row.item_type || "-"}</td>
                    <td className="title" title={row.title}>
                      {row.title || "-"}
                    </td>
                    <td>{listingServer(row, serverLabel)}</td>
                    <td>{row.seller || "-"}</td>
                    <td>{row.rating || "-"}</td>
                    <td>{row.quantity || "-"}</td>
                    <td>{fmt(row.total_price)}</td>
                    <td>{fmtUnit(row, activePlatform)}</td>
                    <td>{row.time || "-"}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <LogPanel
        logs={logs}
        busy={busy}
        recent={80}
        onClear={() => call("logs.clear")}
      />
    </div>
  );
}
