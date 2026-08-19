import React from "react";
import { GAME_PRESETS } from "./constants/presets";
import { useEngine } from "./hooks/useEngine";
import MarketPage from "./components/MarketPage";
import ListingPage from "./components/ListingPage";
import AutoListPage from "./components/AutoListPage";

export default function App() {
  const ctx = useEngine();
  const {
    tab,
    setTab,
    connected,
    setActivePlatform,
    setActiveJobId,
    setMonitorUrl,
  } = ctx;

  return (
    <div className="app">
      <header className="app-nav">
        <div className="brand">挂单助手</div>
        <nav className="tabs">
          <button
            className={tab === "market" ? "active" : ""}
            onClick={() => setTab("market")}
          >
            市场行情
          </button>
          <button
            className={tab === "listing" ? "active" : ""}
            onClick={() => setTab("listing")}
          >
            自动挂单
          </button>
          <button
            className={tab === "auto_list" ? "active" : ""}
            onClick={() => {
              setTab("auto_list");
              setActivePlatform("itemmania");
              const first = GAME_PRESETS.itemmania?.[0];
              if (first) {
                setActiveJobId(first.id);
                setMonitorUrl(first.url);
              }
            }}
          >
            自动上架
          </button>
        </nav>
        <div className="nav-status">
          <span className="badge">
            <span className={`dot ${connected ? "on" : ""}`} />
            {connected ? "引擎已连接" : "引擎连接中…"}
          </span>
        </div>
      </header>

      {tab === "market" ? (
        <MarketPage {...ctx} />
      ) : tab === "listing" ? (
        <ListingPage {...ctx} />
      ) : (
        <AutoListPage {...ctx} />
      )}
            </div>
  );
}
