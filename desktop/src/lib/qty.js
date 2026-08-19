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
