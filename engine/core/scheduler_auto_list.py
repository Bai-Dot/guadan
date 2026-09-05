"""Auto-list mixin for Scheduler."""

from __future__ import annotations

import asyncio
from typing import Any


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
    async def _batch_auto_list_prices(
        self,
        *,
        platform: str,
        label: str,
        servers: list[str],
        quantity: str = "1억",
    ) -> dict[str, Any]:
        """复用自动挂单算价（DD373 缓存 + 韩网比价规则一致）."""
        return await self.batch_hang_server_prices(
            platform=platform,
            label=label,
            servers=servers,
            quantity=quantity,
            log_action="auto_list",
        )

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
        """逐区服上架；算价一次批量完成（与挂单改价同源）.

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
            f"（挂单同源算价）",
            action="auto_list",
        )

        try:
            need_price = [
                srv
                for srv in targets
                if int(price_map.get(srv) or default_unit or 0) <= 0
            ]
            # 自动上架：复用同一浏览器会话，后台最小化，避免每区服闪窗
            try:
                from adapters.browser_util import hide_browser_window

                await adapter.ensure_browser(
                    headless=False, foreground=False, force=True
                )
                page = getattr(adapter, "_page", None)
                if page is None:
                    try:
                        page = adapter.page
                    except Exception:
                        page = None
                await hide_browser_window(page)
            except Exception:
                pass

            if hasattr(adapter, "check_status") and hasattr(adapter, "login"):
                try:
                    st = await adapter.check_status(navigate=True)
                    if not st.get("logged_in"):
                        from db.credentials import get_cred

                        cred = get_cred(platform) or {}
                        await adapter.login(
                            username=str(cred.get("username") or ""),
                            password=str(cred.get("password") or ""),
                        )
                except Exception as exc:
                    await self.log(
                        platform,
                        f"上架前登录检查失败: {exc}",
                        action="auto_list",
                        level="warn",
                        success=False,
                    )

            adapter._auto_list_batch = True  # type: ignore[attr-defined]
            adapter._auto_list_sell_open = False  # type: ignore[attr-defined]

            if need_price and not self._auto_list_abort:
                try:
                    batch = await self._batch_auto_list_prices(
                        platform=platform,
                        label=label,
                        servers=need_price,
                        quantity=quantity,
                    )
                    for srv, row in (batch.get("prices") or {}).items():
                        if row.get("ok") and int(row.get("unit_price") or 0) > 0:
                            price_map[srv] = int(row["unit_price"])
                            how_map[srv] = str(row.get("how") or "")
                        else:
                            how_map[srv] = str(
                                row.get("how") or row.get("error") or ""
                            )
                except asyncio.CancelledError:
                    aborted = True
                    await self.log(
                        platform,
                        "算价: 已立即暂停",
                        action="auto_list",
                        level="warn",
                        success=False,
                    )

            for srv in targets:
                if self._auto_list_abort or aborted:
                    aborted = True
                    results.append(_paused_row(srv, dry_run=use_dry))
                    continue

                unit = int(price_map.get(srv) or default_unit or 0)
                how = how_map.get(srv) or ""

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
            try:
                adapter._auto_list_batch = False  # type: ignore[attr-defined]
                adapter._auto_list_sell_open = False  # type: ignore[attr-defined]
            except Exception:
                pass
            self._auto_list_active = False
            self._auto_list_task = None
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
        else:
            fail_n = len(results) - ok_n
            fail_hint = ""
            if fail_n:
                fail_hint = " · " + "; ".join(
                    f"{r.get('server')}:{r.get('error') or '失败'}"
                    for r in results
                    if not r.get("ok")
                )[:400]
            await self.log(
                platform,
                f"上架结束：尝试 {len(targets)} 服 · 成功 {ok_n} · 失败 {fail_n}"
                + fail_hint,
                action="auto_list",
                success=ok_n > 0 and fail_n == 0,
                level="info" if fail_n == 0 else "warn",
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
