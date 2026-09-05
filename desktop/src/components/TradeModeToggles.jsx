import React from "react";

/** Dry-run / 实盘互斥开关（挂单改价、自动上架共用） */
export default function TradeModeToggles({
  dryRun,
  setDryRun,
  liveTrade,
  setLiveTrade,
  dryLabel = "Dry-run",
  liveLabel = "实盘",
  liveRequiresDryOff = false,
}) {
  const liveChecked = liveRequiresDryOff ? liveTrade && !dryRun : liveTrade;

  return (
    <>
      <label className="al-check">
        <input
          type="checkbox"
          checked={dryRun}
          onChange={(e) => {
            const on = e.target.checked;
            setDryRun(on);
            if (on) setLiveTrade(false);
          }}
        />
        {dryLabel}
      </label>
      <label className="al-check">
        <input
          type="checkbox"
          checked={liveChecked}
          onChange={(e) => {
            const on = e.target.checked;
            setLiveTrade(on);
            if (on) setDryRun(false);
          }}
        />
        {liveLabel}
      </label>
    </>
  );
}
