import { GAME_PRESETS, QTY_PRESETS } from "../constants/presets";
import {
  TA2_CUM_QTY_MAX_OPTIONS,
  normalizeCumQtyMax,
  ta2CumQtyBand,
} from "../lib/ta2Qty";
import { qtyRank } from "../lib/qty";
import LogPanel from "./LogPanel";

export default function AutoListPage({
  busy,
  logs,
  call,
  clientRef,
  platformStatus,
  accounts,
  setMonitorUrl,
  activeJobId,
  setActiveJobId,
  fxRates,
  setFxRates,
  fxSaveTimer,
  dryRun,
  setDryRun,
  liveTrade,
  setLiveTrade,
  cumQtyMax,
  setCumQtyMax,
  listServers,
  listQuotes,
  setListQuotes,
  listQtyMin,
  setListQtyMin,
  listQtyMax,
  setListQtyMax,
  listQty,
  listTitle,
  setListTitle,
  listDesc,
  setListDesc,
  listTradeUnit,
  setListTradeUnit,
  listChar,
  setListChar,
  listMsg,
  listServerOptions,
  selectListServers,
  toggleListServer,
  runAutoList,
  continueAutoList,
  pauseAutoList,
  autoListRunning,
  autoListResumeServers,
}) {
  return (
    <div className="listing-page auto-listing">
      <div className="al-monitor-bar">
        <div className="al-url">
          <span className="al-label">上架页:</span>
          <input
            className="al-input al-input-url"
            readOnly
            value="https://www.itemmania.com/sell/?game=…"
          />
        </div>
        <div className="al-actions">
          <button
            className="al-btn al-btn-light"
            onClick={() => call("platform.login", { platform: "itemmania" })}
            disabled={busy}
          >
            {platformStatus.itemmania?.logged_in
              ? "已登 · 重新登录"
              : "登录 Itemmania"}
          </button>
          <button
            className="al-btn al-btn-light"
            onClick={() =>
              call("platform.start_browser", { platform: "itemmania" })
            }
            disabled={busy}
            title="浏览器被关闭时可重新打开，无需重启客户端"
          >
            启动浏览器
          </button>
          <span
            className={`al-status ${
              platformStatus.itemmania?.logged_in ? "on" : ""
            }`}
          >
            ●{" "}
            {platformStatus.itemmania?.logged_in
              ? `已登录 ${accounts.itemmania?.username || ""}`
              : "未登录"}
          </span>
        </div>
      </div>

      <div className="al-game-row">
        <span className="al-muted">平台</span>
        <button className="al-chip active">Itemmania</button>
        <span className="al-muted">游戏</span>
        {GAME_PRESETS.itemmania.map((g) => (
          <button
            key={g.id}
            className={`al-chip ${activeJobId === g.id ? "active" : ""}`}
            onClick={() => {
              setActiveJobId(g.id);
              setMonitorUrl(g.url);
            }}
          >
            {g.label}
          </button>
        ))}
        <span className="al-label">Mania 汇率:</span>
        <input
          className="al-input al-input-sm"
          value={fxRates.itemmania}
          onChange={(e) => {
            const value = e.target.value;
            setFxRates((prev) => {
              const next = { ...prev, itemmania: value };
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
          placeholder="例 0.0049"
        />
      </div>

      <section className="al-box">
        <div className="al-box-title">
          <span className="al-ico al-ico-cfg" /> 自动上架 · Itemmania
        </div>
        <div className="al-row">
          <label className="al-check">
            <input
              type="checkbox"
              checked={dryRun}
              onChange={(e) => {
                const on = e.target.checked;
                setDryRun(on);
                if (on) setLiveTrade(false);
              }}
            />
            Dry-run（只填表不点注册）
          </label>
          <label className="al-check">
            <input
              type="checkbox"
              checked={liveTrade && !dryRun}
              onChange={(e) => {
                const on = e.target.checked;
                setLiveTrade(on);
                if (on) setDryRun(false);
              }}
            />
            实盘上架
          </label>
        </div>

        <div className="al-row">
          <span className="al-label">区服:</span>
          <button
            className="al-btn al-btn-light"
            onClick={() => selectListServers(listServerOptions)}
            disabled={!listServerOptions.length}
          >
            全选
          </button>
          <button
            className="al-btn al-btn-light"
            onClick={() => selectListServers([])}
          >
            清空
          </button>
          <span className="al-hint-inline">
            已选 {listServers.length} / {listServerOptions.length}
          </span>
        </div>
        <div className="al-chip-row">
          {listServerOptions.map((s) => (
            <button
              key={s}
              className={`al-chip ${listServers.includes(s) ? "active" : ""}`}
              onClick={() => toggleListServer(s)}
            >
              {s}
            </button>
          ))}
        </div>

        <div className="al-row">
          <span className="al-label">数量:</span>
          <select
            className="al-input al-input-sm"
            value={listQtyMin}
            onChange={(e) => {
              const v = e.target.value;
              setListQtyMin(v);
              if (qtyRank(v) > qtyRank(listQtyMax)) setListQtyMax(v);
            }}
            title="最小数量"
          >
            {QTY_PRESETS.map((q) => (
              <option key={`min-${q}`} value={q}>
                {q}
              </option>
            ))}
          </select>
          <span className="al-muted">~</span>
          <select
            className="al-input al-input-sm"
            value={listQtyMax}
            onChange={(e) => {
              const v = e.target.value;
              setListQtyMax(v);
              if (qtyRank(v) < qtyRank(listQtyMin)) setListQtyMin(v);
            }}
            title="最大数量"
          >
            {QTY_PRESETS.map((q) => (
              <option key={`max-${q}`} value={q}>
                {q}
              </option>
            ))}
          </select>
          <span className="al-hint-inline">{listQty}</span>
          <span className="al-label">DD累计上限:</span>
          <select
            className="al-input al-input-sm"
            value={cumQtyMax}
            onChange={async (e) => {
              const next = normalizeCumQtyMax(e.target.value);
              setCumQtyMax(next);
              setListQuotes([]);
              await call("settings.update", {
                ta2_cum_qty_max: String(next),
              });
            }}
            title="塔2 DD373 累计取价上限；池深不够时按 1 亿降到 3 亿"
          >
            {TA2_CUM_QTY_MAX_OPTIONS.map((n) => (
              <option key={n} value={n}>
                {n}亿
              </option>
            ))}
          </select>
          <span className="al-hint-inline">{ta2CumQtyBand(cumQtyMax)}</span>
          <span className="al-label">单价口径:</span>
          <select
            className="al-input al-input-sm"
            value={listTradeUnit}
            onChange={(e) => {
              setListTradeUnit(Number(e.target.value) === 100 ? 100 : 1000);
            }}
            title="写入 Itemmania 分割单价的당位"
          >
            <option value={100}>100万单价</option>
            <option value={1000}>1000万单价</option>
          </select>
          <button
            className="al-btn al-btn-light"
            onClick={runAutoList}
            disabled={busy || autoListRunning}
            title={
              liveTrade && !dryRun
                ? "逐服算价后实盘上架"
                : "逐服算价后试填表单"
            }
          >
            {autoListRunning
              ? "上架中…"
              : liveTrade && !dryRun
                ? "实盘上架"
                : "试填表单"}
          </button>
          <button
            className="al-btn al-btn-light"
            onClick={continueAutoList}
            disabled={
              busy || autoListRunning || !autoListResumeServers?.length
            }
            title={
              autoListResumeServers?.length
                ? `从未完成的 ${autoListResumeServers.length} 个区服继续上架`
                : "暂停后才有可继续的区服"
            }
          >
            继续上架
            {autoListResumeServers?.length
              ? ` (${autoListResumeServers.length})`
              : ""}
          </button>
          <button
            className="al-btn al-btn-danger"
            onClick={pauseAutoList}
            disabled={!autoListRunning}
            title="立即暂停上架（打断当前区服，不再继续）"
          >
            暂停上架
          </button>
        </div>

        <div className="al-row">
          <span className="al-label">标题:</span>
          <input
            className="al-input al-input-grow"
            value={listTitle}
            onChange={(e) => setListTitle(e.target.value)}
            placeholder="默认：下限 ~ 上限 게임머니 팝니다"
          />
          <span className="al-label">角色:</span>
          <input
            className="al-input al-input-sm"
            value={listChar}
            onChange={(e) => setListChar(e.target.value)}
            placeholder="可选"
          />
        </div>
        <div className="al-row al-row-top">
          <span className="al-label">详细描述:</span>
          <textarea
            className="al-input al-textarea"
            rows={4}
            value={listDesc}
            onChange={(e) => setListDesc(e.target.value)}
            placeholder={
              "写入 Itemmania「상세설명」\n例：즉시거래 가능 / 안전거래"
            }
          />
        </div>
        {listQuotes.length > 0 ? (
          <div className="al-quote-list">
            {listQuotes.map((q) => (
              <div
                key={q.server}
                className={`al-quote-item ${q.ok ? "ok" : "err"}`}
              >
                <b>{q.server}</b>
                {q.ok
                  ? ` · ${q.unit_price}원/${listTradeUnit}만 · 总价 ${q.total_price}`
                  : ` · ${q.how}`}
              </div>
            ))}
          </div>
        ) : null}
        <div className="al-box-foot">
          {listMsg ||
            `流程：登录 → 多选区服 → 数量区间与 DD 累计上限（当前 ${ta2CumQtyBand(cumQtyMax)}）→ 单价口径 → 试填/实盘。逐服按 DD373 算价上架；暂停后可「继续上架」。`}
        </div>
      </section>

      <LogPanel logs={logs} busy={busy} onClear={() => call("logs.clear")} />
    </div>
  );
}
