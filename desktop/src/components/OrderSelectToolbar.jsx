import React from "react";
import { isParticipatingOrder, selectOrderIds } from "../lib/orders";
import QtyRangeSelect from "./QtyRangeSelect";

/** 自动挂单：勾选工具栏 + 数量区间 */
export default function OrderSelectToolbar({
  busy,
  platformLabel,
  orders,
  selectedCount,
  qtyMin,
  qtyMax,
  qtyLabel,
  onQtyMinChange,
  onQtyMaxChange,
  rangeAllIds,
  rangeCheonIds,
  rangeMaIds,
  onSelectIds,
  onClear,
  onRefreshOrders,
}) {
  const participating = orders.filter(isParticipatingOrder).length;

  const btn = (label, ids, title, disabledExtra = false) => (
    <button
      className="al-btn al-btn-light al-btn-xs"
      disabled={busy || disabledExtra || ids.length === 0}
      onClick={() => onSelectIds(ids)}
      title={title}
    >
      {label}
      {ids.length > 0 ? ` (${ids.length})` : ""}
    </button>
  );

  return (
    <>
      <div className="al-box-title al-list-head">
        <span>
          <span className="al-ico al-ico-pin" /> 选择挂单 · {platformLabel}
        </span>
        <span className="al-count">
          已选 {selectedCount} / {participating}
        </span>
        <div className="al-actions">
          {btn(
            "全选",
            selectOrderIds(orders, () => true),
            "勾选全部可参与改价的挂单",
            participating === 0
          )}
          {btn(
            "按区间选·天",
            rangeCheonIds,
            `勾选天族且数量为 ${qtyLabel} 的挂单`
          )}
          {btn(
            "按区间选·魔",
            rangeMaIds,
            `勾选魔族且数量为 ${qtyLabel} 的挂单`
          )}
          <button
            className="al-btn al-btn-light al-btn-xs"
            disabled={busy || selectedCount === 0}
            onClick={onClear}
          >
            清空
          </button>
          <button
            className="al-btn al-btn-light al-btn-xs"
            disabled={busy}
            onClick={onRefreshOrders}
          >
            刷新挂单
          </button>
        </div>
      </div>
      <div className="al-row al-qty-sel-row">
        <span className="al-label">数量区间:</span>
        <QtyRangeSelect
          min={qtyMin}
          max={qtyMax}
          onMinChange={onQtyMinChange}
          onMaxChange={onQtyMaxChange}
          minTitle="区间下限"
          maxTitle="区间上限"
          hint={qtyLabel}
        />
        {btn(
          "按区间选",
          rangeAllIds,
          `勾选数量为 ${qtyLabel} 的挂单（含已手动改数量）`
        )}
      </div>
    </>
  );
}
