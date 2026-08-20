"""Monitor scheduler: refresh market, price decision, optional relist."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Awaitable, Callable

from adapters.base import PlatformAdapter
from adapters.dd373 import DD373_JOB_URLS
from core.compare import build_compare, dd373_job_id_for_label, pick_dd373_unit
from core.market_align import align_market_to_orders, raw_servers_from_orders
from core.pricing import (
    decide_price,
    hang_unit_from_order,
    is_unit_price_order,
    market_summary,
    parse_ta2_cum_qty_max,
    parse_ta2_kr_compare_rank,
    parse_ta2_kr_min_unit_100man,
    ta2_cum_qty_band_for,
    ta2_kr_ref_unit,
    ta2_needs_kr_compare,
    ta2_pick_vs_kr,
    ta2_target_unit,
)
from core.risk import RiskManager
from core.scheduler_auto_list import AutoListMixin
from core.scheduler_hang import HangMixin
from db.database import Database

EmitFn = Callable[[str, dict[str, Any]], Awaitable[None]]

# DD373：挂单逐条改价时勿每条都重新请求；同服短时复用 + 全局最短间隔
DD373_CACHE_TTL_SEC = 90.0
DD373_MIN_FETCH_INTERVAL_SEC = 10.0


def _cum_qty_max_from_settings(settings: dict[str, Any] | None) -> int:
    return parse_ta2_cum_qty_max((settings or {}).get("ta2_cum_qty_max"))


def _kr_min_unit_from_settings(settings: dict[str, Any] | None) -> int:
    return parse_ta2_kr_min_unit_100man(
        (settings or {}).get("ta2_kr_min_unit_100man")
    )


def _kr_compare_rank_from_settings(
    settings: dict[str, Any] | None,
) -> int | None:
    return parse_ta2_kr_compare_rank(
        (settings or {}).get("ta2_kr_compare_rank")
    )


def _parse_selected_order_ids(raw: str) -> set[str]:
    if not raw:
        return set()
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return {str(x).strip() for x in data if str(x).strip()}
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    return {s.strip() for s in str(raw).split(",") if s.strip()}


class Scheduler(HangMixin, AutoListMixin):
    def __init__(
        self,
        db: Database,
        adapters: dict[str, PlatformAdapter],
        risk: RiskManager,
        emit: EmitFn,
    ) -> None:
        self.db = db
        self.adapters = adapters
        self.risk = risk
        self.emit = emit
        self._tasks: dict[str, asyncio.Task] = {}
        self._running: dict[str, bool] = {}
        self._last_market: dict[str, Any] = {}
        self._my_orders: dict[str, list[dict[str, Any]]] = {}
        self._hang_lock = asyncio.Lock()
        # 挂单页手动单价/数量（监控循环无前端 payload 时沿用）
        self._hang_unit_prices: dict[str, dict[str, int]] = {}
        self._hang_quantities: dict[str, dict[str, str]] = {}
        self._dd373_lock = asyncio.Lock()
        # 同平台浏览器操作串行：多窗口同时改价/隐藏时避免互相抢 page
        self._adapter_locks: dict[str, asyncio.Lock] = {
            "itembay": asyncio.Lock(),
            "itemmania": asyncio.Lock(),
            "dd373": asyncio.Lock(),
        }
        self._dd373_cache: dict[str, dict[str, Any]] = {}
        self._dd373_last_fetch_at = 0.0
        # 自动上架：可跨请求暂停（pause 不占 adapter 锁）
        self._auto_list_active = False
        self._auto_list_abort = False
        self._auto_list_task: asyncio.Task | None = None
        self._platform_status: dict[str, dict[str, Any]] = {
            "itembay": {"status": "idle", "monitoring": False, "logged_in": False},
            "itemmania": {"status": "idle", "monitoring": False, "logged_in": False},
            "dd373": {"status": "idle", "monitoring": False, "logged_in": False},
        }

    def adapter_lock(self, platform: str) -> asyncio.Lock:
        key = str(platform or "").strip() or "_"
        lock = self._adapter_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._adapter_locks[key] = lock
        return lock

    def get_last_market(self, job_id: str | None = None) -> dict[str, Any]:
        if job_id:
            return self._last_market.get(job_id, {})
        return self._last_market

    def platform_status(self) -> dict[str, dict[str, Any]]:
        return self._platform_status

    async def log(
        self,
        platform: str,
        message: str,
        *,
        level: str = "info",
        action: str = "",
        success: bool = True,
    ) -> None:
        entry = await self.db.add_log(
            platform, message, level=level, action=action, success=success
        )
        await self.emit("log", entry)

    def _dd373_cache_key(
        self, dd373_jid: str, label: str, servers: list[str] | None
    ) -> str:
        from core.compare import normalize_server_key
        from core.market_align import is_world_exchange_server

        parts: list[str] = []
        for s in servers or []:
            s = str(s or "").strip()
            if not s:
                continue
            if is_world_exchange_server(s):
                parts.append(f"world:{s}")
            else:
                parts.append(normalize_server_key(s) or s)
        return f"{dd373_jid}|{label}|{','.join(sorted(set(parts)))}"

    async def _fetch_dd373_cached(
        self,
        *,
        platform: str,
        dd373_jid: str,
        dd373_url: str,
        label: str,
        servers: list[str] | None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        """Fetch DD373 with TTL cache + min interval (挂单逐条时避免狂刷)."""
        adapter = self.adapters.get("dd373")
        if not adapter:
            return [], None
        key = self._dd373_cache_key(dd373_jid, label, servers)
        async with self._dd373_lock:
            now = time.monotonic()
            hit = self._dd373_cache.get(key)
            if hit and now - float(hit.get("at") or 0) < DD373_CACHE_TTL_SEC:
                rows = list(hit.get("listings") or [])
                await self.log(
                    platform,
                    f"DD373缓存命中（{int(DD373_CACHE_TTL_SEC)}s内）· "
                    f"{label} · {len(rows)}条 · key={key.split('|')[-1] or '-'}",
                    action="compare",
                )
                return rows, hit.get("select")

            gap = DD373_MIN_FETCH_INTERVAL_SEC - (now - self._dd373_last_fetch_at)
            if gap > 0 and self._dd373_last_fetch_at > 0:
                await self.log(
                    platform,
                    f"DD373限速等待 {gap:.1f}s（最短间隔 "
                    f"{int(DD373_MIN_FETCH_INTERVAL_SEC)}s）",
                    action="compare",
                )
                await asyncio.sleep(gap)

            listings = await adapter.fetch_market(
                dd373_url,
                label=label or "",
                servers=servers or None,
            )
            rows = [x.to_dict() for x in listings]
            sel = getattr(adapter, "_last_server_select", None)
            self._dd373_last_fetch_at = time.monotonic()
            self._dd373_cache[key] = {
                "at": self._dd373_last_fetch_at,
                "listings": rows,
                "select": sel,
            }
            # 清理过期缓存，避免无限增长
            cutoff = self._dd373_last_fetch_at - DD373_CACHE_TTL_SEC * 2
            stale = [
                k
                for k, v in self._dd373_cache.items()
                if float(v.get("at") or 0) < cutoff
            ]
            for k in stale:
                self._dd373_cache.pop(k, None)
            return rows, sel if isinstance(sel, dict) else None

    async def start_job(self, job_id: str) -> None:
        job = await self.db.get_job(job_id)
        if not job:
            raise ValueError(f"Job not found: {job_id}")
        platform = job["platform"]
        # One active monitor per platform — stop other games first
        for other_id, on in list(self._running.items()):
            if not on or other_id == job_id:
                continue
            other = await self.db.get_job(other_id)
            if other and other.get("platform") == platform:
                await self.stop_job(other_id)
        await self.db.upsert_job({**job, "enabled": True})
        if job_id in self._tasks and not self._tasks[job_id].done():
            return
        self._running[job_id] = True
        self._platform_status[platform] = {
            **self._platform_status.get(platform, {}),
            "monitoring": True,
            "status": "monitoring",
            "job_id": job_id,
            "label": job.get("label") or "",
        }
        await self.emit("status.updated", {"platform": platform, **self._platform_status[platform]})
        await self.log(platform, f"开始监控: {job.get('label') or job_id}")
        self._tasks[job_id] = asyncio.create_task(self._loop(job_id))

    async def stop_job(self, job_id: str | None = None) -> None:
        if job_id:
            ids = [job_id]
        else:
            ids = list(self._running.keys())
        for jid in ids:
            self._running[jid] = False
            job = await self.db.get_job(jid)
            if job:
                await self.db.upsert_job({**job, "enabled": False})
                platform = job["platform"]
                # Only clear monitoring if no other jobs for platform
                others = [
                    x
                    for x, on in self._running.items()
                    if on and x != jid
                ]
                still = False
                for oid in others:
                    oj = await self.db.get_job(oid)
                    if oj and oj["platform"] == platform:
                        still = True
                        break
                if not still:
                    self._platform_status[platform] = {
                        **self._platform_status.get(platform, {}),
                        "monitoring": False,
                        "status": "stopped",
                    }
                    await self.emit(
                        "status.updated",
                        {"platform": platform, **self._platform_status[platform]},
                    )
                await self.log(platform, f"停止监控: {job.get('label') or jid}")
            task = self._tasks.pop(jid, None)
            if task and not task.done():
                task.cancel()

    async def refresh_once(self, job_id: str) -> dict[str, Any]:
        return await self._tick(job_id)

    async def _loop(self, job_id: str) -> None:
        while self._running.get(job_id):
            job = await self.db.get_job(job_id)
            if not job or not job.get("enabled"):
                break
            try:
                await self._tick(job_id)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                platform = (job or {}).get("platform", "")
                self.risk.for_platform(platform).mark_failure()
                await self.log(
                    platform,
                    f"监控异常: {exc}",
                    level="error",
                    action="monitor",
                    success=False,
                )
            job = await self.db.get_job(job_id)
            settings = await self.db.get_settings()
            min_sec = int(settings.get("interval_min_sec") or 0)
            max_sec = int(settings.get("interval_max_sec") or 0)
            wait = self.risk.for_platform((job or {}).get("platform", "")).next_interval(
                min_sec, max_sec
            )
            platform = (job or {}).get("platform", "")
            if wait > 0:
                await self.log(
                    platform,
                    f"下次检测约 {int(wait)} 秒后",
                    action="schedule",
                )
                await asyncio.sleep(wait)
            else:
                await asyncio.sleep(0)

    async def _tick(
        self,
        job_id: str,
        hang_orders: list[dict[str, Any]] | None = None,
        unit_price_overrides: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        job = await self.db.get_job(job_id)
        if not job:
            raise ValueError(f"Job not found: {job_id}")

        platform = job["platform"]
        adapter = self.adapters.get(platform)
        if not adapter:
            raise RuntimeError(f"No adapter for {platform}")

        risk = self.risk.for_platform(platform)
        ok, reason = risk.can_run()
        # 挂单遍历逐条改价：不受平台操作冷却拦截（冷却只限制行情监控刷价）
        if hang_orders:
            ok, reason = True, ""
        label = job.get("label") or ""
        settings = await self.db.get_settings()
        cum_qty_max = _cum_qty_max_from_settings(settings)
        kr_min_unit = _kr_min_unit_from_settings(settings)
        kr_compare_rank = _kr_compare_rank_from_settings(settings)

        # Resolve hang-order servers for this game (KR hang sites → also drive DD373)
        # 挂单循环逐条时：只用本条/本组挂单的服务器，禁止混入其他区服行情
        my_orders: list[dict[str, Any]] = []
        hang_servers: list[str] = []
        if hang_orders:
            my_orders = [
                o if isinstance(o, dict) else (o.to_dict() if hasattr(o, "to_dict") else {})
                for o in hang_orders
            ]
            hang_servers = raw_servers_from_orders(my_orders, label=label)
            if not hang_servers:
                # fallback: raw server field on each order
                seen: set[str] = set()
                for o in my_orders:
                    s = str(o.get("server") or "").strip()
                    if s and s not in seen:
                        seen.add(s)
                        hang_servers.append(s)
        else:
            order_sources = (
                [platform]
                if platform in ("itembay", "itemmania")
                else ["itembay", "itemmania"]
            )
            for src in order_sources:
                orders = self._my_orders.get(src) or []
                if not orders and src in self.adapters:
                    try:
                        fetched = await self.adapters[src].fetch_my_orders()
                        orders = [o.to_dict() for o in fetched]
                        self._my_orders[src] = orders
                    except Exception as exc:
                        await self.log(
                            platform,
                            f"{src}挂单读取失败: {exc}",
                            level="warn",
                            action="align",
                        )
                        orders = []
                if platform in ("itembay", "itemmania") and src == platform:
                    my_orders = orders
                servers = raw_servers_from_orders(orders, label=label)
                if servers:
                    hang_servers = servers
                    break
        if hang_servers:
            await self.log(
                platform,
                f"挂单服务器: {', '.join(hang_servers)}"
                + ("（本组）" if hang_orders else ""),
                action="align",
            )
        else:
            await self.log(
                platform,
                "未解析到挂单服务器（请先在 Itembay/Mania 刷新挂单；标题需含「游戏 - 服务器」）",
                level="warn",
                action="align",
            )

        # 塔2：各区间均拉韩站比价选源（DD373/韩网第n−10）
        needs_kr_compare = (label or "") == "塔2" and ta2_needs_kr_compare(
            cum_qty_max
        )
        ta2_hang_dd373_only = (
            bool(hang_orders)
            and (label or "") == "塔2"
            and platform in ("itembay", "itemmania")
            and not needs_kr_compare
        )
        listing_dicts: list[dict[str, Any]] = []
        if platform == "dd373":
            listings = await adapter.fetch_market(
                job["url"],
                label=label,
                servers=hang_servers or None,
            )
            listing_dicts = [x.to_dict() for x in listings]
            sel = getattr(adapter, "_last_server_select", None)
            if hang_servers and sel is not None:
                await self.log(
                    platform,
                    f"DD373选服: {sel}",
                    level="info" if sel.get("ok") else "warn",
                    action="align",
                )
        elif ta2_hang_dd373_only:
            await self.log(
                platform,
                f"塔2挂单改价：跳过韩站行情，直接查 DD373"
                f"（上限 {ta2_cum_qty_band_for(cum_qty_max)}，不比价；"
                f"区服 {', '.join(hang_servers) if hang_servers else '-'}）",
                action="align",
            )
        else:
            try:
                listings = await adapter.fetch_market(
                    job["url"], servers=hang_servers or None
                )
            except TypeError:
                listings = await adapter.fetch_market(job["url"])
            listing_dicts = [x.to_dict() for x in listings]
            sel = getattr(adapter, "_last_server_select", None)
            if hang_servers and sel is not None:
                await self.log(
                    platform,
                    f"选服结果: opened={sel.get('opened')} selected={sel.get('selected')} "
                    f"checked={sel.get('checked_after')} "
                    f"applied={sel.get('applied')} err={sel.get('error') or '-'}",
                    level="info" if sel.get("ok") else "warn",
                    action="align",
                )
            before = len(listing_dicts)
            skip_first = (label or "") != "塔2"
            listing_dicts = align_market_to_orders(
                listing_dicts,
                my_orders,
                label=label,
                skip_first=skip_first,
            )
            srv_note = ", ".join(hang_servers) if hang_servers else "-"
            if (label or "") == "塔2":
                align_note = (
                    f"DD373累计>{ta2_cum_qty_band_for(cum_qty_max)}改价"
                    + (
                        "·比价选DD373/韩网第" + str(kr_compare_rank)
                        if needs_kr_compare and kr_compare_rank
                        else (
                            "·比价未填第几" if needs_kr_compare else ""
                        )
                    )
                )
            else:
                align_note = "已选服" + ("+跳过第1条" if skip_first else "")
            await self.log(
                platform,
                f"行情对齐挂单区服[{srv_note}]: {before}→{len(listing_dicts)}条"
                f"（{align_note}）",
                action="align",
            )

        summary = market_summary(listing_dicts)

        floor = job.get("price_floor")
        ceiling = job.get("price_ceiling")
        monitor_only = platform == "dd373"

        # 挂单循环：开实盘即实盘（不再被 Dry-run 挡住）
        if hang_orders:
            hang_live = settings.get("live_trade_enabled") == "1"
            use_dry = not hang_live
            use_live = hang_live
            my_name = (job.get("my_name") or "").strip()
            if not my_name:
                acct = await self.db.get_account(platform)
                my_name = (acct.get("username") or "").strip()
        else:
            use_dry = bool(job.get("dry_run", 1))
            use_live = bool(job.get("live_trade", 0))
            my_name = job.get("my_name") or ""

        # Fetch DD373：塔2直接取同服≥5000万累计阈值末单价改韩价；其它游戏仍可比价
        compare = None
        dd373_unit = None
        dd373_dicts: list[dict[str, Any]] = []
        fx_rate = None
        if platform in ("itembay", "itemmania"):
            rate_raw = settings.get(f"fx_rate_{platform}") or ""
            try:
                fx_rate = float(rate_raw) if rate_raw != "" else None
            except (TypeError, ValueError):
                fx_rate = None
            dd373_jid = dd373_job_id_for_label(job.get("label") or "")
            dd373_adapter = self.adapters.get("dd373")
            if dd373_jid and dd373_adapter:
                try:
                    dd373_job = await self.db.get_job(dd373_jid)
                    dd373_url = (dd373_job or {}).get("url") or ""
                    if not dd373_url:
                        dd373_url = DD373_JOB_URLS.get(dd373_jid, "")
                    if dd373_url:
                        dd373_dicts, dsel = await self._fetch_dd373_cached(
                            platform=platform,
                            dd373_jid=dd373_jid,
                            dd373_url=dd373_url,
                            label=job.get("label") or "",
                            servers=hang_servers or None,
                        )
                        if hang_servers and dsel is not None:
                            await self.log(
                                platform,
                                f"DD373选服: keys={dsel.get('keys')} "
                                f"selected={dsel.get('selected')} err={dsel.get('error') or '-'}",
                                level="info" if dsel.get("ok") else "warn",
                                action="align",
                            )
                        compare = build_compare(
                            listing_dicts,
                            dd373_dicts,
                            label=job.get("label") or "",
                            platform=platform,
                            cum_qty_max=cum_qty_max,
                            min_unit_100man=kr_min_unit,
                            kr_compare_rank=kr_compare_rank,
                        )
                        dd373_unit = pick_dd373_unit(
                            dd373_dicts,
                            label=label,
                            servers=hang_servers or None,
                            cum_qty_max=cum_qty_max,
                        )
                        if dd373_unit is None:
                            dd373_unit = compare.get("buy_price")
                        dd373_payload = {
                            "job_id": dd373_jid,
                            "platform": "dd373",
                            "listings": dd373_dicts,
                            "summary": market_summary(dd373_dicts),
                        }
                        self._last_market[dd373_jid] = dd373_payload
                        await self.emit("market.updated", dd373_payload)
                        await self.emit(
                            "compare.updated",
                            {
                                "source_job_id": job_id,
                                "source_platform": platform,
                                "dd373_job_id": dd373_jid,
                                "label": job.get("label") or "",
                                "compare": compare,
                                "platform_listings": listing_dicts,
                                "dd373_listings": dd373_dicts,
                            },
                        )
                        if (label or "") == "塔2" and dd373_unit is not None:
                            world_note = ""
                            from core.market_align import is_world_exchange_server

                            if hang_servers and any(
                                is_world_exchange_server(s) for s in hang_servers
                            ):
                                world_note = "（世界交易所·DD373点全部）"
                            preview, how = ta2_target_unit(
                                dd373_unit=dd373_unit,
                                fx_rate=fx_rate,
                                platform=platform,
                                cum_qty_max=cum_qty_max,
                            )
                            if fx_rate is None or preview is None:
                                await self.log(
                                    platform,
                                    f"塔2无法改价：DD373={dd373_unit} 但"
                                    f" {('Mania' if platform == 'itemmania' else 'Bay')}"
                                    f" 汇率未填（当前={fx_rate}）→ 目标价为空。"
                                    f"请到「市场行情」填写汇率后再改价"
                                    f"{world_note}",
                                    level="error",
                                    action="compare",
                                    success=False,
                                )
                            else:
                                await self.log(
                                    platform,
                                    f"塔2 DD373={dd373_unit} 汇率={fx_rate} "
                                    f"→ 目标 {preview}원（{how}）{world_note}",
                                    action="compare",
                                )
                except Exception as exc:
                    await self.log(
                        platform,
                        f"DD373 行情刷新失败: {exc}",
                        level="warn",
                        action="compare",
                    )

        decision = decide_price(
            listing_dicts,
            filter_sellers=job.get("filter_sellers") or "",
            my_name=my_name,
            exclude_titles=job.get("exclude_titles") or "",
            undercut=int(job.get("undercut") or 0),
            price_floor=float(floor) if floor is not None else None,
            price_ceiling=float(ceiling) if ceiling is not None else None,
            dry_run=True if monitor_only else use_dry,
            live_trade=False if monitor_only else use_live,
            dd373_unit=None if monitor_only else dd373_unit,
            fx_rate=None if monitor_only else fx_rate,
            label=label,
            platform=platform,
            # 塔2：各区间比价选 DD373/韩网第n；其它游戏一律比价
            require_above_dd373=(not monitor_only)
            and ((label or "") != "塔2" or needs_kr_compare),
            hang_mode=bool(hang_orders),
            my_price_override=(
                hang_unit_from_order(
                    hang_orders[0],
                    label=label,
                    platform=platform,
                )
                # 逐条挂单：可做「已是目标价」判断；多条同传入时留给改价循环
                if hang_orders and len(hang_orders) == 1
                else None
            ),
            cum_qty_max=cum_qty_max,
            min_unit_100man=kr_min_unit,
            kr_compare_rank=kr_compare_rank,
        )
        if monitor_only and decision.action == "relist":
            decision.action = "skip"
            decision.reason = "DD373 仅行情监控，不改价"

        payload = {
            "job_id": job_id,
            "job": job,
            "platform": platform,
            "listings": listing_dicts,
            "summary": summary,
            "decision": {
                "action": decision.action,
                "target": decision.target,
                "p2": decision.p2,
                "my_price": decision.my_price,
                "reason": decision.reason,
                "filtered_count": decision.filtered_count,
                "dd373_unit": dd373_unit,
                "fx_rate": fx_rate,
            },
        }
        self._last_market[job_id] = payload
        await self.emit("market.updated", payload)
        await self.emit(
            "pricing.decision",
            {"platform": platform, "job_id": job_id, **payload["decision"]},
        )

        await self.log(
            platform,
            f"{job.get('label') or job_id} 市场刷新: "
            f"{len(dd373_dicts) if ta2_hang_dd373_only else len(listing_dicts)}条"
            f"{'（DD373）' if ta2_hang_dd373_only else ''} | {decision.reason}",
            action="refresh",
        )

        global_live = settings.get("live_trade_enabled") == "1"
        selected_ids = _parse_selected_order_ids(
            settings.get(f"selected_orders_{platform}") or ""
        )

        if decision.action == "dry_run":
            await self.log(
                platform,
                f"{decision.reason}（未开实盘，仅预览）"
                if hang_orders
                else decision.reason,
                level="warn",
                action="relist",
            )

        if decision.action == "relist" and global_live and ok and platform != "dd373":
            my = None
            from core.pricing import find_my_listing

            order_obj = None
            order_id = ""
            targets: list[Any] = []
            # 挂单循环：本组每条挂单都按目标单价改（区间写单价，非区间写总价）
            if hang_orders:
                targets = list(hang_orders)
            else:
                my = find_my_listing(listing_dicts, my_name or "")
                order_id = (my or {}).get("order_id") or ""
            try:
                if not targets:
                    if order_obj is None or not isinstance(order_obj, dict):
                        my_orders_live = await adapter.fetch_my_orders()
                        if order_id:
                            order_obj = next(
                                (o for o in my_orders_live if o.order_id == order_id),
                                None,
                            )
                        if order_obj is None and my_orders_live:
                            candidates = list(my_orders_live)
                            if selected_ids:
                                candidates = [
                                    o
                                    for o in my_orders_live
                                    if (o.order_id or "") in selected_ids
                                    or str((o.raw or {}).get("order_no") or "")
                                    in selected_ids
                                ]
                            name = (my_name or "").lower()
                            order_obj = next(
                                (
                                    o
                                    for o in candidates
                                    if name and name in (o.title or "").lower()
                                ),
                                candidates[0] if candidates else None,
                            )
                        if order_obj is None and my:
                            order_obj = my
                    if order_obj is not None:
                        targets = [order_obj]

                if not targets:
                    risk.mark_failure()
                    await self.log(
                        platform,
                        "未找到可改价挂单",
                        level="error",
                        action="relist",
                        success=False,
                    )
                for order_obj in targets:
                    od = (
                        order_obj
                        if isinstance(order_obj, dict)
                        else (
                            order_obj.to_dict()
                            if hasattr(order_obj, "to_dict")
                            else {}
                        )
                    )
                    oid = str(
                        (od.get("order_id") if isinstance(od, dict) else "")
                        or getattr(order_obj, "order_id", "")
                        or order_id
                        or ""
                    )
                    raw_no = ""
                    raw = od.get("raw") if isinstance(od.get("raw"), dict) else {}
                    if isinstance(raw, dict):
                        raw_no = str(raw.get("order_no") or "")

                    need_select_check = not hang_orders
                    if need_select_check and not selected_ids:
                        await self.log(
                            platform,
                            "未勾选挂单，跳过改价（请在「自动挂单」页勾选）",
                            level="warn",
                            action="relist",
                        )
                        break
                    if need_select_check and oid not in selected_ids and raw_no not in selected_ids:
                        await self.log(
                            platform,
                            f"挂单 {oid or raw_no or '-'} 未勾选，跳过改价",
                            level="warn",
                            action="relist",
                        )
                        continue

                    qty_txt = str(od.get("quantity") or "")
                    cur_unit = hang_unit_from_order(
                        od, label=label, platform=platform
                    )
                    tgt = int(decision.target or 0)
                    manual_raw = None
                    if unit_price_overrides:
                        for key in (oid, raw_no):
                            if not key:
                                continue
                            if key in unit_price_overrides:
                                manual_raw = unit_price_overrides.get(key)
                                break
                            # 兼容偶发类型/空白差异
                            for uk, uv in unit_price_overrides.items():
                                if str(uk).strip() == str(key).strip():
                                    manual_raw = uv
                                    break
                            if manual_raw is not None:
                                break
                    if manual_raw and int(manual_raw) > 0:
                        from core.pricing import hang_display_to_cheonman, mania_round_price

                        display = int(manual_raw)
                        tgt = hang_display_to_cheonman(
                            display, od, platform=platform
                        )
                        # 区间单：页面填多少就写多少（避免 100만/1000만 换算把输入改掉）
                        if platform == "itemmania" and is_unit_price_order(od):
                            write_disp = mania_round_price(display)
                            raw_m = (
                                dict(od.get("raw") or {})
                                if isinstance(od.get("raw"), dict)
                                else {}
                            )
                            raw_m["manual_write_price"] = write_disp
                            od["raw"] = raw_m
                            if isinstance(order_obj, dict):
                                order_obj["raw"] = raw_m
                            elif hasattr(order_obj, "raw"):
                                order_obj.raw = raw_m
                            if not tgt:
                                tgt = hang_display_to_cheonman(
                                    write_disp, od, platform=platform
                                ) or write_disp
                        await self.log(
                            platform,
                            f"挂单 {oid or '-'} 手动单价 "
                            f"{display} → 目标 {tgt}원/1000만"
                            + (
                                f"（页面写 {od.get('raw', {}).get('manual_write_price')}）"
                                if isinstance(od.get("raw"), dict)
                                and od["raw"].get("manual_write_price")
                                else ""
                            ),
                            action="relist",
                        )
                    # 塔2：按挂单区服重算；再与韩网第n比价选源（韩币单价直接比）
                    elif (
                        (label or "") == "塔2"
                        and dd373_dicts
                        and fx_rate
                        and not monitor_only
                    ):
                        srv = str(od.get("server") or "").strip()
                        dd_u = pick_dd373_unit(
                            dd373_dicts,
                            label=label,
                            server=srv,
                            servers=None if srv else (hang_servers or None),
                            cum_qty_max=cum_qty_max,
                        )
                        t2, how2 = ta2_target_unit(
                            dd373_unit=dd_u,
                            fx_rate=fx_rate,
                            platform=platform,
                            cum_qty_max=cum_qty_max,
                        )
                        pick_note = how2
                        if t2:
                            tgt = int(t2)
                            if needs_kr_compare:
                                if not kr_compare_rank:
                                    await self.log(
                                        platform,
                                        f"挂单 {oid or '-'} 跳过比价："
                                        "请填写「比价第几」",
                                        level="warn",
                                        action="compare",
                                    )
                                    pick_note = (how2 or "") + "·未填比价第几"
                                else:
                                    p_ref, _ = ta2_kr_ref_unit(
                                        listing_dicts,
                                        filter_sellers=job.get("filter_sellers")
                                        or "",
                                        my_name=my_name,
                                        exclude_titles=job.get("exclude_titles")
                                        or "",
                                        platform=platform,
                                        rank=kr_compare_rank,
                                        min_unit_100man=kr_min_unit,
                                    )
                                    if p_ref is not None:
                                        tgt, pick_note = ta2_pick_vs_kr(
                                            dd373_target=int(t2),
                                            kr_ref=p_ref,
                                            platform=platform,
                                            how_dd373=how2,
                                            min_unit_100man=kr_min_unit,
                                            rank=kr_compare_rank,
                                        )
                                        await self.log(
                                            platform,
                                            f"挂单 {oid or '-'} 选源: "
                                            f"DD373反算={int(t2)} "
                                            f"韩网第{kr_compare_rank}={int(p_ref)} → {tgt} "
                                            f"（{pick_note}）",
                                            action="compare",
                                        )
                                    else:
                                        await self.log(
                                            platform,
                                            f"挂单 {oid or '-'} 无韩网第{kr_compare_rank}价，"
                                            f"沿用 DD373 反算 {tgt}",
                                            level="warn",
                                            action="compare",
                                        )
                    # Mania：写入前再强制个位进十（防 587 被写成 580）
                    if platform == "itemmania" and tgt > 0:
                        from core.pricing import mania_round_price

                        tgt = mania_round_price(tgt)
                    if cur_unit and tgt and int(cur_unit) == tgt:
                        qty_forced = bool(
                            isinstance(od.get("raw"), dict)
                            and od["raw"].get("qty_override")
                        )
                        if not qty_forced:
                            await self.log(
                                platform,
                                f"挂单 {oid or '-'} 已是目标价 {tgt}，跳过",
                                action="relist",
                            )
                            continue
                        await self.log(
                            platform,
                            f"挂单 {oid or '-'} 单价已是 {tgt}，"
                            f"但需写入手动数量，继续改价",
                            action="relist",
                        )

                    await self.emit(
                        "status.updated",
                        {
                            "platform": platform,
                            "status": "repricing",
                            "monitoring": True,
                        },
                    )
                    write_unit = (
                        platform == "itemmania" and is_unit_price_order(od)
                    )
                    if platform == "itemmania" and write_unit:
                        await self.log(
                            platform,
                            f"改价中: 区间单 → 写入单价 {tgt}원"
                            + (f"（数量 {qty_txt}）" if qty_txt else ""),
                            action="relist",
                        )
                    else:
                        await self.log(
                            platform,
                            f"改价中: 非区间 → 单价 {tgt}원 × {qty_txt or '?'} → 总价写入",
                            action="relist",
                        )

                    if platform in ("itembay", "itemmania"):
                        relisted = await adapter.relist(
                            order=order_obj, unit_price=tgt
                        )
                        how_pre = ""
                        try:
                            r0 = (
                                order_obj.get("raw")
                                if isinstance(order_obj, dict)
                                else getattr(order_obj, "raw", None)
                            )
                            if isinstance(r0, dict):
                                how_pre = str(r0.get("relist_how") or "")
                        except Exception:
                            how_pre = ""
                        if relisted:
                            risk.mark_success()
                            mode_unit = write_unit
                            if platform == "itemmania":
                                r2 = {}
                                if hasattr(order_obj, "raw") and isinstance(
                                    order_obj.raw, dict
                                ):
                                    r2 = order_obj.raw
                                elif isinstance(order_obj, dict):
                                    r2 = order_obj.get("raw") or {}
                                if str(r2.get("price_mode") or "") == "unit":
                                    mode_unit = True
                                elif str(r2.get("price_mode") or "") == "total":
                                    mode_unit = False
                                wp = r2.get("write_price")
                                how = str(r2.get("relist_how") or how_pre or "")
                                if how.startswith("ui-fallback"):
                                    await self.log(
                                        platform,
                                        f"接口改价未成功，已回退点击: {how}",
                                        level="warn",
                                        action="relist",
                                    )
                                if platform == "itemmania" and mode_unit:
                                    msg = f"수정成功: 单价 {tgt}원 已写入"
                                    if wp is not None:
                                        msg += f"（表单={wp}）"
                                else:
                                    msg = f"수정成功: 总价写入（目标单价 {tgt}원"
                                    if qty_txt:
                                        msg += f" × {qty_txt}"
                                    if wp is not None:
                                        msg += f" → {wp}"
                                    msg += "）"
                                if how:
                                    msg += f" [{how}]"
                            else:
                                msg = (
                                    f"수정改价成功: 单价 {tgt}원"
                                    + (f" × {qty_txt}" if qty_txt else "")
                                )
                            await self.log(platform, msg, action="relist")
                        else:
                            risk.mark_failure()
                            fail_detail = ""
                            try:
                                r_fail = (
                                    order_obj.get("raw")
                                    if isinstance(order_obj, dict)
                                    else getattr(order_obj, "raw", None)
                                )
                                if isinstance(r_fail, dict):
                                    fail_detail = str(
                                        r_fail.get("relist_fail")
                                        or r_fail.get("submit_warn")
                                        or ""
                                    ).strip()
                            except Exception:
                                fail_detail = ""
                            fail_msg = f"수정失败 {oid or '-'}"
                            if fail_detail:
                                fail_msg += f"：{fail_detail}"
                            await self.log(
                                platform,
                                fail_msg,
                                level="error",
                                action="relist",
                                success=False,
                            )
                    else:
                        delisted = await adapter.delist(oid)
                        if not delisted:
                            risk.mark_failure()
                            await self.log(
                                platform,
                                "下架失败，跳过上架",
                                level="error",
                                action="delist",
                                success=False,
                            )
                            continue
                        relisted = await adapter.relist(
                            order=order_obj, unit_price=tgt
                        )
                        if relisted:
                            risk.mark_success()
                            await self.log(
                                platform,
                                f"上架成功，单价 {tgt}원",
                                action="relist",
                            )
                        else:
                            risk.mark_failure()
                            await self.log(
                                platform,
                                "上架失败（请检查页面表单/选择器）",
                                level="error",
                                action="relist",
                                success=False,
                            )
            except Exception as exc:
                risk.mark_failure()
                await self.log(
                    platform,
                    f"改价异常: {exc}",
                    level="error",
                    action="relist",
                    success=False,
                )
            finally:
                self._platform_status[platform] = {
                    **self._platform_status.get(platform, {}),
                    "status": "monitoring",
                    "monitoring": True,
                }
                await self.emit(
                    "status.updated",
                    {"platform": platform, **self._platform_status[platform]},
                )
        elif decision.action == "relist" and not ok:
            await self.log(platform, f"改价跳过: {reason}", level="warn", action="risk")
        elif decision.action == "relist" and not global_live:
            await self.log(
                platform,
                "实盘总开关关闭，仅 dry-run",
                level="warn",
                action="relist",
            )

        return payload
