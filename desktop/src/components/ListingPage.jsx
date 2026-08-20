import React, { useMemo, useState } from "react";
import { GAME_PRESETS, QTY_PRESETS } from "../constants/presets";
import {
  TA2_CUM_QTY_MAX_OPTIONS,
  normalizeCumQtyMax,
  normalizeKrMinUnit,
  normalizeKrCompareRank,
  ta2CumQtyBand,
  needsKrCompare,
} from "../lib/ta2Qty";
import { fmt } from "../lib/format";
import { formatQtyRange, qtyRank } from "../lib/qty";
import {
  isParticipatingOrder,
  stageLabel,
  orderKey,
  orderStage,
} from "../lib/orders";
import LogPanel from "./LogPanel";
import MonitorBar from "./MonitorBar";

function orderServerText(o) {
  return String(o?.server || o?.raw?.server || o?.title || "");
}

function isCheonServer(o) {
  const t = orderServerText(o);
  return t.includes("천족") || t.includes("天族");
}

function isMaServer(o) {
  const t = orderServerText(o);
  return t.includes("마족") || t.includes("魔族");
}

function selectOrderIds(orders, pred) {
  return (orders || [])
    .filter(isParticipatingOrder)
    .filter(pred)
    .map(orderKey)
    .filter(Boolean);
}

/** 解析 ``1억~5억`` / 单值数量为 (minAbs, maxAbs) */
function qtyAbsPair(text) {
  const raw = String(text || "")
    .replace(/\s/g, "")
    .replace(/～/g, "~")
    .trim();
  if (!raw) return [0, 0];
  const parts = raw.split("~").map((s) => s.trim()).filter(Boolean);
  if (parts.length >= 2) {
    return [qtyRank(parts[0]), qtyRank(parts[1])];
  }
  const n = qtyRank(parts[0] || raw);
  return [n, n];
}

function orderQtyMatchesRange(text, minQ, maxQ) {
  const [lo, hi] = qtyAbsPair(text);
  const wantLo = qtyRank(minQ);
  const wantHi = qtyRank(maxQ);
  if (!wantLo && !wantHi) return false;
  return lo === wantLo && hi === wantHi;
}

