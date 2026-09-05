import { normalizeCumQtyMax, ta2CumQtyBand } from "../lib/ta2Qty";
import { patchFxRates } from "../lib/fxRates";
import LogPanel from "./LogPanel";
import PlatformAuthBar from "./PlatformAuthBar";
import TradeModeToggles from "./TradeModeToggles";
import QtyRangeSelect from "./QtyRangeSelect";
import Ta2CumQtySelect from "./Ta2CumQtySelect";

export default function AutoListPage({
  busy,
  browserBusy,
  logs,
  call,
  loginPlatform,
  openDataDir,
  startBrowser,
  stopBrowser,
  clientRef,
  platformStatus,
  accounts,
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
        <PlatformAuthBar
          platform="itemmania"
          platformLabel="Itemmania"
          loggedIn={platformStatus.itemmania?.logged_in}
          username={accounts.itemmania?.username}
          busy={busy}
          browserBusy={browserBusy}
          onLogin={() => loginPlatform("itemmania")}
          onOpenDataDir={openDataDir}
          onStartBrowser={startBrowser}
          onStopBrowser={stopBrowser}
        />
      </div>

      <div className="al-game-row">
        <span className="al-muted">平台</span>
        <button className="al-chip active">Itemmania</button>
        <span className="al-muted">游戏</span>
        <button className="al-chip active">塔2</button>
        <span className="al-label">Mania 汇率:</span>
        <input
          className="al-input al-input-sm"
          value={fxRates.itemmania}
          onChange={(e) =>
            patchFxRates(
              setFxRates,
              clientRef,
              fxSaveTimer,
              "itemmania",
              e.target.value
            )
          }
          placeholder="例 0.0049"
        />
      </div>

      <section className="al-box">
        <div className="al-box-title">
          <span className="al-ico al-ico-cfg" /> 自动上架 · Itemmania
        </div>
        <div className="al-row">
          <TradeModeToggles
            dryRun={dryRun}
            setDryRun={setDryRun}
            liveTrade={liveTrade}
            setLiveTrade={setLiveTrade}
            dryLabel="Dry-run（只填表不点注册）"
            liveLabel="实盘上架"
            liveRequiresDryOff
          />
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
          <QtyRangeSelect
            min={listQtyMin}
            max={listQtyMax}
            onMinChange={setListQtyMin}
            onMaxChange={setListQtyMax}
            minTitle="最小数量"
            maxTitle="最大数量"
            hint={listQty}
          />
          <span className="al-label">DD累计上限:</span>
          <Ta2CumQtySelect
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
            <span className="al-hint-inline">{ta2CumQtyBand(cumQtyMax)}</span>
          </Ta2CumQtySelect>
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
                ? "挂单同源算价后实盘上架"
                : "挂单同源算价后试填表单"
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
            placeholder="默认：下限~上限 게임머니 팝니다"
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
            placeholder={`写入 Itemmania「상세설명」\n例：즉시거래 가능 / 안전거래`}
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
            `流程：登录 → 多选区服 → 数量区间与 DD 累计上限（当前 ${ta2CumQtyBand(cumQtyMax)}）→ 单价口径 → 试填/实盘。算价与自动挂单同源；暂停后可「继续上架」。`}
        </div>
      </section>

      <LogPanel
        logs={logs}
        busy={busy}
        onClear={() => call("logs.clear")}
      />
    </div>
  );
}
