import React from "react";
import { TA2_CUM_QTY_MAX_OPTIONS } from "../lib/ta2Qty";

/** 塔2 DD373 累计取价上限 */
export default function Ta2CumQtySelect({ value, onChange, title, children }) {
  return (
    <>
      <select
        className="al-input al-input-sm"
        value={value}
        onChange={onChange}
        title={title}
      >
        {TA2_CUM_QTY_MAX_OPTIONS.map((n) => (
          <option key={n} value={n}>
            {n}亿
          </option>
        ))}
      </select>
      {children}
    </>
  );
}
