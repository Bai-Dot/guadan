import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { EngineClient } from "../lib/engineClient";
import { GAME_PRESETS, serversForLabel } from "../constants/presets";
import {
  TA2_CUM_QTY_MAX_DEFAULT,
  TA2_KR_MIN_UNIT_100MAN_DEFAULT,
  normalizeCumQtyMax,
  normalizeKrMinUnit,
  normalizeKrCompareRank,
} from "../lib/ta2Qty";
import { formatQtyRange } from "../lib/qty";
import { fmt, fmtUnit, presetLabel } from "../lib/format";

export function useEngine() {
  const clientRef = useRef(null);
  const activeJobIdRef = useRef("itembay-poe1");
  const [tab, setTab] = useState("market"); // market | listing | auto_list
  const [connected, setConnected] = useState(false);
  const [busy, setBusy] = useState(false);
  const [logs, setLogs] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [settings, setSettings] = useState({});
  const [accounts, setAccounts] = useState({
    itembay: {},
    itemmania: {},
    dd373: {},
  });
  const [platformStatus, setPlatformStatus] = useState({
    itembay: {},
    itemmania: {},
    dd373: {},
  });
  const [orders, setOrders] = useState({
    itembay: [],
    itemmania: [],
    dd373: [],
  });
  const [activePlatform, setActivePlatform] = useState("itembay");
  const [activeJobId, setActiveJobId] = useState("itembay-poe1");
  activeJobIdRef.current = activeJobId;
  const [listings, setListings] = useState([]);
  const [summary, setSummary] = useState({});
  const [decision, setDecision] = useState(null);
  const [monitorUrl, setMonitorUrl] = useState(
    "https://www.itembay.com/item/sell/game-3603"
  );
  const [priceFloor, setPriceFloor] = useState("");
  const [priceCeiling, setPriceCeiling] = useState("");
  const [filterSellers, setFilterSellers] = useState("");
  const [excludeTitles, setExcludeTitles] = useState("");
  const [myName, setMyName] = useState("");
  const [dryRun, setDryRun] = useState(false);
  const [liveTrade, setLiveTrade] = useState(false);
  const startLockRef = useRef(false);
  const [compare, setCompare] = useState(null);
  const [markets, setMarkets] = useState({});
  const [fxRates, setFxRates] = useState({ itembay: "", itemmania: "" });
  const fxSaveTimer = useRef(null);
  const [selectedOrders, setSelectedOrders] = useState({
    itembay: [],
    itemmania: [],
  });
  const orderSelectTimer = useRef(null);
  /** 勾选只在首次连上时从引擎灌入；之后不跟另一窗口的广播互相冲掉 */
  const selectionHydratedRef = useRef(false);
  const selectedOrdersRef = useRef(selectedOrders);
  selectedOrdersRef.current = selectedOrders;

  // Itemmania 自动上架
  const [listServers, setListServers] = useState([]);
  const [listQuotes, setListQuotes] = useState([]);
  const [listQtyMin, setListQtyMin] = useState("1억");
  const [listQtyMax, setListQtyMax] = useState("10억");
  const [listTitle, setListTitle] = useState("");
  const [listDesc, setListDesc] = useState("");
  const [listTradeUnit, setListTradeUnit] = useState(1000); // 100 | 1000（万당）
  const [listChar, setListChar] = useState("");
  const [listMsg, setListMsg] = useState("");
  const [cumQtyMax, setCumQtyMax] = useState(TA2_CUM_QTY_MAX_DEFAULT);
  const [krMinUnit, setKrMinUnit] = useState(
    String(TA2_KR_MIN_UNIT_100MAN_DEFAULT)
  );
  const [krCompareRank, setKrCompareRank] = useState("");
  const [autoListRunning, setAutoListRunning] = useState(false);
  const [autoListResumeServers, setAutoListResumeServers] = useState([]);
  const [orderUnitPrices, setOrderUnitPrices] = useState({
    itembay: {},
    itemmania: {},
  });
  const [orderQuantities, setOrderQuantities] = useState({
    itembay: {},
    itemmania: {},
  });

  const setOrderUnitPrice = (platform, orderId, value) => {
    if (!orderId) return;
    setOrderUnitPrices((prev) => ({
      ...prev,
      [platform]: { ...prev[platform], [orderId]: value },
    }));
  };

  const getOrderUnitPriceInput = (platform, orderId) => {
    const v = orderUnitPrices[platform]?.[orderId];
    return v !== undefined ? v : "";
  };

  const setOrderQuantity = (platform, orderId, value) => {
    if (!orderId) return;
    setOrderQuantities((prev) => ({
      ...prev,
      [platform]: { ...prev[platform], [orderId]: value },
    }));
  };

  const getOrderQuantityInput = (platform, orderId) => {
    const v = orderQuantities[platform]?.[orderId];
    return v !== undefined ? v : "";
  };

  const buildHangUnitPrices = useCallback(
    (platform, orderIds) => {
      const prices = orderUnitPrices[platform] || {};
      const idSet = new Set((orderIds || []).map((x) => String(x).trim()));
      const out = {};
      for (const [id, raw] of Object.entries(prices)) {
        if (idSet.size && !idSet.has(String(id).trim())) continue;
        const text = String(raw ?? "")
          .trim()
          .replace(/,/g, "")
          .replace(/，/g, "");
        if (!text) continue;
        const n = Number(text);
        if (Number.isFinite(n) && n > 0) out[String(id).trim()] = Math.round(n);
      }
      return out;
    },
    [orderUnitPrices]
  );

  const buildHangQuantities = useCallback(
    (platform, orderIds) => {
      const qtys = orderQuantities[platform] || {};
      const idSet = new Set((orderIds || []).map((x) => String(x).trim()));
      const out = {};
      for (const [id, raw] of Object.entries(qtys)) {
        if (idSet.size && !idSet.has(String(id).trim())) continue;
        const text = String(raw ?? "").trim();
        if (!text) continue;
        out[String(id).trim()] = text;
      }
      return out;
    },
    [orderQuantities]
  );

  const listQty = useMemo(
    () => formatQtyRange(listQtyMin, listQtyMax),
    [listQtyMin, listQtyMax]
  );

  const activeJob = useMemo(
    () => jobs.find((j) => j.id === activeJobId) || null,
    [jobs, activeJobId]
  );

  const serverLabel = useMemo(() => {
    return presetLabel(activePlatform, activeJobId, activeJob?.label);
  }, [activePlatform, activeJobId, activeJob]);

  const listServerOptions = useMemo(
    () => serversForLabel(serverLabel || "塔2"),
    [serverLabel]
  );

  useEffect(() => {
    setListServers((prev) => {
      const next = prev.filter((s) => listServerOptions.includes(s));
      return next.length === prev.length ? prev : next;
    });
    setListQuotes([]);
  }, [listServerOptions]);

  const toggleListServer = (name) => {
    setListServers((prev) =>
      prev.includes(name) ? prev.filter((s) => s !== name) : [...prev, name]
    );
    setListQuotes([]);
  };

  const selectListServers = (names) => {
    setListServers(names);
    setListQuotes([]);
  };

  const lowestPriceLabel = useMemo(() => {
    if (activePlatform !== "dd373") return fmt(summary.sell_price);
    if (!listings.length) return "-";
    const sorted = [...listings].sort((a, b) => {
      const ua =
        parseFloat(a.raw?.unit_per_wan) ||
        (a.unit_price ? a.unit_price / 10000 : Infinity);
      const ub =
        parseFloat(b.raw?.unit_per_wan) ||
        (b.unit_price ? b.unit_price / 10000 : Infinity);
      return ua - ub;
    });
    return fmtUnit(sorted[0], "dd373");
  }, [activePlatform, summary.sell_price, listings]);

  const applyState = useCallback((state) => {
    if (!state) return;
    if (state.jobs) setJobs(state.jobs);
    if (state.settings) {
      setSettings(state.settings);
      setLiveTrade(state.settings.live_trade_enabled === "1");
      setFxRates((prev) => ({
        itembay:
          state.settings.fx_rate_itembay != null
            ? state.settings.fx_rate_itembay
            : prev.itembay,
        itemmania:
          state.settings.fx_rate_itemmania != null
            ? state.settings.fx_rate_itemmania
            : prev.itemmania,
      }));
      {
        setCumQtyMax(normalizeCumQtyMax(state.settings.ta2_cum_qty_max));
        if (state.settings.ta2_kr_min_unit_100man != null) {
          setKrMinUnit(normalizeKrMinUnit(state.settings.ta2_kr_min_unit_100man));
        }
        if (state.settings.ta2_kr_compare_rank != null) {
          setKrCompareRank(
            normalizeKrCompareRank(state.settings.ta2_kr_compare_rank)
          );
        } else {
          setKrCompareRank("");
        }
        const loadHangMap = (raw) => {
          if (!raw) return {};
          try {
            const v = JSON.parse(raw);
            return v && typeof v === "object" && !Array.isArray(v) ? v : {};
          } catch {
            return {};
          }
        };
        const upBay = loadHangMap(state.settings.hang_unit_prices_itembay);
        const upMania = loadHangMap(state.settings.hang_unit_prices_itemmania);
        const qBay = loadHangMap(state.settings.hang_quantities_itembay);
        const qMania = loadHangMap(state.settings.hang_quantities_itemmania);
        if (Object.keys(upBay).length || Object.keys(upMania).length) {
          setOrderUnitPrices((prev) => ({
            itembay: { ...upBay, ...prev.itembay },
            itemmania: { ...upMania, ...prev.itemmania },
          }));
        }
        if (Object.keys(qBay).length || Object.keys(qMania).length) {
          setOrderQuantities((prev) => ({
            itembay: { ...qBay, ...prev.itembay },
            itemmania: { ...qMania, ...prev.itemmania },
          }));
        }
      }
      const parseIds = (raw) => {
        if (!raw) return [];
        try {
          const v = JSON.parse(raw);
          return Array.isArray(v) ? v.map(String) : [];
        } catch {
          return String(raw)
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean);
        }
      };
      if (!selectionHydratedRef.current) {
        selectionHydratedRef.current = true;
        setSelectedOrders((prev) => ({
          itembay: parseIds(
            state.settings.selected_orders_itembay ??
              JSON.stringify(prev.itembay)
          ),
          itemmania: parseIds(
            state.settings.selected_orders_itemmania ??
              JSON.stringify(prev.itemmania)
          ),
        }));
      }
    }
    if (state.logs) setLogs(state.logs);
    if (state.accounts) setAccounts(state.accounts);
    if (state.platform_status) setPlatformStatus(state.platform_status);
    if (state.orders) setOrders(state.orders);
    if (state.markets) {
      setMarkets(state.markets);
      const m = state.markets[activeJobIdRef.current];
      if (m) {
        setListings(m.listings || []);
        setSummary(m.summary || {});
        setDecision(m.decision || null);
      }
    }
  }, []);

  // When switching game chip, show that job's cached market (or empty)
  useEffect(() => {
    const m = markets[activeJobId];
    if (m) {
      setListings(m.listings || []);
      setSummary(m.summary || {});
      setDecision(m.decision || null);
    } else {
      setListings([]);
      setSummary({});
      setDecision(null);
    }
  }, [activeJobId]); // eslint-disable-line react-hooks/exhaustive-deps — markets read on switch only

  useEffect(() => {
    let cancelled = false;
    let client = null;
    let off = null;

    (async () => {
      let port = 8765;
      try {
        if (typeof window !== "undefined" && window.guadan?.getEnginePort) {
          const p = await window.guadan.getEnginePort();
          if (p) port = Number(p) || 8765;
        }
      } catch (_) {
        /* browser preview fallback */
      }
      if (cancelled) return;

      client = new EngineClient(`ws://127.0.0.1:${port}`);
      clientRef.current = client;
      off = client.onEvent((msg) => {
        if (msg.action === "connected") setConnected(true);
        if (msg.action === "disconnected") setConnected(false);
        if (msg.action === "state") applyState(msg.payload);
        if (msg.action === "log") {
          setLogs((prev) => {
            const entry = msg.payload;
            if (
              entry?.id != null &&
              prev.some((x) => x.id != null && x.id === entry.id)
            ) {
              return prev;
            }
            const last = prev[prev.length - 1];
            if (
              last &&
              last.time === entry?.time &&
              last.platform === entry?.platform &&
              last.message === entry?.message &&
              last.success === entry?.success
            ) {
              return prev;
            }
            return [...prev.slice(-400), entry];
          });
        }
        if (msg.action === "market.updated") {
          setMarkets((prev) => ({
            ...prev,
            [msg.payload.job_id]: msg.payload,
          }));
          if (msg.payload.job_id === activeJobIdRef.current) {
            setListings(msg.payload.listings || []);
            setSummary(msg.payload.summary || {});
            setDecision(msg.payload.decision || null);
          }
        }
        if (msg.action === "compare.updated") {
          if (
            msg.payload.source_job_id &&
            msg.payload.source_job_id !== activeJobIdRef.current
          ) {
            return;
          }
          setCompare(msg.payload.compare || null);
          if (msg.payload.dd373_job_id) {
            setMarkets((prev) => ({
              ...prev,
              [msg.payload.dd373_job_id]: {
                ...(prev[msg.payload.dd373_job_id] || {}),
                platform: "dd373",
                job_id: msg.payload.dd373_job_id,
                listings: msg.payload.dd373_listings || [],
              },
            }));
          }
        }
        if (msg.action === "orders.updated") {
          setOrders((prev) => ({
            ...prev,
            [msg.payload.platform]: msg.payload.orders || [],
          }));
          if (msg.payload.user || msg.payload.balance) {
            setAccounts((prev) => ({
              ...prev,
              [msg.payload.platform]: {
                ...prev[msg.payload.platform],
                username:
                  msg.payload.user || prev[msg.payload.platform]?.username,
                balance:
                  msg.payload.balance || prev[msg.payload.platform]?.balance,
              },
            }));
            if (msg.payload.user) {
              setMyName((prev) => prev || msg.payload.user);
            }
          }
        }
        if (msg.action === "status.updated") {
          setPlatformStatus((prev) => ({
            ...prev,
            [msg.payload.platform]: {
              ...prev[msg.payload.platform],
              ...msg.payload,
            },
          }));
        }
        if (msg.action === "pricing.decision") {
          if (
            !msg.payload.job_id ||
            msg.payload.job_id === activeJobIdRef.current
          ) {
            setDecision(msg.payload);
          }
        }
      });
      client.connect();
    })();

    return () => {
      cancelled = true;
      if (off) off();
      if (client) {
        client.disconnect();
        if (clientRef.current === client) clientRef.current = null;
      }
    };
  }, [applyState]);

  useEffect(() => {
    if (!activeJob) return;
    setMonitorUrl(activeJob.url || "");
    setPriceFloor(activeJob.price_floor ?? "");
    setPriceCeiling(activeJob.price_ceiling ?? "");
    setFilterSellers(activeJob.filter_sellers || "");
    setExcludeTitles(activeJob.exclude_titles || "");
    setMyName(activeJob.my_name || "");
    setDryRun(!!activeJob.dry_run);
    setLiveTrade(!!activeJob.live_trade);
    setActivePlatform(activeJob.platform);
  }, [activeJob]);

  const call = async (action, payload) => {
    setBusy(true);
    try {
      return await clientRef.current.send(action, payload);
    } finally {
      setBusy(false);
    }
  };

  const buildJobPayload = (overrides = {}) => ({
    id: activeJobId,
    platform: activePlatform,
    label: presetLabel(activePlatform, activeJobId, activeJob?.label || activeJobId),
    url: monitorUrl,
    price_floor: priceFloor === "" ? null : Number(priceFloor),
    price_ceiling: priceCeiling === "" ? null : Number(priceCeiling),
    filter_sellers: filterSellers,
    exclude_titles: excludeTitles,
    my_name: myName,
    interval_sec: Number(settings.default_interval_sec || 60),
    undercut: Number(settings.default_undercut || 0),
    dry_run: dryRun,
    live_trade: liveTrade,
    ...overrides,
  });

  const selectGame = async (platform, preset) => {
    setActivePlatform(platform);
    setActiveJobId(preset.id);
    setMonitorUrl(preset.url);
    const cached = markets[preset.id];
    if (cached) {
      setListings(cached.listings || []);
      setSummary(cached.summary || {});
      setDecision(cached.decision || null);
    } else {
      setListings([]);
      setSummary({});
      setDecision(null);
    }
    setCompare(null);
    await call("monitor.update", {
      id: preset.id,
      platform,
      label: preset.label,
      url: preset.url,
      price_floor: priceFloor === "" ? null : Number(priceFloor),
      price_ceiling: priceCeiling === "" ? null : Number(priceCeiling),
      filter_sellers: filterSellers,
      exclude_titles: excludeTitles,
      my_name: myName,
      interval_sec: 60,
      undercut: 0,
      dry_run: dryRun,
      live_trade: liveTrade,
      enabled: false,
    });
  };

  const startMonitor = async () => {
    if (startLockRef.current) return;
    startLockRef.current = true;
    try {
      // 开实盘时强制关闭 Dry-run，避免只算价不改单
      const live = !!liveTrade;
      const dry = live ? false : !!dryRun;
      if (live && dryRun) setDryRun(false);
      await call("settings.update", {
        live_trade_enabled: live ? "1" : "0",
        dry_run_enabled: dry ? "1" : "0",
      });
      if (tab === "listing") {
        const ids = selectedOrdersRef.current[activePlatform] || [];
        const prices = buildHangUnitPrices(activePlatform, ids);
        const qtys = buildHangQuantities(activePlatform, ids);
        await call("settings.update", {
          live_trade_enabled: live ? "1" : "0",
          dry_run_enabled: dry ? "1" : "0",
          [`hang_unit_prices_${activePlatform}`]: JSON.stringify(prices),
          [`hang_quantities_${activePlatform}`]: JSON.stringify(qtys),
        });
        await call("monitor.start", {
          mode: "hang",
          platform: activePlatform,
          live_trade: live,
          dry_run: dry,
          unit_prices: prices,
          quantities: qtys,
        });
        return;
      }
      await call("monitor.start", {
        job: buildJobPayload({ enabled: true, dry_run: dry, live_trade: live }),
      });
    } finally {
      setTimeout(() => {
        startLockRef.current = false;
      }, 1500);
    }
  };

  const stopMonitor = async () => {
    if (tab === "listing") {
      await call("monitor.stop", { mode: "hang", platform: activePlatform });
      return;
    }
    await call("monitor.stop", { job_id: activeJobId });
  };

  const refreshMonitor = async () => {
    if (tab === "listing") {
      const ids = selectedOrdersRef.current[activePlatform] || [];
      const prices = buildHangUnitPrices(activePlatform, ids);
      const qtys = buildHangQuantities(activePlatform, ids);
      await call("settings.update", {
        live_trade_enabled: liveTrade ? "1" : "0",
        [`hang_unit_prices_${activePlatform}`]: JSON.stringify(prices),
        [`hang_quantities_${activePlatform}`]: JSON.stringify(qtys),
      });
      await call("monitor.refresh_hang", {
        platform: activePlatform,
        order_ids: ids,
        unit_prices: prices,
        quantities: qtys,
      });
      return;
    }
    await call("monitor.update", buildJobPayload());
    await call("monitor.refresh", { job_id: activeJobId });
  };

  const hideOrders = async () => {
    // Itemmania：逐页 tradeProcess('hideSelectAll')；已在挂单页时不重复整页跳转
    await call("platform.hide_orders", {
      platform: activePlatform,
      order_ids: null,
    });
  };

  const showOrders = async () => {
    await call("platform.show_orders", {
      platform: activePlatform,
      order_ids: null,
    });
  };

  const deleteOrders = async () => {
    if (activePlatform !== "itemmania") {
      window.alert("一键删除目前仅支持 Itemmania");
      return;
    }
    if (
      !window.confirm(
        "将删除 Itemmania 挂单页当前全部可见物品（逐页「현재 페이지 물품 삭제」），不可恢复。确定？"
      )
    ) {
      return;
    }
    await call("platform.delete_orders", {
      platform: "itemmania",
      order_ids: null,
    });
  };

  /** 一键修改：一单一单显示→算价→改价（勾选优先；自动开实盘） */
  const repriceOrders = async () => {
    setLiveTrade(true);
    setDryRun(false);
    const ids = selectedOrdersRef.current[activePlatform] || [];
    const prices = buildHangUnitPrices(activePlatform, ids);
    const qtys = buildHangQuantities(activePlatform, ids);
    await call("settings.update", {
      live_trade_enabled: "1",
      dry_run_enabled: "0",
      [`hang_unit_prices_${activePlatform}`]: JSON.stringify(prices),
      [`hang_quantities_${activePlatform}`]: JSON.stringify(qtys),
    });
    await call("monitor.refresh_hang", {
      platform: activePlatform,
      order_ids: ids,
      unit_prices: prices,
      quantities: qtys,
    });
    await call("platform.refresh_orders", { platform: activePlatform });
  };

  const runAutoList = async (serversOverride = null) => {
    if (activePlatform !== "itemmania") {
      setListMsg("自动上架目前仅支持 Itemmania");
      return;
    }
    const targets = (
      Array.isArray(serversOverride) && serversOverride.length
        ? serversOverride
        : listServers
    )
      .map((s) => String(s || "").trim())
      .filter(Boolean);
    if (!targets.length) {
      setListMsg(
        Array.isArray(serversOverride)
          ? "没有可继续的区服"
          : "请至少选择一个区服"
      );
      return;
    }
    if (autoListRunning) {
      setListMsg("上架进行中，请先点「暂停上架」或等待完成");
      return;
    }
    const tradeUnit = listTradeUnit === 100 ? 100 : 1000;
    const isContinue = Array.isArray(serversOverride) && serversOverride.length > 0;
    if (!isContinue) setAutoListResumeServers([]);
    await call("settings.update", {
      live_trade_enabled: liveTrade ? "1" : "0",
      dry_run_enabled: dryRun ? "1" : "0",
    });
    setListQuotes([]);
    setListMsg(
      (isContinue ? "继续" : "") +
        (liveTrade && !dryRun
          ? `实盘：逐服算价上架（${targets.length}）…`
          : `Dry-run：逐服算价试填（${targets.length}）…`)
    );
    setAutoListRunning(true);
    try {
      // 长任务不走 call()，避免 busy 锁死整页；pause 可并发发 auto_list.pause
      const res = await clientRef.current?.send("auto_list.run", {
        platform: "itemmania",
        label: serverLabel || "塔2",
        servers: targets,
        quantity: listQty.trim() || "1억~10억",
        unit_price: 0,
        unit_prices: {},
        trade_unit: tradeUnit,
        title: listTitle.trim(),
        character: listChar.trim(),
        description: listDesc.trim(),
        dry_run: dryRun || !liveTrade,
      });
      const toDisplay = (cheon) => {
        const n = Number(cheon);
        if (!Number.isFinite(n) || n <= 0) return null;
        return tradeUnit === 100 ? Math.round(n / 10) : Math.round(n);
      };
      const results = res?.results || [];
      setListQuotes(
        results.map((r) => ({
          server: r.server,
          unit_price: toDisplay(r.unit_price),
          total_price: r.total_price ?? null,
          how: r.ok
            ? r.how || "ok"
            : r.aborted
              ? "已暂停"
              : r.error || r.how || "失败",
          ok: !!r.ok,
        }))
      );
      const okN = results.filter((r) => r.ok).length;
      const failN = results.length - okN;
      const pauseN = results.filter((r) => r.aborted).length;
      const remaining = results
        .filter((r) => r.aborted)
        .map((r) => String(r.server || "").trim())
        .filter(Boolean);
      setAutoListResumeServers(remaining);
      if (res?.aborted) {
        setListMsg(
          `已暂停：成功 ${okN} · 未做 ${pauseN}` +
            (failN - pauseN > 0 ? ` · 失败 ${failN - pauseN}` : "") +
            ` · ${tradeUnit}만당` +
            (remaining.length ? ` · 可继续 ${remaining.length} 服` : "")
        );
      } else if (res?.ok || okN > 0) {
        setListMsg(
          (res?.dry_run ? "Dry-run 完成：" : "上架完成：") +
            `成功 ${okN} / 失败 ${failN}` +
            ` · ${tradeUnit}만당` +
            (failN
              ? " · " +
                results
                  .filter((r) => !r.ok)
                  .map((r) => `${r.server}:${r.error || "失败"}`)
                  .join("; ")
              : "")
        );
      } else {
        setListMsg(res?.error || "全部失败");
      }
    } catch (e) {
      const msg = String(e?.message || e);
      if (/暂停|aborted|cancel/i.test(msg)) {
        setListMsg("已暂停上架");
      } else {
        setListMsg(msg);
      }
    } finally {
      setAutoListRunning(false);
    }
  };

  const continueAutoList = async () => {
    if (!autoListResumeServers.length) {
      setListMsg("没有可继续的区服（请先上架并暂停，留下未完成区服）");
      return;
    }
    await runAutoList(autoListResumeServers);
  };

  const pauseAutoList = async () => {
    // 先立刻更新 UI，再通知引擎中断（不等当前区服填表结束）
    setAutoListRunning(false);
    setListMsg("正在立即暂停…");
    try {
      const res = await clientRef.current?.send("auto_list.pause", {});
      setListMsg(
        res?.message || (res?.paused ? "已立即暂停" : "当前无上架任务")
      );
    } catch (e) {
      setListMsg(String(e?.message || e));
    }
  };

  const applyFilters = async () => {
    await call("monitor.update", buildJobPayload());
  };

  const persistSelectedOrders = (next) => {
    if (orderSelectTimer.current) clearTimeout(orderSelectTimer.current);
    orderSelectTimer.current = setTimeout(() => {
      clientRef.current
        ?.send("settings.update", {
          selected_orders_itembay: JSON.stringify(next.itembay || []),
          selected_orders_itemmania: JSON.stringify(next.itemmania || []),
        })
        .catch(() => {});
    }, 300);
  };

  const toggleOrderSelected = (platform, id, checked) => {
    if (!id) return;
    setSelectedOrders((prev) => {
      const cur = new Set(prev[platform] || []);
      if (checked) cur.add(id);
      else cur.delete(id);
      const next = { ...prev, [platform]: [...cur] };
      persistSelectedOrders(next);
      return next;
    });
  };

  const myOrdersForListing = orders[activePlatform] || [];
  const selectedForPlatform = selectedOrders[activePlatform] || [];


  return {
    clientRef,
    tab,
    setTab,
    connected,
    busy,
    logs,
    jobs,
    settings,
    accounts,
    platformStatus,
    orders,
    activePlatform,
    setActivePlatform,
    activeJobId,
    setActiveJobId,
    listings,
    summary,
    decision,
    monitorUrl,
    setMonitorUrl,
    priceFloor,
    setPriceFloor,
    priceCeiling,
    setPriceCeiling,
    filterSellers,
    setFilterSellers,
    excludeTitles,
    setExcludeTitles,
    myName,
    setMyName,
    dryRun,
    setDryRun,
    liveTrade,
    setLiveTrade,
    compare,
    markets,
    fxRates,
    setFxRates,
    fxSaveTimer,
    selectedOrders,
    setSelectedOrders,
    listServers,
    setListServers,
    listQuotes,
    setListQuotes,
    listQtyMin,
    setListQtyMin,
    listQtyMax,
    setListQtyMax,
    listTitle,
    setListTitle,
    listDesc,
    setListDesc,
    listTradeUnit,
    setListTradeUnit,
    listChar,
    setListChar,
    listMsg,
    setListMsg,
    cumQtyMax,
    setCumQtyMax,
    krMinUnit,
    setKrMinUnit,
    krCompareRank,
    setKrCompareRank,
    listQty,
    activeJob,
    serverLabel,
    listServerOptions,
    lowestPriceLabel,
    call,
    buildJobPayload,
    selectGame,
    startMonitor,
    stopMonitor,
    refreshMonitor,
    applyFilters,
    hideOrders,
    showOrders,
    deleteOrders,
    repriceOrders,
    runAutoList,
    continueAutoList,
    pauseAutoList,
    autoListRunning,
    autoListResumeServers,
    toggleOrderSelected,
    selectListServers,
    toggleListServer,
    myOrdersForListing,
    selectedForPlatform,
    persistSelectedOrders,
    orderUnitPrices,
    setOrderUnitPrice,
    getOrderUnitPriceInput,
    orderQuantities,
    setOrderQuantity,
    getOrderQuantityInput,
  };
}
