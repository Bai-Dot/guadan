export function qtyRank(text) {
  const t = String(text || "").replace(/,/g, "").trim();
  let m = t.match(/([\d.]+)\s*억/);
  if (m) return Number(m[1]) * 1e8;
  m = t.match(/([\d.]+)\s*만/);
  if (m) return Number(m[1]) * 1e4;
  const n = Number(t.replace(/[^\d.]/g, ""));
  return Number.isFinite(n) ? n : 0;
}

export function formatQtyRange(minQ, maxQ) {
  const a = (minQ || "").trim();
  const b = (maxQ || "").trim();
  if (!a) return b || "1억";
  if (!b || a === b) return a;
  return `${a}~${b}`;
}

/** 解析 ``1억~5억`` / 单值数量为 (minAbs, maxAbs) */
export function qtyAbsPair(text) {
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

export function orderQtyMatchesRange(text, minQ, maxQ) {
  const [lo, hi] = qtyAbsPair(text);
  const wantLo = qtyRank(minQ);
  const wantHi = qtyRank(maxQ);
  if (!wantLo && !wantHi) return false;
  return lo === wantLo && hi === wantHi;
}
