"""Auto-list mixin for Scheduler."""

from __future__ import annotations

import asyncio
from typing import Any

from adapters.dd373 import DD373_JOB_URLS
from core.compare import dd373_job_id_for_label, pick_dd373_unit
from core.pricing import ta2_target_unit


def _paused_row(server: str, *, dry_run: bool) -> dict[str, Any]:
    return {
        "ok": False,
        "server": server,
        "error": "已暂停",
        "how": "paused",
        "dry_run": dry_run,
        "aborted": True,
    }


class AutoListMixin:
    async def preview_auto_list(
        self,
        *,
        platform: str = "itemmania",
        label: str = "塔2",
        server: str = "",
        quantity: str = "1억",
    ) -> dict[str, Any]:
        """拉同服行情 + DD373，给出建议单价（可改后再上架）."""
        batch = await self._batch_auto_list_prices(
            platform=platform,
            label=label,
            servers=[server] if server else [],
            quantity=quantity,
        )
        if not batch.get("ok"):
            return {
                "ok": False,
                "error": batch.get("error") or "算价失败",
                "how": batch.get("how") or "",
                "fx_rate": batch.get("fx_rate"),
                "dd373_unit": None,
                "market_count": int(batch.get("market_count") or 0),
            }
        prices = batch.get("prices") or {}
        srv = (server or "").strip()
        row = prices.get(srv) if srv else None
        if not row and prices:
            row = next(iter(prices.values()))
        if not row or not row.get("ok"):
            return {
                "ok": False,
                "error": (row or {}).get("error")
                or "无法计算建议价：请填 Mania 汇率并确认区服有行情/DD373",
                "how": (row or {}).get("how") or "",
                "fx_rate": batch.get("fx_rate"),
                "dd373_unit": (row or {}).get("dd373_unit"),
                "market_count": int(batch.get("market_count") or 0),
            }
        return {
            "ok": True,
            "label": label,
            "server": srv,
            "quantity": quantity or "1억",
            "unit_price": int(row["unit_price"]),
            "total_price": int(row.get("total_price") or 0),
            "how": str(row.get("how") or ""),
            "fx_rate": batch.get("fx_rate"),
            "dd373_unit": row.get("dd373_unit"),
            "market_count": int(batch.get("market_count") or 0),
        }

    async def _batch_auto_list_prices(
        self,
        *,
        platform: str,
        label: str,
        servers: list[str],
        quantity: str = "1억",
    ) -> dict[str, Any]:
        """按 DD373 + 汇率算各服建议价（不拉韩站行情）. 可单服或少服调用."""
        from core.pricing import split_quantity_range, total_from_unit_qty
        from core.scheduler import _cum_qty_max_from_settings

        if platform != "itemmania":
            return {"ok": False, "error": "自动上架目前仅支持 Itemmania"}
        if not self.adapters.get(platform):
            return {"ok": False, "error": f"无适配器: {platform}"}

        targets = [str(s).strip() for s in (servers or []) if str(s).strip()]
        if not targets:
            return {"ok": False, "error": "请至少选择一个区服"}

        settings = await self.db.get_settings()
        rate_raw = settings.get(f"fx_rate_{platform}") or ""
        try:
            fx_rate = float(rate_raw) if rate_raw != "" else None
        except (TypeError, ValueError):
            fx_rate = None
        cum_qty_max = _cum_qty_max_from_settings(settings)

        await self.log(
            platform,
            f"算价：查 DD373 {label}"
            + (f" · {targets[0]}" if len(targets) == 1 else f" ×{len(targets)}服"),
            action="auto_list",
        )
        dd373_dicts: list[dict[str, Any]] = []
        dd373_jid = dd373_job_id_for_label(label)
        if dd373_jid and self.adapters.get("dd373"):
            dd373_job = await self.db.get_job(dd373_jid)
            dd373_url = (dd373_job or {}).get("url") or ""
            if not dd373_url:
                dd373_url = DD373_JOB_URLS.get(dd373_jid, "")
            if dd373_url:
                dd373_dicts, _ = await self._fetch_dd373_cached(
                    platform=platform,
                    dd373_jid=dd373_jid,
                    dd373_url=dd373_url,
                    label=label,
                    servers=targets,
                )

        prices: dict[str, dict[str, Any]] = {}
        _lo, hi = split_quantity_range(quantity or "1억")
        qty_hi = hi or quantity or "1억"
        for srv in targets:
            dd373_unit = (
                pick_dd373_unit(
                    dd373_dicts,
                    label=label,
                    server=srv,
                    cum_qty_max=cum_qty_max,
                )
                if dd373_dicts
                else None
            )
            target, how = ta2_target_unit(
                dd373_unit=dd373_unit,
                fx_rate=fx_rate,
                platform=platform,
                cum_qty_max=cum_qty_max,
            )
            if target is None:
                prices[srv] = {
                    "ok": False,
                    "error": "无法计算建议价：请填汇率并确认区服有 DD373 行情",
                    "how": how,
                    "dd373_unit": dd373_unit,
                }
                continue
            total = total_from_unit_qty(
                int(target), qty_hi, label=label, platform=platform
            )
            prices[srv] = {
                "ok": True,
                "unit_price": int(target),
                "total_price": int(total),
                "how": how,
                "dd373_unit": dd373_unit,
            }
            await self.log(
                platform,
                f"算价 {srv}: {int(target)}원（{how}）",
                action="auto_list",
            )

        ok_n = sum(1 for v in prices.values() if v.get("ok"))
        return {
            "ok": ok_n > 0,
            "prices": prices,
            "fx_rate": fx_rate,
            "market_count": 0,
            "how": "",
            "error": "" if ok_n else "全部区服算价失败",
        }

    async def run_auto_list(
        self,
        *,
        platform: str = "itemmania",
        label: str = "塔2",
        servers: list[str] | None = None,
        server: str = "",
        quantity: str = "1억",
        unit_price: int = 0,
        unit_prices: dict[str, int] | None = None,
        trade_unit: int = 1000,
        title: str = "",
        character: str = "",
        description: str = "",
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """逐区服：缺单价则当前服现算现上，上一服完成后再算下一服.

        ``trade_unit``: 100=100만당，1000=1000만당（写入页面分割单位）.
        ``unit_price`` / ``unit_prices`` 一律为 원/1000만 口径.
        运行中可调用 ``pause_auto_list`` 立即打断（含当前区服）.
        """
        if platform != "itemmania":
            return {"ok": False, "error": "自动上架目前仅支持 Itemmania"}
        adapter = self.adapters.get(platform)
        if not adapter or not hasattr(adapter, "create_listing"):
            return {"ok": False, "error": "适配器不支持 create_listing"}

        targets = [str(s).strip() for s in (servers or []) if str(s).strip()]
        if not targets and server:
            targets = [str(server).strip()]
        if not targets:
            return {"ok": False, "error": "请至少选择一个区服"}

        if self._auto_list_active:
            return {"ok": False, "error": "已有上架任务进行中，请先暂停或等待完成"}

        trade_unit = 100 if int(trade_unit or 1000) == 100 else 1000

        # 以请求里的 dry_run 为准（前端已用「实盘上架」开关算好）；
        # 不再用 settings.live_trade 二次拦截，避免已填表却不点「판매 등록」
        use_dry = bool(dry_run)
        price_map = dict(unit_prices or {})
        default_unit = int(unit_price or 0)
        how_map: dict[str, str] = {}

        self._auto_list_active = True
        self._auto_list_abort = False
        self._auto_list_task = asyncio.current_task()
        try:
            adapter._listing_abort = False  # type: ignore[attr-defined]
        except Exception:
            pass
        aborted = False
        results: list[dict[str, Any]] = []

        await self.log(
            platform,
            f"自动上架{'（Dry-run）' if use_dry else '（实盘）'}: "
            f"{label} ×{len(targets)}服 qty={quantity} · {trade_unit}만당"
            f"（逐服算价）",
            action="auto_list",
        )

        try:
            for srv in targets:
                if self._auto_list_abort or aborted:
                    aborted = True
                    results.append(_paused_row(srv, dry_run=use_dry))
                    continue

                unit = int(price_map.get(srv) or default_unit or 0)
                how = how_map.get(srv) or ""
                if unit <= 0:
                    if self._auto_list_abort:
                        aborted = True
                        results.append(_paused_row(srv, dry_run=use_dry))
                        idx = targets.index(srv)
                        results.extend(
                            _paused_row(rest, dry_run=use_dry)
                            for rest in targets[idx + 1 :]
                        )
                        break
                    try:
                        batch = await self._batch_auto_list_prices(
                            platform=platform,
                            label=label,
                            servers=[srv],
                            quantity=quantity,
                        )
                    except asyncio.CancelledError:
                        aborted = True
                        results.append(_paused_row(srv, dry_run=use_dry))
                        await self.log(
                            platform,
                            f"算价 {srv}: 已立即暂停",
                            action="auto_list",
                            level="warn",
                            success=False,
                        )
                        idx = targets.index(srv)
                        results.extend(
                            _paused_row(rest, dry_run=use_dry)
                            for rest in targets[idx + 1 :]
                        )
                        break
                    row = (batch.get("prices") or {}).get(srv) or {}
                    if row.get("ok") and int(row.get("unit_price") or 0) > 0:
                        unit = int(row["unit_price"])
                        how = str(row.get("how") or "")
                        price_map[srv] = unit
                        how_map[srv] = how
                    else:
                        how = str(row.get("how") or row.get("error") or "")
                        how_map[srv] = how

                if unit <= 0:
                    err = how or "算价失败"
                    results.append(
                        {
                            "ok": False,
                            "server": srv,
                            "error": err,
                            "how": how,
                            "dry_run": use_dry,
                        }
                    )
                    await self.log(
                        platform,
                        f"跳过 {srv}：{err}",
                        action="auto_list",
                        success=False,
                        level="warn",
                    )
                    continue

                if how:
                    await self.log(
                        platform,
                        f"{srv}: {unit}원/1000만 → 写入 {trade_unit}만당",
                        action="auto_list",
                    )

                if self._auto_list_abort:
                    aborted = True
                    results.append(_paused_row(srv, dry_run=use_dry))
                    idx = targets.index(srv)
                    results.extend(
                        _paused_row(rest, dry_run=use_dry)
                        for rest in targets[idx + 1 :]
                    )
                    break

                try:
                    result = await adapter.create_listing(
                        label=label,
                        server=srv,
                        quantity=quantity,
                        unit_price=unit,
                        trade_unit=trade_unit,
                        title=title,
                        character=character,
                        description=description,
                        dry_run=use_dry,
                    )
                except asyncio.CancelledError:
                    aborted = True
                    results.append(_paused_row(srv, dry_run=use_dry))
                    await self.log(
                        platform,
                        f"上架 {srv}: 已立即暂停",
                        action="auto_list",
                        level="warn",
                        success=False,
                    )
                    idx = targets.index(srv)
                    results.extend(
                        _paused_row(rest, dry_run=use_dry)
                        for rest in targets[idx + 1 :]
                    )
                    break

                result = {
                    **(result or {}),
                    "server": srv,
                    "unit_price": unit,
                    "trade_unit": trade_unit,
                    "how": how or (result or {}).get("how") or "",
                }
                results.append(result)
                await self.log(
                    platform,
                    f"上架 {srv}: ok={result.get('ok')} "
                    f"unit={unit} total={result.get('total_price')} "
                    f"trade={trade_unit}만당 "
                    f"err={result.get('error') or '-'}",
                    action="auto_list",
                    success=bool(result.get("ok")),
                    level="info" if result.get("ok") else "error",
                )
                # 本服已结束；若已点暂停则立刻跳过后续区服
                if self._auto_list_abort:
                    aborted = True
                    idx = targets.index(srv)
                    results.extend(
                        _paused_row(rest, dry_run=use_dry)
                        for rest in targets[idx + 1 :]
                    )
                    break
        except asyncio.CancelledError:
            aborted = True
            done = {str(r.get("server") or "") for r in results}
            results.extend(
                _paused_row(rest, dry_run=use_dry)
                for rest in targets
                if rest not in done
            )
        finally:
            self._auto_list_active = False
            self._auto_list_task = None
            # 保留 abort 语义到 summary；随后清掉
            if self._auto_list_abort:
                aborted = True
            self._auto_list_abort = False

        ok_n = sum(1 for r in results if r.get("ok"))
        skip_n = sum(1 for r in results if r.get("aborted"))
        summary = {
            "ok": ok_n > 0,
            "dry_run": use_dry,
            "label": label,
            "servers": targets,
            "results": results,
            "ok_count": ok_n,
            "fail_count": len(results) - ok_n,
            "aborted": aborted,
            "paused_count": skip_n,
            "total_price": next(
                (r.get("total_price") for r in results if r.get("ok")), None
            ),
            "error": (
                "已暂停上架"
                if aborted and ok_n == 0
                else (
                    ""
                    if ok_n
                    else (results[0].get("error") if results else "全部失败")
                )
            ),
        }
        await self.emit("auto_list.done", {"platform": platform, **summary})
        if aborted:
            await self.log(
                platform,
                f"上架已暂停：成功 {ok_n} · 未做/跳过 {skip_n}",
                action="auto_list",
                level="warn",
            )
        return summary

    async def _kick_auto_list_page(self) -> None:
        """尽量打断浏览器等待（短超时，避免与 create_listing 抢 page 卡死）."""
        try:
            adapter = self.adapters.get("itemmania")
            if not adapter:
                return
            try:
                adapter._listing_abort = True  # type: ignore[attr-defined]
            except Exception:
                pass
            page = getattr(adapter, "_page", None)
            if page is None:
                try:
                    page = adapter.page
                except Exception:
                    page = None
            if page is None:
                return

            async def _nudge() -> None:
                try:
                    await page.keyboard.press("Escape")
                except Exception:
                    pass
                try:
                    await page.evaluate(
                        "() => { try { window.stop(); } catch (e) {} }"
                    )
                except Exception:
                    pass

            try:
                await asyncio.wait_for(_nudge(), timeout=0.8)
            except Exception:
                pass
        except Exception:
            pass

    async def pause_auto_list(self) -> dict[str, Any]:
        """立即暂停当前自动上架（先 cancel 任务，再轻踢页面）."""
        if not self._auto_list_active:
            await self.log(
                "itemmania",
                "当前没有进行中的上架任务",
                action="auto_list",
                level="warn",
            )
            return {
                "ok": True,
                "paused": False,
                "active": False,
                "message": "当前没有进行中的上架",
            }
        self._auto_list_abort = True
        try:
            adapter = self.adapters.get("itemmania")
            if adapter is not None:
                adapter._listing_abort = True  # type: ignore[attr-defined]
        except Exception:
            pass
        # 必须先 cancel：若先 await 踢页面，会与 create_listing 抢 Playwright 卡死
        task = getattr(self, "_auto_list_task", None)
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()
        try:
            asyncio.create_task(self._kick_auto_list_page())
        except Exception:
            pass
        await self.log(
            "itemmania",
            "已立即暂停上架",
            action="auto_list",
            level="warn",
        )
        return {
            "ok": True,
            "paused": True,
            "active": True,
            "message": "已立即暂停",
        }