import React from "react";
import { QTY_PRESETS } from "../constants/presets";
import { qtyRank } from "../lib/qty";

/** 韩文数量区间双下拉（自动挂单筛选 / 自动上架数量） */
export default function QtyRangeSelect({
  min,
  max,
  onMinChange,
  onMaxChange,
  minTitle = "区间下限",
  maxTitle = "区间上限",
  hint,
}) {
  const handleMin = (e) => {
    const v = e.target.value;
    onMinChange(v);
    if (qtyRank(v) > qtyRank(max)) onMaxChange(v);
  };

  const handleMax = (e) => {
    const v = e.target.value;
    onMaxChange(v);
    if (qtyRank(v) < qtyRank(min)) onMinChange(v);
  };

  return (
    <>
      <select
        className="al-input al-input-sm"
        value={min}
        onChange={handleMin}
        title={minTitle}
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
        value={max}
        onChange={handleMax}
        title={maxTitle}
      >
        {QTY_PRESETS.map((q) => (
          <option key={`max-${q}`} value={q}>
            {q}
          </option>
        ))}
      </select>
      {hint ? <span className="al-hint-inline">{hint}</span> : null}
    </>
  );
}