export default function ListingPage({
  busy,
  logs,
  call,
  platformStatus,
  setMonitorUrl,
  activePlatform,
  setActivePlatform,
  setActiveJobId,
  dryRun,
  setDryRun,
  liveTrade,
  setLiveTrade,
  priceFloor,
  setPriceFloor,
  priceCeiling,
  setPriceCeiling,
  filterSellers,
  setFilterSellers,
  excludeTitles,
  setExcludeTitles,
  cumQtyMax,
  setCumQtyMax,
  krMinUnit,
  setKrMinUnit,
  krCompareRank,
  setKrCompareRank,
  setSelectedOrders,
  myOrdersForListing,
  selectedForPlatform,
  toggleOrderSelected,
  startMonitor,
  stopMonitor,
  refreshMonitor,
  applyFilters,
  hideOrders,
  showOrders,
  deleteOrders,
  repriceOrders,
  buildJobPayload,
  persistSelectedOrders,
  setOrderUnitPrice,
  getOrderUnitPriceInput,
  setOrderQuantity,
  getOrderQuantityInput,
}) {
  const hangUrl =
    activePlatform === "itemmania"
      ? "https://www.itemmania.com/myroom/sell/sell_regist.html?strRelationType=regist"
      : "https://www.itembay.com/mybay/status/mybayStatusSellList";

  const [qtySelMin, setQtySelMin] = useState("1억");
  const [qtySelMax, setQtySelMax] = useState("5억");
  const qtySelLabel = useMemo(
    () => formatQtyRange(qtySelMin, qtySelMax),
    [qtySelMin, qtySelMax]
  );

  const rangeMatchIds = selectOrderIds(myOrdersForListing, (o) => {
    const id = orderKey(o);
    const edited = id ? getOrderQuantityInput(activePlatform, id) : "";
    const text = String(edited || o.quantity || "").trim();
    return orderQtyMatchesRange(text, qtySelMin, qtySelMax);
  });

  return (
    <div className="listing-page auto-listing">
      <MonitorBar
        label="挂单页:"
        url={hangUrl}
        monitoring={!!platformStatus[activePlatform]?.monitoring}
        statusText={
          platformStatus[activePlatform]?.monitoring ? "挂单遍历中" : "未启动"
        }
        busy={busy}
        onStart={startMonitor}
        onStop={stopMonitor}
        onRefresh={refreshMonitor}
      />

      <div className="al-game-row">
        <span className="al-muted">平台</span>
        {["itembay", "itemmania"].map((p) => (
          <button
            key={p}
            className={`al-chip ${activePlatform === p ? "active" : ""}`}
            onClick={() => {
              setActivePlatform(p);
              const first = GAME_PRESETS[p]?.[0];
              if (first) {
                setActiveJobId(first.id);
                setMonitorUrl(first.url);
              }
            }}
          >
            {p === "itembay" ? "Itembay" : "Itemmania"}
          </button>
        ))}
        <button
          className="al-btn al-btn-light"
          onClick={() =>
            call("platform.start_browser", { platform: activePlatform })
          }
          disabled={busy}
          title="浏览器被关闭时可重新打开，无需重启客户端"
        >
          启动浏览器
        </button>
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
          实盘改价
        </label>
        <div className="al-btn-group">
          <button
            className="al-btn al-btn-primary"
            onClick={repriceOrders}
            disabled={busy}
            title="勾选挂单后：一单一单显示并改价（自动开实盘）"
          >
            一键修改
          </button>
          <button
            className="al-btn al-btn-light"
            onClick={hideOrders}
            disabled={busy}
            title="Itemmania：逐页执行「전체 숨김」（每次只藏当前页）"
          >
            一键隐藏
          </button>
          <button
            className="al-btn al-btn-light"
            onClick={showOrders}
            disabled={busy}
            title="在挂单页点击显示（全部）"
          >
            一键显示
          </button>
          <button
            className="al-btn al-btn-danger"
            onClick={deleteOrders}
            disabled={busy || activePlatform !== "itemmania"}
            title="Itemmania：逐页执行「현재 페이지 물품 삭제」（不可恢复）"
          >
            一键删除
          </button>
        </div>
      </div>

      <section className="al-box">
        <div className="al-box-title">
          <span className="al-ico al-ico-cfg" /> 通用配置
        </div>
        <div className="al-row">
          <span className="al-label">单价下限:</span>
          <input
            className="al-input al-input-sm"
            value={priceFloor}
            onChange={(e) => setPriceFloor(e.target.value)}
          />
          <span className="al-label">单价上限:</span>
          <input
            className="al-input al-input-sm"
            value={priceCeiling}
            onChange={(e) => setPriceCeiling(e.target.value)}
          />
          <button
            className="al-btn al-btn-light"
            onClick={applyFilters}
            disabled={busy}
          >
            ✓ 应用价格筛选
          </button>
          <button
            className="al-btn al-btn-light"
            onClick={async () => {
              setPriceFloor("");
              setPriceCeiling("");
              await call("monitor.update", buildJobPayload({
                price_floor: null,
                price_ceiling: null,
              }));
            }}
            disabled={busy}
          >
            ✕ 清除
          </button>
        </div>
        <div className="al-row">
          <span className="al-label">挂单计算上限:</span>
          <select
            className="al-input al-input-sm"
            value={cumQtyMax}
            onChange={async (e) => {
              const next = normalizeCumQtyMax(e.target.value);
              setCumQtyMax(next);
              await call("settings.update", {
                ta2_cum_qty_max: String(next),
              });
            }}
            title={`各区间均比价：滤假单后取韩网第${krCompareRank || "n"}；DD>第${krCompareRank || "n"}用DD、DD=则挂该档不减10、DD<则该档−10；DD换算100만<阈值则跟该档−10`}
          >
            {TA2_CUM_QTY_MAX_OPTIONS.map((n) => (
              <option key={n} value={n}>
                {n}亿
              </option>
            ))}
          </select>
          <span className="al-hint-inline">
            当前 {ta2CumQtyBand(cumQtyMax)}
            {needsKrCompare(cumQtyMax)
              ? ` · 比价选源（第${krCompareRank || "n"}；相等不减10）`
              : " · 不比价，直接 DD373 反算"}
          </span>
          <span className="al-label">比价第几:</span>
          <input
            className="al-input al-input-sm"
            type="number"
            min="1"
            step="1"
            value={krCompareRank}
            onChange={(e) => setKrCompareRank(e.target.value)}
            onBlur={async () => {
              const next = normalizeKrCompareRank(krCompareRank);
              setKrCompareRank(next);
              await call("settings.update", {
                ta2_kr_compare_rank: next,
              });
            }}
            title="滤假单后按单价从低到高取第几档与 DD373 比价；必须填写，无默认"
            placeholder="必填"
          />
          <span className="al-hint-inline">
            {krCompareRank ? `韩网第${krCompareRank}` : "未填"}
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
            title={`100만당 低于此值视为假单并过滤；同时 DD 换算低于此值则跟韩网第${krCompareRank || "n"}−10。填 0 不过滤`}
            placeholder="400"
          />
          <span className="al-hint-inline">
            100만당≥{krMinUnit === "" ? "…" : krMinUnit}（0=不过滤）
          </span>
        </div>
        <div className="al-row">
          <span className="al-label">标题:</span>
          <input
            className="al-input al-input-md"
            value={excludeTitles}
            onChange={(e) => setExcludeTitles(e.target.value)}
            placeholder="排除标题，多个用逗号分隔"
            title={`标题相同的行情挂单跳过，再从其余中取第${krCompareRank || "n"}价`}
          />
          <button
            className="al-btn al-btn-light"
            onClick={applyFilters}
            disabled={busy}
          >
            ✓ 确认
          </button>
          <button
            className="al-btn al-btn-light"
            onClick={async () => {
              setExcludeTitles("");
              await call("monitor.update", buildJobPayload({ exclude_titles: "" }));
            }}
            disabled={busy}
          >
            ✕ 清除
          </button>
          <span className="al-hint-inline">
            标题相同则跳过该单，再选其余第{krCompareRank || "n"}价；多个标题用 , 或 ， 分隔
          </span>
        </div>
        <div className="al-box-foot">
          塔2 ·{" "}
          {needsKrCompare(cumQtyMax)
            ? `累计>${ta2CumQtyBand(cumQtyMax)}：DD&gt;第${krCompareRank || "n"}用DD、DD=则挂该档不减10、DD&lt;则该档−10（假单滤100만당&lt;${krMinUnit || 0}；DD换算&lt;${krMinUnit || 0}跟第${krCompareRank || "n"}−10）`
            : `仅 DD373 累计>${ta2CumQtyBand(cumQtyMax)}反算（不比价）`}
          ；其它游戏须行情&gt;DD373。挂单一单一单显示改价。单价列灰字是当前价占位，须点入后真正输入才按手动价改；留空则自动算价。请先填汇率并勾选挂单
        </div>
      </section>

      <section className="al-box">
        <div className="al-box-title al-list-head">
          <span>
            <span className="al-ico al-ico-pin" /> 选择挂单 ·{" "}
            {activePlatform === "itemmania" ? "Mania" : "Bay"}
          </span>
          <span className="al-count">
            已选 {selectedForPlatform.length} /{" "}
            {myOrdersForListing.filter(isParticipatingOrder).length}
          </span>
          <div className="al-actions">
            <button
              className="al-btn al-btn-light al-btn-xs"
              disabled={
                busy ||
                myOrdersForListing.filter(isParticipatingOrder).length === 0
              }
              onClick={() => {
                const ids = selectOrderIds(myOrdersForListing, () => true);
                setSelectedOrders((prev) => {
                  const next = { ...prev, [activePlatform]: ids };
                  persistSelectedOrders(next);
                  return next;
                });
              }}
            >
              全选
            </button>
            <button
              className="al-btn al-btn-light al-btn-xs"
              disabled={
                busy ||
                selectOrderIds(myOrdersForListing, isCheonServer).length === 0
              }
              onClick={() => {
                const ids = selectOrderIds(myOrdersForListing, isCheonServer);
                setSelectedOrders((prev) => {
                  const next = { ...prev, [activePlatform]: ids };
                  persistSelectedOrders(next);
                  return next;
                });
              }}
              title="勾选天族区服挂单"
            >
              全选天
            </button>
            <button
              className="al-btn al-btn-light al-btn-xs"
              disabled={
                busy ||
                selectOrderIds(myOrdersForListing, isMaServer).length === 0
              }
              onClick={() => {
                const ids = selectOrderIds(myOrdersForListing, isMaServer);
                setSelectedOrders((prev) => {
                  const next = { ...prev, [activePlatform]: ids };
                  persistSelectedOrders(next);
                  return next;
                });
              }}
              title="勾选魔族区服挂单"
            >
              全选魔
            </button>
            <button
              className="al-btn al-btn-light al-btn-xs"
              disabled={busy || selectedForPlatform.length === 0}
              onClick={() => {
                setSelectedOrders((prev) => {
                  const next = { ...prev, [activePlatform]: [] };
                  persistSelectedOrders(next);
                  return next;
                });
              }}
            >
              清空
            </button>
            <button
              className="al-btn al-btn-light al-btn-xs"
              disabled={busy}
              onClick={() =>
                call("platform.refresh_orders", {
                  platform: activePlatform,
                })
              }
            >
              刷新挂单
            </button>
          </div>
        </div>
        <div className="al-row al-qty-sel-row">
          <span className="al-label">数量区间:</span>
          <select
            className="al-input al-input-sm"
            value={qtySelMin}
            onChange={(e) => {
              const v = e.target.value;
              setQtySelMin(v);
              if (qtyRank(v) > qtyRank(qtySelMax)) setQtySelMax(v);
            }}
            title="区间下限"
          >
            {QTY_PRESETS.map((q) => (
              <option key={`sel-min-${q}`} value={q}>
                {q}
              </option>
            ))}
          </select>
          <span className="al-muted">~</span>
          <select
            className="al-input al-input-sm"
            value={qtySelMax}
            onChange={(e) => {
              const v = e.target.value;
              setQtySelMax(v);
              if (qtyRank(v) < qtyRank(qtySelMin)) setQtySelMin(v);
            }}
            title="区间上限"
          >
            {QTY_PRESETS.map((q) => (
              <option key={`sel-max-${q}`} value={q}>
                {q}
              </option>
            ))}
          </select>
          <span className="al-hint-inline">{qtySelLabel}</span>
          <button
            className="al-btn al-btn-light al-btn-xs"
            disabled={busy || rangeMatchIds.length === 0}
            onClick={() => {
              setSelectedOrders((prev) => {
                const next = { ...prev, [activePlatform]: rangeMatchIds };
                persistSelectedOrders(next);
                return next;
              });
            }}
            title={`勾选数量为 ${qtySelLabel} 的挂单（含已手动改数量）`}
          >
            按区间选 ({rangeMatchIds.length})
          </button>
        </div>
        <div className="table-wrap al-table-wrap">
          <table className="al-table">
            <thead>
              <tr>
                <th style={{ width: 40 }}>选</th>
                <th>单号</th>
                <th>游戏</th>
                <th>服务器</th>
                <th>商品</th>
                <th>数量</th>
                <th>单价</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              {myOrdersForListing.length === 0 ? (
                <tr>
                  <td colSpan={8} className="al-empty">
                    暂无挂单 — 先在行情页登录并刷新挂单
                  </td>
                </tr>
              ) : (
                myOrdersForListing.map((o, i) => {
                  const id = orderKey(o);
                  const canSelect = isParticipatingOrder(o);
                  const checked =
                    canSelect && id && selectedForPlatform.includes(id);
                  return (
                    <tr key={id || i} className={checked ? "mine" : ""}>
                      <td>
                        <input
                          type="checkbox"
                          disabled={!id || !canSelect}
                          checked={!!checked}
                          onChange={(e) =>
                            toggleOrderSelected(
                              activePlatform,
                              id,
                              e.target.checked
                            )
                          }
                        />
                      </td>
                      <td className="mono">{id || "-"}</td>
                      <td>{o.game || "-"}</td>
                      <td>{o.server || o.raw?.server || "-"}</td>
                      <td className="title" title={o.title}>
                        {o.title}
                      </td>
                      <td>
                        {canSelect ? (
                          <input
                            className="al-input al-input-qty"
                            value={getOrderQuantityInput(activePlatform, id)}
                            onChange={(e) =>
                              setOrderQuantity(
                                activePlatform,
                                id,
                                e.target.value
                              )
                            }
                            placeholder={o.quantity || ""}
                            title="留空则保持原数量；填写则改价时一并写入（如 1억~5억）"
                          />
                        ) : (
                          o.quantity || "-"
                        )}
                      </td>
                      <td>
                        {canSelect ? (
                          <input
                            className="al-input al-input-price"
                            value={getOrderUnitPriceInput(activePlatform, id)}
                            onChange={(e) =>
                              setOrderUnitPrice(
                                activePlatform,
                                id,
                                e.target.value
                              )
                            }
                            placeholder={fmt(o.unit_price)}
                            title="填写后按此数字写入站点（与列表同口径）。留空=自动算价。勿只看灰字占位，需点入输入框真正填写"
                          />
                        ) : (
                          fmt(o.unit_price)
                        )}
                      </td>
                      <td title={orderStage(o) || o.status || ""}>
                        {stageLabel(o)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
        <div className="al-box-foot">
          「等待支付」「正在销售」仅展示，不参与勾选 / 改价 / 隐藏
        </div>
      </section>

      <section className="al-box">
        <div className="al-box-title">
          <span className="al-ico al-ico-pin" /> 卖家筛选
        </div>
        <div className="al-row">
          <span className="al-label">输入卖家名称 (多个用逗号分隔) :</span>
          <input
            className="al-input al-input-grow"
            value={filterSellers}
            onChange={(e) => setFilterSellers(e.target.value)}
          />
          <button
            className="al-btn al-btn-light"
            onClick={applyFilters}
            disabled={busy}
          >
            🔍 筛选
          </button>
          <button
            className="al-btn al-btn-light"
            onClick={async () => {
              setFilterSellers("");
              await call(
                "monitor.update",
                buildJobPayload({ filter_sellers: "" })
              );
            }}
            disabled={busy}
          >
            ✕ 清除
          </button>
        </div>
        <div className="al-box-foot">输入卖家名称进行筛选</div>
      </section>

      <LogPanel logs={logs} busy={busy} onClear={() => call("logs.clear")} />
    </div>
  );
}
