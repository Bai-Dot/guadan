import React, { useMemo } from "react";
import {
  TA2_CUM_QTY_MAX_DEFAULT,
  ta2CumQtyBand,
} from "../lib/ta2Qty";
import { fmt } from "../lib/format";
import { krToCny, parseRate } from "../lib/compare";

export default function ComparePanel({

  compare,
  label,
  platform,
  rates,
  onRateChange,
  cumQtyMax = TA2_CUM_QTY_MAX_DEFAULT,
}) {
  const plat = platform || compare?.platform || "itembay";
  const rateKey = plat === "itemmania" ? "itemmania" : "itembay";
  const rate = parseRate(rates?.[rateKey]);
  const rateLabel = plat === "itemmania" ? "Mania" : "Bay";
  const gameLabel = label || compare?.label || "";
  const isSol = gameLabel.toLowerCase() === "sol";
  const unitHint = isSol
    ? "韩币/钻 × 汇率 × 0.912 = 元/钻"
    : "韩币/千万 × 汇率 × 0.912 ÷ 1000 = 元/万";
  const sellRank = compare?.sell_rank || 1;
  const sellRankLabel =
    compare?.buy_mode === "cum_qty"
      ? sellRank > 1
        ? `参考第${sellRank}价`
        : "参考最低"
      : sellRank > 1
        ? `第${sellRank}价`
        : "最低";
  const buyRank = compare?.buy_rank || 1;
  const buyRankLabel =
    compare?.buy_mode === "cum_qty"
      ? `累计>${compare?.buy_cum_qty_band || ta2CumQtyBand(cumQtyMax)}末价`
      : buyRank > 1
        ? `第${buyRank}价`
        : "最低";

  const higherRows = useMemo(() => {
    if (!compare?.rows?.length || !rate) return [];
    const out = [];
    for (const row of compare.rows) {
      const dd = Number(row.unit);
      const marketCny = krToCny(row.platform_unit, rate, gameLabel, plat);
      // 行情(换算后) 高于 DD373
      if (!dd || !marketCny || marketCny <= dd) continue;
      const diffPct = ((marketCny - dd) / dd) * 100;
      out.push({
        ...row,
        market_cny: marketCny,
        diff_pct: Math.round(diffPct * 10) / 10,
      });
    }
    out.sort((a, b) => b.diff_pct - a.diff_pct);
    return out;
  }, [compare, rate, gameLabel, plat]);

  const minMarketCny = useMemo(() => {
    if (!compare?.sell_price || !rate) return null;
    return krToCny(compare.sell_price, rate, gameLabel, plat);
  }, [compare, rate, gameLabel, plat]);

  return (
    <div className={`compare-panel compare-side ${compare ? "" : "empty"}`}>
      <div className="compare-title">DD373 比价 · {label || "同游戏"}</div>
      <div className="compare-rates">
        <label className="compare-rate-field">
          <span>Bay 汇率</span>
          <input
            type="number"
            step="any"
            min="0"
            placeholder="韩币×汇率=人民币"
            value={rates?.itembay ?? ""}
            onChange={(e) => onRateChange?.("itembay", e.target.value)}
          />
        </label>
        <label className="compare-rate-field">
          <span>Mania 汇率</span>
          <input
            type="number"
            step="any"
            min="0"
            placeholder="韩币×汇率=人民币"
            value={rates?.itemmania ?? ""}
            onChange={(e) => onRateChange?.("itemmania", e.target.value)}
          />
        </label>
      </div>
      <div className="compare-rate-hint">
        当前用 {rateLabel}：{unitHint}，列出行情高于 DD373 的条目
      </div>
      {!compare ? (
        <div className="compare-empty">
          刷新 Itembay / Mania 市场后，自动与 DD373（{label || "同游戏"}）对比
        </div>
      ) : (
        <>
          <div className="compare-summary-line">
            行情{sellRankLabel}{" "}
            <b>{fmt(compare.sell_price)}원</b>
            {compare.min_qty ? (
              <span className="al-hint-inline">（≥5000万）</span>
            ) : null}
            {minMarketCny != null ? (
              <>
                {" → "}
                <b>{minMarketCny.toFixed(4)} 元</b>
              </>
            ) : null}
            {" · DD373 "}
            {buyRankLabel}{" "}
            <b>{compare.buy_price != null ? compare.buy_price : "-"}</b>
            {compare.min_qty ? (
              <span className="al-hint-inline">（≥5000万）</span>
            ) : null}
            {" · 行情高于 DD373 "}
            <b className="profit-up">{higherRows.length}</b> 条
          </div>
          <div className="compare-table-scroll">
            <table className="compare-table">
              <thead>
                <tr>
                  <th>区服</th>
                  <th>DD373单价</th>
                  <th>行情(元)</th>
                  <th>高出%</th>
                  <th>数量</th>
                  <th>卖家</th>
                </tr>
              </thead>
              <tbody>
                {higherRows.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="al-empty">
                      {!rate
                        ? "请先填写当前平台汇率"
                        : "暂无行情高于 DD373 的数据"}
                    </td>
                  </tr>
                ) : (
                  higherRows.map((row, i) => (
                    <tr key={row.order_id || `${row.server_key}-${i}`}>
                      <td title={row.server}>
                        {row.server_key || row.server || "-"}
                      </td>
                      <td className="mono">
                        {row.unit_display ?? row.unit}
                      </td>
                      <td>{row.market_cny?.toFixed(4)}</td>
                      <td className="profit-up">+{row.diff_pct}%</td>
                      <td>{row.quantity || "-"}</td>
                      <td title={row.seller}>{row.seller || "-"}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
          <div className="compare-foot">
            韩站 {plat} vs DD373 同游戏同区服
            {compare.best_server ? `（${compare.best_server}）` : ""}
            {compare.match_mode === "server"
              ? ` · 对齐${(compare.matched_servers || []).length}服`
              : " · 全区兜底"}
            {compare.buy_ratio != null ? ` · 1元=${compare.buy_ratio}万` : ""}
            {compare.region ? ` · ${compare.region}` : " · 韩服"}
          </div>
        </>
      )}
    </div>
  );
}
