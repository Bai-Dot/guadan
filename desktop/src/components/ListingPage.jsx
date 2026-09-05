import React, { useMemo, useState } from "react";
import {
  normalizeCumQtyMax,
  normalizeKrMinUnit,
  normalizeKrCompareRank,
  ta2CumQtyBand,
} from "../lib/ta2Qty";
import { fmt } from "../lib/format";
import { formatQtyRange } from "../lib/qty";
import { selectIdsByQtyRange } from "../lib/hangSelect";
import {
  isParticipatingOrder,
  stageLabel,
  orderKey,
  orderStage,
  isCheonServer,
  isMaServer,
} from "../lib/orders";
import { patchFxRates } from "../lib/fxRates";
import LogPanel from "./LogPanel";
import MonitorBar from "./MonitorBar";
import PlatformAuthBar from "./PlatformAuthBar";
import TradeModeToggles from "./TradeModeToggles";
import Ta2CumQtySelect from "./Ta2CumQtySelect";
import OrderSelectToolbar from "./OrderSelectToolbar";

export default function ListingPage({
  busy,
  visibilityBusy,
  browserBusy,
  logs,
  call,
  clientRef,
  startBrowser,
  stopBrowser,
  platformStatus,
  accounts,
  loginPlatform,
  openDataDir,
  setMonitorUrl,
  activePlatform,
  setActivePlatform,
  dryRun,
  setDryRun,
  liveTrade,
  setLiveTrade,
  priceFloor,
  setPriceFloor,
  priceCeiling,
  setPriceCeiling,
  fxRates,
  setFxRates,
  fxSaveTimer,
  excludeTitles,
  setExcludeTitles,
  serverLabel,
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
  const hangTitlesFixed = true;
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

  const qtyOpts = useMemo(
    () => ({
      platform: activePlatform,
      min: qtySelMin,
      max: qtySelMax,
      getQtyInput: getOrderQuantityInput,
    }),
    [activePlatform, qtySelMin, qtySelMax, getOrderQuantityInput]
  );

  const rangeMatchIds = useMemo(
    () => selectIdsByQtyRange(myOrdersForListing, qtyOpts),
    [myOrdersForListing, qtyOpts]
  );
  const cheonRangeIds = useMemo(
    () => selectIdsByQtyRange(myOrdersForListing, qtyOpts, isCheonServer),
    [myOrdersForListing, qtyOpts]
  );
  const maRangeIds = useMemo(
    () => selectIdsByQtyRange(myOrdersForListing, qtyOpts, isMaServer),
    [myOrdersForListing, qtyOpts]
  );

  const selectOrderIdsOnPlatform = (ids) => {
    setSelectedOrders((prev) => {
      const next = { ...prev, [activePlatform]: ids };
      persistSelectedOrders(next);
      return next;
    });
  };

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
        extraActions={
          <PlatformAuthBar
            platform={activePlatform}
            platformLabel={activePlatform === "itemmania" ? "Itemmania" : "Itembay"}
            loggedIn={platformStatus[activePlatform]?.logged_in}
            username={accounts[activePlatform]?.username}
            busy={busy}
            browserBusy={browserBusy}
            onLogin={() => loginPlatform(activePlatform)}
            onStartBrowser={startBrowser}
            onStopBrowser={stopBrowser}
            onOpenDataDir={openDataDir}
          />
        }
      />

      <div className="al-game-row">
        <span className="al-muted">平台</span>
        {["itembay", "itemmania"].map((p) => (
          <button
            key={p}
            className={`al-chip ${activePlatform === p ? "active" : ""}`}
            onClick={() => setActivePlatform(p)}
          >
            {p === "itembay" ? "Itembay" : "Itemmania"}
          </button>
        ))}
        <span className="al-muted">游戏</span>
        <button className="al-chip active">塔2</button>
        <span className="al-label">
          {activePlatform === "itembay" ? "Bay" : "Mania"} 汇率:
        </span>
        <input
          className="al-input al-input-sm"
          value={fxRates[activePlatform]}
          onChange={(e) =>
            patchFxRates(
              setFxRates,
              clientRef,
              fxSaveTimer,
              activePlatform,
              e.target.value
            )
          }
          placeholder="例 0.0049"
        />
        <TradeModeToggles
          dryRun={dryRun}
          setDryRun={setDryRun}
          liveTrade={liveTrade}
          setLiveTrade={setLiveTrade}
          dryLabel="Dry-run"
          liveLabel="实盘改价"
        />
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
            disabled={visibilityBusy}
            title="Itemmania：逐页执行「전체 숨김」（每次只藏当前页）"
          >
            {visibilityBusy ? "隐藏中…" : "一键隐藏"}
          </button>
          <button
            className="al-btn al-btn-light"
            onClick={showOrders}
            disabled={visibilityBusy}
            title="在挂单页点击显示（全部）"
          >
            {visibilityBusy ? "显示中…" : "一键显示"}
          </button>
          <button
            className="al-btn al-btn-danger"
            onClick={deleteOrders}
            disabled={visibilityBusy || activePlatform !== "itemmania"}
            title="Itemmania：逐页执行「현재 페이지 물품 삭제」（不可恢复）"
          >
            {visibilityBusy ? "删除中…" : "一键删除"}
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
          <Ta2CumQtySelect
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
            <span className="al-hint-inline">
              当前 {ta2CumQtyBand(cumQtyMax)}
              {` · 比价选源（第${krCompareRank || "n"}；相等不减10）`}
            </span>
          </Ta2CumQtySelect>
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
          {hangTitlesFixed ? (
            <textarea
              className="al-input al-textarea al-input-grow"
              rows={3}
              readOnly
              value={excludeTitles.replace(/,/g, "\n")}
              title="塔2 固定排除标题，不可修改"
            />
          ) : (
            <input
              className="al-input al-input-md"
              value={excludeTitles}
              onChange={(e) => setExcludeTitles(e.target.value)}
              placeholder="排除标题，多个用逗号分隔"
              title={`标题相同的行情挂单跳过，再从其余中取第${krCompareRank || "n"}价`}
            />
          )}
          {!hangTitlesFixed ? (
            <>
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
            </>
          ) : null}
          <span className="al-hint-inline">
            {hangTitlesFixed
              ? `塔2 固定 ${excludeTitles.split(",").filter(Boolean).length} 条排除标题（不可修改）`
              : `标题相同则跳过该单，再选其余第${krCompareRank || "n"}价；多个标题用 , 或 ， 分隔`}
          </span>
        </div>
        <div className="al-box-foot">
          塔2 · 累计&gt;{ta2CumQtyBand(cumQtyMax)}：DD&gt;第{krCompareRank || "n"}
          用DD、DD=则挂该档不减10、DD&lt;则该档−10（假单滤100만당&lt;
          {krMinUnit || 0}；DD换算&lt;{krMinUnit || 0}跟第{krCompareRank || "n"}
          −10）。挂单一单一单显示改价。单价列灰字是当前价占位，须点入后真正输入才按手动价改；留空则自动算价。请先填汇率并勾选挂单
        </div>
      </section>

      <section className="al-box">
        <OrderSelectToolbar
          busy={busy}
          platformLabel={activePlatform === "itemmania" ? "Mania" : "Bay"}
          orders={myOrdersForListing}
          selectedCount={selectedForPlatform.length}
          qtyMin={qtySelMin}
          qtyMax={qtySelMax}
          qtyLabel={qtySelLabel}
          onQtyMinChange={setQtySelMin}
          onQtyMaxChange={setQtySelMax}
          rangeAllIds={rangeMatchIds}
          rangeCheonIds={cheonRangeIds}
          rangeMaIds={maRangeIds}
          onSelectIds={selectOrderIdsOnPlatform}
          onClear={() => selectOrderIdsOnPlatform([])}
          onRefreshOrders={() =>
            call("platform.refresh_orders", { platform: activePlatform })
          }
        />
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
                    暂无挂单 — 请先登录并点击「刷新挂单」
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

      <LogPanel logs={logs} busy={busy} onClear={() => call("logs.clear")} />
    </div>
  );
}
