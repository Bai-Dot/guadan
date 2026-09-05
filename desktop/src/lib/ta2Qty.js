/** 塔2 挂单计算上限；与 engine TA2_CUM_QTY_* 一致 */
export const TA2_CUM_QTY_MAX_OPTIONS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18];
export const TA2_CUM_QTY_MIN_YI = 3;
export const TA2_CUM_QTY_MAX_DEFAULT = 5;
/** 假单过滤默认阈值（100만당）；0=不过滤 */
export const TA2_KR_MIN_UNIT_100MAN_DEFAULT = 400;

export function normalizeCumQtyMax(raw) {
  const n = Number(raw);
  return TA2_CUM_QTY_MAX_OPTIONS.includes(n) ? n : TA2_CUM_QTY_MAX_DEFAULT;
}

export function normalizeKrMinUnit(raw, emptyAs = TA2_KR_MIN_UNIT_100MAN_DEFAULT) {
  if (raw === "" || raw == null) return String(emptyAs);
  const n = Number(raw);
  if (!Number.isFinite(n) || n < 0) {
    return String(emptyAs);
  }
  return String(Math.floor(n));
}

/** 比价第几：空=未填（无默认）；非法也清空 */
export function normalizeKrCompareRank(raw) {
  if (raw === "" || raw == null) return "";
  const n = Number(raw);
  if (!Number.isFinite(n) || n < 1) return "";
  return String(Math.floor(n));
}

export function ta2CumQtyBand(maxYi = TA2_CUM_QTY_MAX_DEFAULT) {
  return `${normalizeCumQtyMax(maxYi)}~${TA2_CUM_QTY_MIN_YI}亿`;
}
