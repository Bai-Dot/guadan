export const FX_SAVE_MS = 400;

/** 防抖写入引擎 settings（Itembay / Itemmania 汇率） */
export function scheduleFxRateSave(clientRef, timerRef, rates) {
  if (timerRef?.current) clearTimeout(timerRef.current);
  const snapshot = { ...rates };
  timerRef.current = setTimeout(() => {
    clientRef.current
      ?.send("settings.update", {
        fx_rate_itembay: String(snapshot.itembay ?? ""),
        fx_rate_itemmania: String(snapshot.itemmania ?? ""),
      })
      .catch(() => {});
  }, FX_SAVE_MS);
}

export function patchFxRates(setFxRates, clientRef, timerRef, key, value) {
  setFxRates((prev) => {
    const next = { ...prev, [key]: value };
    scheduleFxRateSave(clientRef, timerRef, next);
    return next;
  });
}
