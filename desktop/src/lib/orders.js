export function orderKey(o) {
  return String(o?.order_id || o?.raw?.order_no || "").trim();
}

export function orderStage(o) {
  return String(o?.raw?.stage || "").trim();
}

export function isOrderHidden(o) {
  if (o?.raw?.hidden) return true;
  const st = String(o?.status || "");
  return st.includes("숨김상태") || st.startsWith("숨김해제");
}

export function isParticipatingOrder(o) {
  const st = orderStage(o);
  if (st === "결제대기" || st === "판매진행") return false;
  return (
    !st ||
    st === "판매등록" ||
    String(o?.status || "").startsWith("판매등록") ||
    isOrderHidden(o)
  );
}
export function stageLabel(o) {
  if (isOrderHidden(o)) return "已隐藏";
  const st = orderStage(o);
  if (st === "결제대기") return "等待支付";
  if (st === "판매진행") return "正在销售";
  if (st === "판매등록") return "挂售中";
  return st || o?.status || "-";
}
