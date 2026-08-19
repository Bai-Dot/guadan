export function parseRate(v) {
  const n = Number(v);
  return Number.isFinite(n) && n > 0 ? n : 0;
}

/** Itembay / Mania 到手系数（扣费后） */
export const KR_NET_FACTOR = 0.912;
/** 基纳：韩站千万 → DD373 万（Bay / Mania 同口径） */
export const KINAH_WAN_PER_CHEONMAN = 1000;

/**
 * 韩币单价 → 人民币可比单价（与 DD373 同口径）
 * 基纳：韩币/千万 × 汇率 × 0.912 / 1000 = 元/万（Bay / Mania）
 * sol 钻石：韩币/钻 × 汇率 × 0.912 = 元/钻
 */
export function krToCny(krUnit, rate, label = "", platform = "") {
  if (!krUnit || !rate) return null;
  let cny = krUnit * rate * KR_NET_FACTOR;
  const isSol = (label || "").toLowerCase() === "sol";
  if (!isSol) {
    cny /= KINAH_WAN_PER_CHEONMAN;
  }
  return cny;
}
