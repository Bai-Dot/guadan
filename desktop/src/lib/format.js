import { GAME_PRESETS } from "../constants/presets";

export function fmt(n) {
  if (n == null || n === "") return "-";
  const x = Number(n);
  if (Number.isNaN(x)) return String(n);
  return x.toLocaleString("ko-KR");
}

export function fmtUnit(row, platform) {
  if (platform === "dd373") {
    const isDia =
      (row.item_type || "").includes("钻石") ||
      (row.title || "").includes("钻石") ||
      (row.raw?.game_label || "") === "sol";
    const unit = isDia ? "钻石" : "万";
    const u = row.raw?.unit_per_wan;
    if (u) return `${u}元/${unit}`;
    const r = row.raw?.ratio_per_yuan;
    if (r) return `1元=${r}${unit}`;
    if (row.title && row.title.includes("=")) return row.title.split("=")[1] || "-";
  }
  return fmt(row.unit_price);
}

export function presetLabel(platform, jobId, fallback) {
  return (
    GAME_PRESETS[platform]?.find((g) => g.id === jobId)?.label ||
    fallback ||
    jobId
  );
}

export function listingServer(row, fallback) {
  return (
    row.server ||
    row.raw?.server ||
    row.item_type ||
    fallback ||
    "-"
  );
}
