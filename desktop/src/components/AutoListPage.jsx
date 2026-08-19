import React from "react";
import { GAME_PRESETS, QTY_PRESETS } from "../constants/presets";
import {
  TA2_CUM_QTY_MAX_OPTIONS,
  normalizeCumQtyMax,
  normalizeKrMinUnit,
  ta2CumQtyBand,
  needsKrCompare,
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
  krMinUnit,
  setKrMinUnit,
  listServers,
  listQuotes,
  listQtyMin,
  setListQtyMin,
  listQtyMax,
  setListQtyMax,
  listQty,
  listTitle,
  setListTitle,
  listDesc,
  setListDesc,
  listUnit,
  setListUnit,
  listTradeUnit,
  setListTradeUnit,
  listTotal,
  listHow,
  setListHow,
  listChar,
  setListChar,
  listMsg,
  listServerOptions,
  selectListServers,
  toggleListServer,
  runAutoList,
  pauseAutoList,
  autoListRunning,
  serverLabel,
  setListQuotes,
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
                {platformStatus.itemmania?.logged_in ? "已登 · 重新登录" : "登录 Itemmania"}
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
              placeholder="CNY/KRW"
            />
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
              Dry-run
            </label>
            <label className="al-check">
              <input
                type="checkbox"
                checked={liveTrade}
                onChange={(e) => {
                  const on = e.target.checked;
                  setLiveTrade(on);
                  if (on) setDryRun(false);
                }}
              />
              实盘上架
            </label>
          </div>

          <section className="al-box" style={{ borderColor: "#3b82f6" }}>
            <div className="al-box-title">
              <span className="al-ico al-ico-pin" /> 自动上架 · 分割销售（数量区间）
            </div>
            <div className="al-row al-row-top">
              <span className="al-label">区服:</span>
              <div className="al-server-pick">
                <div className="al-row" style={{ marginBottom: 4 }}>
                  <button
                    type="button"
                    className="al-btn al-btn-light al-btn-xs"
                    onClick={() => selectListServers([...listServerOptions])}
                  >
                    全选
                  </button>
                  {(serverLabel || "塔2") === "塔2" ? (
                    <>
                      <button
                        type="button"
                        className="al-btn al-btn-light al-btn-xs"
                        onClick={() =>
                          selectListServers(
                            listServerOptions.filter((s) => s.includes("천족"))
                          )
                        }
                      >
                        全选天族
                      </button>
                      <button
                        type="button"
                        className="al-btn al-btn-light al-btn-xs"
                        onClick={() =>
                          selectListServers(
                            listServerOptions.filter((s) => s.includes("마족"))
                          )
                        }
                      >
                        全选魔族
                      </button>
                    </>
                  ) : null}
                  <button
                    type="button"
                    className="al-btn al-btn-light al-btn-xs"
                    onClick={() => selectListServers([])}
                  >
                    清空
                  </button>
                  <span className="al-hint-inline">
                    已选 {listServers.length} / {listServerOptions.length}
                  </span>
                </div>
                <div className="al-server-chips">
                  {listServerOptions.map((s) => (
                    <button
                      key={s}
                      type="button"
                      className={`al-chip ${
                        listServers.includes(s) ? "active" : ""
                      }`}
                      onClick={() => toggleListServer(s)}
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            </div>
            <div className="al-row">
              <span className="al-label">数量区间:</span>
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
              <span className="al-label">挂单计算上限:</span>
              <select
                className="al-input al-input-sm"
                value={cumQtyMax}
                onChange={async (e) => {
                  const next = normalizeCumQtyMax(e.target.value);
                  setCumQtyMax(next);
                  setListQuotes([]);
                  setListHow("");
                  await call("settings.update", {
                    ta2_cum_qty_max: String(next),
                  });
                }}
                title="各区间均比价：滤假单后取韩网第4；DD>第4用DD、DD=第4挂第4不减10、DD<第4则第4−10；DD换算100만당<阈值则跟第4−10；池深不够时按 1 亿降到 3 亿"
              >
                {TA2_CUM_QTY_MAX_OPTIONS.map((n) => (
                  <option key={n} value={n}>
                    {n}亿
                  </option>
                ))}
              </select>
              <span className="al-hint-inline">
                {ta2CumQtyBand(cumQtyMax)}
                {needsKrCompare(cumQtyMax) ? " · 比价" : " · 不比价"}
              </span>
              <span className="al-label">假单过滤:</span>
              <input
                className="al-input al-input-sm"
                type="number"
                min="0"
                step="1"
                value={krMinUnit}
                onChange={(e) => setKrMinUnit(e.target.value)}
                onBlur={async () => {
                  const next = normalizeKrMinUnit(krMinUnit, 0);
                  setKrMinUnit(next);
                  await call("settings.update", {
                    ta2_kr_min_unit_100man: next,
                  });
                }}
                title="100만당 低于此值视为假单并过滤；DD 换算低于此值则跟韩网第4−10。填 0 不过滤"
                placeholder="400"
              />
              <span className="al-hint-inline">
                ≥{krMinUnit === "" ? "…" : krMinUnit}
              </span>
              <span className="al-label">单价口径:</span>
              <select
                className="al-input al-input-sm"
                value={listTradeUnit}
                onChange={(e) => {
                  const next = Number(e.target.value) === 100 ? 100 : 1000;
                  setListTradeUnit((prev) => {
                    const raw = Number(listUnit);
                    if (Number.isFinite(raw) && raw > 0) {
                      const cheon =
                        prev === 100 ? Math.round(raw * 10) : Math.round(raw);
                      setListUnit(
                        String(
                          next === 100
                            ? Math.round(cheon / 10)
                            : Math.round(cheon)
                        )
                      );
                    }
                    return next;
                  });
                }}
                title="写入 Itemmania 分割单价的당位"
              >
                <option value={100}>100万单价</option>
                <option value={1000}>1000万单价</option>
              </select>
              <span className="al-label">
                统一单价({listTradeUnit === 100 ? "100万당" : "1000万당"}):
              </span>
              <input
                className="al-input al-input-sm"
                value={listUnit}
                onChange={(e) => setListUnit(e.target.value)}
                placeholder="可选"
                title="留空：逐服现算现上；填写则按当前单价口径全部统一"
              />
              <span className="al-label">参考总价:</span>
              <input
                className="al-input al-input-sm"
                value={listTotal}
                readOnly
                placeholder="上架后显示"
                title="按区间上限估算（分割单实际按单价成交）"
              />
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
            ) : listHow ? (
              <div className="al-row">
                <span className="al-hint-inline">定价依据：{listHow}</span>
              </div>
            ) : null}
            <div className="al-box-foot">
              {listMsg ||
                `流程：登录 → 多选区服 → 选数量区间与挂单计算上限（当前 ${ta2CumQtyBand(cumQtyMax)}）→ 单价口径 → 试填/实盘。留空统一单价时按 DD373 逐服算价再上架。`}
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
