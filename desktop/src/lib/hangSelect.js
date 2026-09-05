import { orderKey, selectOrderIds } from "./orders";
import { orderQtyMatchesRange } from "./qty";

/** 挂单数量是否落在区间（含手动改数量输入） */
export function orderQtyInRange(
  order,
  { platform, min, max, getQtyInput }
) {
  const id = orderKey(order);
  const edited = id ? getQtyInput(platform, id) : "";
  const text = String(edited || order.quantity || "").trim();
  return orderQtyMatchesRange(text, min, max);
}

/** 按数量区间勾选挂单 id；``extraPred`` 可筛天/魔族等 */
export function selectIdsByQtyRange(
  orders,
  { platform, min, max, getQtyInput },
  extraPred = () => true
) {
  return selectOrderIds(
    orders,
    (o) => extraPred(o) && orderQtyInRange(o, { platform, min, max, getQtyInput })
  );
}
