"""Hang-order monitor mixin for Scheduler."""

from __future__ import annotations

import asyncio
import json
from typing import Any


class HangMixin:
    async def refresh_platform_hang_orders(
        self,
        platform: str,
        order_ids: list[str] | None = None,
        unit_prices: dict[str, int] | None = None,
        quantities: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """一单一单：隐藏则先单独显示，再算价改价；改完保持显示（DD373 短时缓存）。"""
        async with self.adapter_lock(platform):
            return await self._refresh_platform_hang_orders_unlocked(
                platform,
                order_ids=order_ids,
                unit_prices=unit_prices,
                quantities=quantities,
            )

    async def _refresh_platform_hang_orders_unlocked(
        self,
        platform: str,
        order_ids: list[str] | None = None,
        unit_prices: dict[str, int] | None = None,
        quantities: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """一单一单：隐藏则先单独显示，再算价改价；改完保持显示（DD373 短时缓存）。"""
        from core.market_align import enrich_order_game_server, label_from_order
        from core.compare import normalize_server_key
        from core.scheduler import _parse_selected_order_ids

        adapter = self.adapters.get(platform)
        if not adapter:
            raise RuntimeError(f"No adapter for {platform}")

        # 监控/改价：浏览器压到后台，避免抢前台
        try:
            from adapters.browser_util import hide_browser_window

            page = getattr(adapter, "_page", None)
            if page is None:
                try:
                    page = adapter.page
                except Exception:
                    page = None
            await hide_browser_window(page)
        except Exception:
            pass

        settings = await self.db.get_settings()
        # 请求里带的勾选优先（多窗口各自勾选互不覆盖）；否则读共享 settings
        if order_ids is not None:
            selected_ids = {str(x).strip() for x in order_ids if str(x).strip()}
        else:
            selected_ids = _parse_selected_order_ids(
                settings.get(f"selected_orders_{platform}") or ""
            )

        # 手动单价/数量：本次请求优先，否则用上次缓存，再否则读 settings
        if unit_prices is not None:
            self._hang_unit_prices[platform] = {
                str(k).strip(): int(v)
                for k, v in (unit_prices or {}).items()
                if str(k).strip() and int(v or 0) > 0
            }
        if quantities is not None:
            self._hang_quantities[platform] = {
                str(k).strip(): str(v).strip()
                for k, v in (quantities or {}).items()
                if str(k).strip() and str(v or "").strip()
            }
        unit_prices = dict(self._hang_unit_prices.get(platform) or {})
        quantities = dict(self._hang_quantities.get(platform) or {})
        if not unit_prices:
            raw_up = settings.get(f"hang_unit_prices_{platform}") or ""
            try:
                parsed = json.loads(raw_up) if raw_up else {}
                if isinstance(parsed, dict):
                    unit_prices = {
                        str(k).strip(): int(v)
                        for k, v in parsed.items()
                        if str(k).strip() and int(v or 0) > 0
                    }
                    self._hang_unit_prices[platform] = unit_prices
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
        if not quantities:
            raw_qty = settings.get(f"hang_quantities_{platform}") or ""
            try:
                parsed_q = json.loads(raw_qty) if raw_qty else {}
                if isinstance(parsed_q, dict):
                    quantities = {
                        str(k).strip(): str(v).strip()
                        for k, v in parsed_q.items()
                        if str(k).strip() and str(v or "").strip()
                    }
                    self._hang_quantities[platform] = quantities
            except (TypeError, ValueError, json.JSONDecodeError):
                pass

        # 塔2改价依赖汇率；缺汇率时提前报错，避免只「显示挂单」却从不写入价格
        rate_raw = (settings.get(f"fx_rate_{platform}") or "").strip()
        try:
            fx_ok = float(rate_raw) > 0
        except (TypeError, ValueError):
            fx_ok = False
        live_ok = settings.get("live_trade_enabled") == "1"
        if not fx_ok:
            plat_name = "Mania" if platform == "itemmania" else "Bay"
            await self.log(
                platform,
                f"无法改价：未填写 {plat_name} 汇率。"
                f"请到「市场行情 → DD373 比价」填写后重试",
                level="error",
                action="relist",
                success=False,
            )
            return {
                "platform": platform,
                "order_count": 0,
                "worked": 0,
                "groups": 0,
                "results": [],
                "error": f"missing fx_rate_{platform}",
            }
        if not live_ok:
            await self.log(
                platform,
                "当前未开实盘：只会算价预览，不会写入站点。"
                "请开启「实盘改价」后再执行",
                level="warn",
                action="relist",
            )

        try:
            # 拉取 판매등록+결제대기+판매진행；改价只遍历 판매등록
            try:
                fetched = await adapter.fetch_my_orders()
            except TypeError:
                fetched = await adapter.fetch_my_orders()
            all_orders = [o.to_dict() for o in fetched]
            self._my_orders[platform] = all_orders

            def _is_sell_reg(o: dict[str, Any]) -> bool:
                """결제대기(等待支付)/판매진행(正在销售) 只展示，不参与改价。"""
                st = str((o.get("raw") or {}).get("stage") or "")
                if st == "판매등록":
                    return True
                if st in ("결제대기", "판매진행"):
                    return False
                return True

            orders = [o for o in all_orders if _is_sell_reg(o)]
            n_wait = sum(
                1
                for o in all_orders
                if (o.get("raw") or {}).get("stage") == "결제대기"
            )
            n_prog = sum(
                1
                for o in all_orders
                if (o.get("raw") or {}).get("stage") == "판매진행"
            )
            await self.log(
                platform,
                f"挂单读取: 挂售 {len(orders)} · 等待支付 {n_wait} · 正在销售 {n_prog}",
                action="orders",
            )
        except Exception as exc:
            await self.log(
                platform,
                f"挂单读取失败: {exc}",
                level="error",
                action="orders",
                success=False,
            )
            raise

        await self.log(platform, f"挂单遍历: 共 {len(orders)} 条", action="orders")

        work = orders
        if selected_ids:
            work = [
                o
                for o in orders
                if (o.get("order_id") or "") in selected_ids
                or str((o.get("raw") or {}).get("order_no") or "") in selected_ids
            ]
            await self.log(
                platform,
                f"已勾选 {len(work)}/{len(orders)} 条参与改价",
                action="orders",
            )

        # 一单一单：每条先单独显示（若隐藏），再算价改价；改完保持显示
        jobs = await self.db.list_jobs()
        results: list[dict[str, Any]] = []
        unknown = 0
        work_enriched: list[dict[str, Any]] = []
        for o in work:
            o = enrich_order_game_server(o)
            lab = label_from_order(o)
            if not lab:
                unknown += 1
                continue
            work_enriched.append(o)

        total = len(work_enriched)
        for oi, o in enumerate(work_enriched, start=1):
            lab = label_from_order(o) or ""
            job = next(
                (
                    j
                    for j in jobs
                    if j.get("platform") == platform and j.get("label") == lab
                ),
                None,
            )
            if not job:
                await self.log(
                    platform,
                    f"无任务配置: {lab}（跳过）",
                    level="warn",
                    action="refresh",
                )
                continue

            srv_raw = str(o.get("server") or "").strip()
            srv_key = normalize_server_key(srv_raw) or srv_raw or "_"
            oid = str(o.get("order_id") or "").strip() or "-"
            from core.orders import is_order_hidden

            was_hidden = is_order_hidden(o)
            if was_hidden and oid != "-" and hasattr(adapter, "set_orders_visibility"):
                await self.log(
                    platform,
                    f"[{oi}/{total}] 显示挂单 · id={oid}",
                    action="show",
                )
                try:
                    show_res = await adapter.set_orders_visibility(
                        hide=False, order_ids=[oid]
                    )
                    await self.log(
                        platform,
                        f"[{oi}/{total}] 显示: ok={bool(show_res.get('ok'))}",
                        action="show",
                        success=bool(show_res.get("ok")),
                    )
                    if isinstance(o.get("raw"), dict):
                        o["raw"]["hidden"] = False
                    o["status"] = str(o.get("status") or "").replace("숨김상태", "").strip()
                except Exception as exc:
                    await self.log(
                        platform,
                        f"[{oi}/{total}] 显示失败: {exc}",
                        level="warn",
                        action="show",
                        success=False,
                    )

            await self.log(
                platform,
                f"[{oi}/{total}] 算价并改价 · {lab} · {srv_key} · id={oid}",
                action="relist",
            )

            # 手动数量：写入挂单 quantity + 标题区间，改价时一并落库
            qty_map = quantities or {}
            qty_ov = ""
            if oid and oid != "-":
                qty_ov = str(qty_map.get(oid) or "").strip()
            if not qty_ov:
                raw0 = o.get("raw") if isinstance(o.get("raw"), dict) else {}
                raw_no = str(
                    raw0.get("order_no") or o.get("order_no") or ""
                ).strip()
                if raw_no:
                    qty_ov = str(qty_map.get(raw_no) or "").strip()
            hang_order = o
            if qty_ov:
                from core.pricing import (
                    fill_title_qty_interval,
                    split_quantity_range,
                )

                lo, hi = split_quantity_range(qty_ov)
                hang_order = dict(o)
                hang_order["quantity"] = qty_ov
                if lo:
                    hang_order["title"] = fill_title_qty_interval(
                        str(hang_order.get("title") or ""), lo, hi or lo
                    )
                raw = (
                    dict(hang_order.get("raw") or {})
                    if isinstance(hang_order.get("raw"), dict)
                    else {}
                )
                raw["qty_override"] = qty_ov
                hang_order["raw"] = raw
                await self.log(
                    platform,
                    f"挂单 {oid} 手动数量 → {qty_ov}",
                    action="relist",
                )

            payload = await self._tick(
                job["id"],
                hang_orders=[hang_order],
                unit_price_overrides=unit_prices,
            )
            results.append(
                {
                    "label": lab,
                    "server": srv_key,
                    "job_id": job["id"],
                    "order_ids": [oid],
                    "orders": 1,
                    "listings": len(payload.get("listings") or []),
                    "decision": (payload.get("decision") or {}).get("reason"),
                }
            )

        if unknown:
            await self.log(
                platform,
                f"无法识别游戏的挂单 {unknown} 条（已跳过）",
                level="warn",
                action="orders",
            )

        # 监控/改价结束：把浏览器压到任务栏，避免抢前台
        try:
            from adapters.browser_util import hide_browser_window

            page = getattr(adapter, "page", None) or getattr(adapter, "_page", None)
            await hide_browser_window(page)
        except Exception:
            pass

        await self.log(
            platform,
            f"一键改价完成: {len(work_enriched)}条（一单一单）",
            action="relist",
            success=True,
        )

        return {
            "platform": platform,
            "order_count": len(orders),
            "worked": len(work_enriched),
            "groups": len(work_enriched),
            "results": results,
        }

    async def start_platform_hang(
        self,
        platform: str,
        unit_prices: dict[str, int] | None = None,
        quantities: dict[str, str] | None = None,
    ) -> None:
        """Start hang-order-driven monitor loop for a platform (no game chip)."""
        if unit_prices is not None:
            self._hang_unit_prices[platform] = {
                str(k).strip(): int(v)
                for k, v in (unit_prices or {}).items()
                if str(k).strip() and int(v or 0) > 0
            }
        if quantities is not None:
            self._hang_quantities[platform] = {
                str(k).strip(): str(v).strip()
                for k, v in (quantities or {}).items()
                if str(k).strip() and str(v or "").strip()
            }
        async with self._hang_lock:
            jobs = await self.db.list_jobs()
            for j in jobs:
                if j.get("platform") == platform and self._running.get(j["id"]):
                    await self.stop_job(j["id"])

            task_key = f"hang:{platform}"
            existing = self._tasks.get(task_key)
            if (
                existing is not None
                and not existing.done()
                and self._running.get(task_key)
            ):
                await self.log(platform, "挂单监控已在运行", action="monitor")
                return

            if existing is not None and not existing.done():
                self._running[task_key] = False
                existing.cancel()
                try:
                    await existing
                except (asyncio.CancelledError, Exception):
                    pass

            self._running[task_key] = True
            # 占位，防止锁外并发再入
            self._tasks[task_key] = asyncio.create_task(asyncio.sleep(0))
            self._platform_status[platform] = {
                **self._platform_status.get(platform, {}),
                "monitoring": True,
                "status": "monitoring",
                "job_id": task_key,
                "label": "挂单遍历",
            }
            await self.emit(
                "status.updated",
                {"platform": platform, **self._platform_status[platform]},
            )
            await self.log(platform, "开始监控（按挂单循环）")
            self._tasks[task_key] = asyncio.create_task(self._hang_loop(platform))

    async def stop_platform_hang(self, platform: str) -> None:
        task_key = f"hang:{platform}"
        self._running[task_key] = False
        task = self._tasks.pop(task_key, None)
        if task and not task.done():
            task.cancel()
        # Also stop any leftover job monitors
        jobs = await self.db.list_jobs()
        for j in jobs:
            if j.get("platform") == platform and self._running.get(j["id"]):
                await self.stop_job(j["id"])
        self._platform_status[platform] = {
            **self._platform_status.get(platform, {}),
            "monitoring": False,
            "status": "stopped",
        }
        await self.emit(
            "status.updated", {"platform": platform, **self._platform_status[platform]}
        )
        await self.log(platform, "停止监控（挂单遍历）")

    async def _hang_loop(self, platform: str) -> None:
        task_key = f"hang:{platform}"
        while self._running.get(task_key):
            try:
                await self.refresh_platform_hang_orders(platform)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.risk.for_platform(platform).mark_failure()
                await self.log(
                    platform,
                    f"挂单遍历异常: {exc}",
                    level="error",
                    action="monitor",
                    success=False,
                )
            if not self._running.get(task_key):
                break
            settings = await self.db.get_settings()
            min_sec = int(settings.get("interval_min_sec") or 0)
            max_sec = int(settings.get("interval_max_sec") or 0)
            wait = self.risk.for_platform(platform).next_interval(min_sec, max_sec)
            if wait > 0:
                await self.log(
                    platform,
                    f"下次挂单遍历约 {int(wait)} 秒后",
                    action="schedule",
                )
                await asyncio.sleep(wait)
            else:
                await asyncio.sleep(0)
