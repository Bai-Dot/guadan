"""Guadan automation engine — WebSocket server for Electron UI."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

# Ensure engine root on path (source) / frozen bootstrap
from runtime_paths import engine_root, ensure_playwright_browsers_env

ensure_playwright_browsers_env()
ROOT = engine_root()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import websockets

from adapters.dd373 import Dd373Adapter
from adapters.itembay import ItembayAdapter
from adapters.itemmania import ItemmaniaAdapter
from adapters.mock import MockAdapter, use_mock
from core.risk import RiskManager
from core.scheduler import Scheduler
from db.database import Database

HOST = "127.0.0.1"
# 多客户端：每实例独立端口（Electron 设 GUADAN_ENGINE_PORT=8765+slot）
PORT = int((os.environ.get("GUADAN_ENGINE_PORT") or "8765").strip() or "8765")


class Engine:
    def __init__(self) -> None:
        self.db = Database()
        if use_mock():
            self.adapters = {
                "itembay": MockAdapter("itembay"),
                "itemmania": MockAdapter("itemmania"),
                "dd373": MockAdapter("dd373"),
            }
            print("[guadan-engine] MOCK mode enabled", flush=True)
        else:
            self.adapters = {
                "itembay": ItembayAdapter(),
                "itemmania": ItemmaniaAdapter(),
                "dd373": Dd373Adapter(),
            }
        self.risk = RiskManager()
        self.clients: set[Any] = set()
        self.scheduler = Scheduler(
            self.db, self.adapters, self.risk, self.broadcast_event
        )
        self._orders_cache: dict[str, list[dict[str, Any]]] = {
            "itembay": [],
            "itemmania": [],
            "dd373": [],
        }
        self._login_tasks: dict[str, asyncio.Task[Any]] = {}

    async def start(self) -> None:
        await self.db.connect()
        await self.log_system("引擎已启动")
        try:
            async with websockets.serve(self.handler, HOST, PORT):
                print(f"[guadan-engine] ws://{HOST}:{PORT}", flush=True)
                await asyncio.Future()
        except OSError as exc:
            if getattr(exc, "winerror", None) == 10048 or getattr(exc, "errno", None) in (
                10048,
                98,
            ):
                # 另一客户端已占用：安静退出，供 Electron 复用，勿再杀抢端口
                print(
                    f"[guadan-engine] port {PORT} already running — exit",
                    flush=True,
                )
                raise SystemExit(0) from exc
            raise

    async def log_system(self, msg: str) -> None:
        entry = await self.db.add_log("system", msg, action="engine")
        await self.broadcast_event("log", entry)

    async def broadcast_event(self, action: str, payload: dict[str, Any]) -> None:
        msg = json.dumps(
            {"type": "event", "action": action, "payload": payload},
            ensure_ascii=False,
            default=str,
        )
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def handler(self, ws: Any) -> None:
        self.clients.add(ws)
        try:
            # Send full state on connect
            await ws.send(
                json.dumps(
                    {
                        "type": "event",
                        "action": "state",
                        "payload": await self.build_state(),
                    },
                    ensure_ascii=False,
                    default=str,
                )
            )
            async for raw in ws:
                req_id = None
                action = ""
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    await self._reply(
                        ws, None, "error", {"message": "invalid json"}
                    )
                    continue
                req_id = data.get("id")
                action = data.get("action") or ""
                payload = data.get("payload") or {}
                # 全部命令异步执行：挂单改价/显示/刷新等会卡数分钟，
                # 若 await 在收包循环里，整窗像「未响应」（停不了、点不动）。
                asyncio.create_task(
                    self._handle_command(ws, req_id, action, payload)
                )
        finally:
            self.clients.discard(ws)

    async def _handle_command(
        self,
        ws: Any,
        req_id: Any,
        action: str,
        payload: dict[str, Any],
    ) -> None:
        try:
            result = await self.dispatch(action, payload)
            await self._reply(ws, req_id, "response", result, action=action)
        except asyncio.CancelledError:
            # 自动上架被 pause 取消：仍回包，避免前端一直转圈
            if action == "auto_list.run":
                await self._reply(
                    ws,
                    req_id,
                    "response",
                    {
                        "ok": False,
                        "aborted": True,
                        "error": "已暂停上架",
                        "results": [],
                        "ok_count": 0,
                        "fail_count": 0,
                        "paused_count": 0,
                    },
                    action=action,
                )
            else:
                raise
        except Exception as exc:
            traceback.print_exc()
            await self._reply(
                ws,
                req_id,
                "error",
                {"message": str(exc), "action": action},
                action=action,
            )

    async def _reply(
        self,
        ws: Any,
        req_id: Any,
        typ: str,
        payload: dict[str, Any],
        action: str = "",
    ) -> None:
        await ws.send(
            json.dumps(
                {
                    "id": req_id,
                    "type": typ,
                    "action": action,
                    "payload": payload,
                },
                ensure_ascii=False,
                default=str,
            )
        )

    async def build_state(self) -> dict[str, Any]:
        jobs = await self.db.list_jobs()
        settings = await self.db.get_settings()
        logs = await self.db.list_logs()
        accounts = {
            "itembay": await self.db.get_account("itembay"),
            "itemmania": await self.db.get_account("itemmania"),
            "dd373": await self.db.get_account("dd373"),
        }
        return {
            "jobs": jobs,
            "settings": settings,
            "logs": logs,
            "accounts": accounts,
            "platform_status": self.scheduler.platform_status(),
            "orders": self._orders_cache,
            "markets": self.scheduler.get_last_market(),
        }

    async def _try_attach_browser(
        self, adapter: Any, *, foreground: bool = False
    ) -> bool:
        """Reuse existing Chromium without closing or relaunching."""
        if not hasattr(adapter, "ensure_browser"):
            return False
        from adapters.browser_util import (
            bind_active_page,
            cdp_port_open,
            profile_cdp_port,
            session_alive,
            show_browser_window,
            try_reconnect_over_cdp,
            wire_browser_session,
        )

        bind_active_page(
            adapter,
            getattr(adapter, "_context", None),
            getattr(adapter, "_page", None),
        )
        page = getattr(adapter, "_page", None)
        ctx = getattr(adapter, "_context", None)
        if page and await session_alive(ctx, page):
            if foreground:
                await show_browser_window(page)
            return True
        profile = getattr(adapter, "profile_path", None)
        if profile:
            reconnected = await try_reconnect_over_cdp(profile)
            if reconnected:
                adapter._pw, adapter._context, adapter._page = reconnected
                wire_browser_session(adapter)
                bind_active_page(adapter, adapter._context, adapter._page)
                page = getattr(adapter, "_page", None)
                if page and await session_alive(adapter._context, page):
                    if foreground:
                        await show_browser_window(page)
                    return True
            # Chromium still running — do not kill/relaunch on refresh
            if cdp_port_open(profile_cdp_port(profile)):
                return False
        return await adapter.ensure_browser(
            headless=False, foreground=foreground, force=False
        )

    async def _ensure_user_browser(
        self, adapter: Any, *, foreground: bool = False
    ) -> bool:
        """Attach or launch browser (login / 启动浏览器)."""
        if await self._try_attach_browser(adapter, foreground=foreground):
            return True
        return await adapter.ensure_browser(
            headless=False, foreground=foreground, force=True
        )

    async def _fill_my_name(self, platform: str, nick: str) -> None:
        """Fill empty「我的名字」with Itembay seller nick (e.g. rbjardin23).

        Never use login id (credentials.username) — that is not the market seller name.
        """
        nick = (nick or "").strip()
        if not nick or nick in ("마이페이지", "마이베이", "마이룸"):
            return
        try:
            from db.credentials import get_cred

            login_id = (get_cred(platform).get("username") or "").strip()
            if login_id and nick.lower() == login_id.lower():
                return
        except Exception:
            pass
        jobs = await self.db.list_jobs()
        changed = False
        for j in jobs:
            if j.get("platform") != platform:
                continue
            if (j.get("my_name") or "").strip():
                continue
            await self.db.upsert_job({**j, "my_name": nick})
            changed = True
        if changed:
            await self.scheduler.log(
                platform, f"已自动填入「我的名字」: {nick}", action="account"
            )

    def _action_lock_platform(
        self, action: str, payload: dict[str, Any]
    ) -> str | None:
        """需串行占用浏览器 page 的指令 → 平台名；monitor.refresh_hang 自带锁。"""
        if action in (
            "platform.login",
            "platform.start_browser",
            "platform.stop_browser",
            "platform.status",
            "platform.refresh_orders",
            "platform.hide_orders",
            "platform.show_orders",
            "platform.delete_orders",
            "auto_list.run",
        ):
            p = payload.get("platform")
            if action.startswith("auto_list"):
                p = p or "itemmania"
            key = str(p or "").strip()
            return key or None
        return None

    async def dispatch(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        _locked_platform: str | None = None,
    ) -> dict[str, Any]:
        # 多窗口同改一平台时，同一 adapter/page 必须串行，否则会「找不到」挂单
        lock_platform = self._action_lock_platform(action, payload)
        if lock_platform and lock_platform != _locked_platform:
            async with self.scheduler.adapter_lock(lock_platform):
                return await self.dispatch(
                    action, payload, _locked_platform=lock_platform
                )

        if action == "ping":
            return {"ok": True}

        if action == "get_state":
            return await self.build_state()

        if action == "logs.clear":
            await self.db.clear_logs()
            await self.broadcast_event("state", await self.build_state())
            return {"ok": True}

        if action == "settings.update":
            settings = await self.db.update_settings(payload)
            await self.broadcast_event("state", await self.build_state())
            return {"settings": settings}

        if action == "monitor.update":
            job = await self.db.upsert_job(payload)
            await self.broadcast_event("state", await self.build_state())
            return {"job": job}

        if action == "monitor.start":
            job = payload.get("job") or payload
            # Hang-order driven mode (listing tab)
            if payload.get("mode") == "hang" or job.get("mode") == "hang":
                platform = (
                    payload.get("platform")
                    or job.get("platform")
                    or "itembay"
                )
                live = job.get("live_trade") if isinstance(job, dict) else None
                if live is None:
                    live = payload.get("live_trade")
                dry = payload.get("dry_run")
                if dry is None and isinstance(job, dict):
                    dry = job.get("dry_run")
                settings_patch: dict[str, str] = {}
                if live is not None:
                    settings_patch["live_trade_enabled"] = "1" if live else "0"
                if dry is not None:
                    settings_patch["dry_run_enabled"] = "1" if dry else "0"
                if settings_patch:
                    await self.db.update_settings(settings_patch)
                # 纠正：登录账号名不能当卖家昵称
                try:
                    from db.credentials import get_cred

                    login_id = (get_cred(platform).get("username") or "").strip().lower()
                except Exception:
                    login_id = ""
                jobs = await self.db.list_jobs()
                for j in jobs:
                    if j.get("platform") != platform:
                        continue
                    cur = (j.get("my_name") or "").strip()
                    if login_id and cur.lower() == login_id:
                        await self.db.upsert_job({**j, "my_name": ""})
                acct = await self.db.get_account(platform)
                nick = (acct.get("username") or "").strip()
                if nick and (not login_id or nick.lower() != login_id):
                    await self._fill_my_name(platform, nick)
                unit_prices_raw = payload.get("unit_prices") or {}
                if not isinstance(unit_prices_raw, dict):
                    unit_prices_raw = {}
                unit_prices = {
                    str(k).strip(): int(v or 0)
                    for k, v in unit_prices_raw.items()
                    if str(k).strip() and int(v or 0) > 0
                }
                quantities_raw = payload.get("quantities") or {}
                if not isinstance(quantities_raw, dict):
                    quantities_raw = {}
                quantities = {
                    str(k).strip(): str(v or "").strip()
                    for k, v in quantities_raw.items()
                    if str(k).strip() and str(v or "").strip()
                }
                await self.scheduler.start_platform_hang(
                    platform,
                    unit_prices=unit_prices or None,
                    quantities=quantities or None,
                )
                return {"ok": True, "mode": "hang", "platform": platform}
            if "id" in job:
                await self.db.upsert_job(job)
                jid = job["id"]
            else:
                raise ValueError("job.id required")
            await self.scheduler.start_job(jid)
            return {"ok": True, "job_id": jid}

        if action == "monitor.stop":
            platform = payload.get("platform")
            if payload.get("mode") == "hang" and platform:
                await self.scheduler.stop_platform_hang(platform)
                return {"ok": True, "mode": "hang"}
            if platform:
                st = self.scheduler.platform_status().get(platform, {})
                if str(st.get("job_id") or "").startswith("hang:"):
                    await self.scheduler.stop_platform_hang(platform)
                    return {"ok": True, "mode": "hang"}
            jid = payload.get("job_id")
            await self.scheduler.stop_job(jid)
            return {"ok": True}

        if action == "monitor.refresh":
            jid = payload.get("job_id")
            if not jid:
                jobs = await self.db.list_jobs()
                enabled = [j for j in jobs if j.get("enabled")]
                if not enabled:
                    # refresh first job of active platform preference
                    jid = jobs[0]["id"] if jobs else None
                else:
                    jid = enabled[0]["id"]
            if not jid:
                raise ValueError("no job to refresh")
            result = await self.scheduler.refresh_once(jid)
            return {"ok": True, "result": {"count": len(result.get("listings") or [])}}

        if action == "platform.login":
            platform = payload.get("platform")
            adapter = self.adapters.get(platform)
            if not adapter:
                raise ValueError(f"unknown platform: {platform}")
            from db.credentials import cred_path, get_cred

            cred = get_cred(platform)
            user = payload.get("username") or cred.get("username") or ""
            pwd = payload.get("password") or cred.get("password") or ""
            if not str(user).strip() or not str(pwd).strip():
                from db.credentials import (
                    _migrate_credentials_if_needed,
                    cred_path,
                    get_cred,
                    load_credentials,
                )

                path = cred_path()
                path.parent.mkdir(parents=True, exist_ok=True)
                _migrate_credentials_if_needed(path)
                cred = get_cred(platform)
                user = payload.get("username") or cred.get("username") or ""
                pwd = payload.get("password") or cred.get("password") or ""
            if not str(user).strip() or not str(pwd).strip():
                path = cred_path()
                try:
                    if not path.exists():
                        load_credentials()
                    import subprocess

                    subprocess.Popen(
                        ["explorer", str(path.parent)],
                        shell=False,
                    )
                except Exception:
                    pass
                raise ValueError(
                    f"未配置 {platform} 账号密码。\n"
                    f"已打开配置文件夹，请编辑 credentials.json 后重试：\n"
                    f"{path}\n\n"
                    f"也可把 credentials.json 放在便携版 exe 同目录。"
                )
            await self.scheduler.log(
                platform,
                f"正在登录账号 {user or '(未配置)'}，如遇验证码请在浏览器中完成…",
            )
            await self.broadcast_event(
                "login.required",
                {
                    "platform": platform,
                    "message": "正在自动填写账号；如遇验证码请手动完成",
                },
            )
            try:
                plat_key = str(platform or "")
                existing = self._login_tasks.get(plat_key)
                if existing is not None and not existing.done():
                    await self.scheduler.log(
                        platform,
                        "登录进行中，请在浏览器完成验证码…",
                        action="login",
                    )
                    status = await existing
                else:
                    async def _login_job() -> dict[str, Any]:
                        return await adapter.login(username=user, password=pwd)

                    task = asyncio.create_task(_login_job())
                    self._login_tasks[plat_key] = task
                    try:
                        status = await task
                    except asyncio.CancelledError:
                        status = {
                            "logged_in": False,
                            "username": "",
                            "balance": "",
                            "cancelled": True,
                        }
                    finally:
                        if self._login_tasks.get(plat_key) is task:
                            self._login_tasks.pop(plat_key, None)
            except Exception as exc:
                await self.scheduler.log(
                    platform,
                    f"浏览器启动/登录失败: {exc}",
                    success=False,
                )
                raise
            if status.get("fill_failed"):
                await self.scheduler.log(
                    platform,
                    status.get("error")
                    or "已读取账号，但未能自动填入登录框，请在浏览器手动填写",
                    success=False,
                    action="login",
                )
            nick = (status.get("username") or "").strip()
            # Prefer seller nick from page; keep login id only if nick missing
            await self.db.upsert_account(
                platform,
                username=nick or user,
                balance=status.get("balance") or "",
                profile_path=status.get("profile_path") or "",
            )
            if nick:
                await self._fill_my_name(platform, nick)
            st = self.scheduler.platform_status().get(platform, {})
            st = {
                **st,
                "logged_in": bool(status.get("logged_in")),
                "status": "logged_in" if status.get("logged_in") else "login_required",
            }
            self.scheduler._platform_status[platform] = st
            await self.broadcast_event(
                "status.updated", {"platform": platform, **st}
            )
            await self.broadcast_event("state", await self.build_state())
            await self.scheduler.log(
                platform,
                "登录成功" if status.get("logged_in") else "仍未检测到登录态（可手动完成验证码后重试）",
                success=bool(status.get("logged_in")),
            )
            return status

        if action == "platform.start_browser":
            platform = payload.get("platform")
            adapter = self.adapters.get(platform)
            if not adapter:
                raise ValueError(f"unknown platform: {platform}")
            if not hasattr(adapter, "ensure_browser"):
                raise ValueError(f"platform has no browser: {platform}")
            force = bool(payload.get("force", False))
            home_urls = {
                "itembay": "https://www.itembay.com/",
                "itemmania": "https://www.itemmania.com/",
            }
            plat_name = "Bay" if platform == "itembay" else "Mania"
            await self.scheduler.log(
                platform,
                f"正在启动 {plat_name} 浏览器…",
                action="browser",
            )
            try:
                from adapters.browser_util import (
                    clear_profile_locks,
                    session_alive,
                )

                ctx = getattr(adapter, "_context", None)
                page = getattr(adapter, "_page", None)
                alive = await session_alive(ctx, page)
                if force and not alive:
                    if hasattr(adapter, "close"):
                        await adapter.close()
                    profile = getattr(adapter, "profile_path", None)
                    if profile:
                        clear_profile_locks(profile)
                from adapters.browser_util import dismiss_restore_bubble

                await adapter.ensure_browser(
                    headless=False, foreground=True, force=True
                )
                url = home_urls.get(str(platform or ""))
                if url and adapter.page:
                    try:
                        await adapter.page.goto(
                            url,
                            wait_until="domcontentloaded",
                            timeout=45000,
                        )
                        await dismiss_restore_bubble(adapter.page)
                    except Exception as nav_exc:
                        await self.scheduler.log(
                            platform,
                            f"打开首页失败: {nav_exc}",
                            level="warn",
                            action="browser",
                        )
                status = await adapter.check_status(
                    navigate=False, launch_browser=False
                )
            except Exception as exc:
                await self.scheduler.log(
                    platform,
                    f"启动浏览器失败: {exc}",
                    level="error",
                    action="browser",
                    success=False,
                )
                raise
            nick = (status.get("username") or "").strip()
            if nick:
                await self._fill_my_name(platform, nick)
            st = {
                **self.scheduler.platform_status().get(platform, {}),
                "logged_in": bool(status.get("logged_in")),
                "status": "logged_in" if status.get("logged_in") else "browser_ready",
            }
            self.scheduler._platform_status[platform] = st
            await self.broadcast_event(
                "status.updated", {"platform": platform, **st}
            )
            await self.scheduler.log(
                platform,
                "浏览器已启动"
                + (" · 已登录" if status.get("logged_in") else " · 请登录"),
                action="browser",
                success=True,
            )
            return {"ok": True, "restarted": True, **status}

        if action == "platform.stop_browser":
            platform = str(payload.get("platform") or "").strip()
            adapter = self.adapters.get(platform)
            if not adapter:
                raise ValueError(f"unknown platform: {platform}")
            prev = self._login_tasks.pop(platform, None)
            if prev and not prev.done():
                prev.cancel()
                try:
                    await prev
                except asyncio.CancelledError:
                    pass
            adapter._browser_suppressed = True
            if hasattr(adapter, "close"):
                await adapter.close()
            await self.scheduler.log(
                platform,
                "浏览器已关闭（不会再自动打开）",
                action="browser",
                success=True,
            )
            return {"ok": True}

        if action == "platform.status":
            platform = payload.get("platform")
            adapter = self.adapters.get(platform)
            if not adapter:
                raise ValueError(f"unknown platform: {platform}")
            status = await adapter.check_status(
                navigate=False, launch_browser=False
            )
            nick = (status.get("username") or "").strip()
            await self.db.upsert_account(
                platform,
                username=nick,
                balance=status.get("balance") or "",
                profile_path=status.get("profile_path") or "",
            )
            if nick:
                await self._fill_my_name(platform, nick)
            st = {
                **self.scheduler.platform_status().get(platform, {}),
                "logged_in": bool(status.get("logged_in")),
                "status": "logged_in" if status.get("logged_in") else "idle",
            }
            self.scheduler._platform_status[platform] = st
            await self.broadcast_event("status.updated", {"platform": platform, **st})
            await self.broadcast_event("state", await self.build_state())
            return status

        if action == "platform.refresh_orders":
            platform = payload.get("platform")
            adapter = self.adapters.get(platform)
            if not adapter:
                raise ValueError(f"unknown platform: {platform}")
            try:
                if not await self._try_attach_browser(adapter):
                    raise RuntimeError(
                        "无法连接浏览器。请先点「关闭浏览器」，再点「登录」或「启动浏览器」，"
                        "不要直接点刷新。"
                    )
                status = await adapter.check_status(
                    navigate=True, launch_browser=False
                )
            except TypeError:
                if not await self._try_attach_browser(adapter):
                    raise RuntimeError("无法连接浏览器")
                status = await adapter.check_status()
            except Exception as exc:
                await self.scheduler.log(
                    platform,
                    f"刷新挂单失败: {exc}",
                    success=False,
                    action="orders",
                )
                return {
                    "orders": [],
                    "logged_in": False,
                    "error": str(exc),
                }
            if status.get("browser_closed"):
                await self.scheduler.log(
                    platform,
                    "浏览器已关闭，请先点「启动浏览器」或「登录」",
                    success=False,
                    action="orders",
                )
                return {"orders": [], "logged_in": False, "browser_closed": True}
            if platform == "itemmania" and not status.get("logged_in"):
                await self.scheduler.log(
                    platform,
                    "未登录：请先点 Mania「登录」，在弹出的 Chromium 完成验证码后再刷新挂单"
                    "（普通浏览器里已登录不算）",
                    success=False,
                    action="orders",
                )
                return {"orders": [], "logged_in": False}
            nick = (status.get("username") or "").strip()
            if status.get("balance") or nick:
                await self.db.upsert_account(
                    platform,
                    username=nick,
                    balance=status.get("balance") or "",
                    profile_path=status.get("profile_path") or "",
                )
            if nick:
                await self._fill_my_name(platform, nick)
            try:
                orders = await adapter.fetch_my_orders()
            except RuntimeError as exc:
                await self.scheduler.log(
                    platform,
                    str(exc),
                    success=False,
                    action="orders",
                )
                return {"orders": [], "logged_in": False, "error": str(exc)}
            order_dicts = [o.to_dict() for o in orders]
            self._orders_cache[platform] = order_dicts
            if hasattr(self.scheduler, "_my_orders"):
                self.scheduler._my_orders[platform] = order_dicts
            account = await self.db.get_account(platform)
            await self.broadcast_event(
                "orders.updated",
                {
                    "platform": platform,
                    "orders": order_dicts,
                    "user": status.get("username")
                    or account.get("username")
                    or "",
                    "balance": status.get("balance")
                    or account.get("balance")
                    or "",
                },
            )
            stage_n = {"판매등록": 0, "결제대기": 0, "판매진행": 0}
            for o in order_dicts:
                st = str((o.get("raw") or {}).get("stage") or "판매등록")
                if st in stage_n:
                    stage_n[st] += 1
                else:
                    stage_n["판매등록"] += 1
            await self.scheduler.log(
                platform,
                f"我的挂单刷新: {len(order_dicts)}条"
                f"（挂售 {stage_n['판매등록']} · 等待支付 {stage_n['결제대기']} · 正在销售 {stage_n['판매진행']}）",
                action="orders",
            )
            return {"orders": order_dicts}

        if action == "platform.hide_orders":
            platform = payload.get("platform")
            adapter = self.adapters.get(platform)
            if not adapter or not hasattr(adapter, "set_orders_visibility"):
                raise ValueError(f"platform {platform} 不支持隐藏挂单")
            if not await self._ensure_user_browser(adapter):
                raise RuntimeError("浏览器未启动，请先点「启动浏览器」或「登录」")
            ids = payload.get("order_ids")
            result = await adapter.set_orders_visibility(hide=True, order_ids=ids)
            try:
                from adapters.browser_util import hide_browser_window

                await hide_browser_window(
                    getattr(adapter, "page", None)
                    or getattr(adapter, "_page", None)
                )
            except Exception:
                pass
            await self.scheduler.log(
                platform,
                f"一键隐藏: 点击 {len(result.get('clicked') or [])} / "
                f"扫描 {result.get('scanned', 0)}"
                + (
                    f" · 剩余 {result.get('remaining')}"
                    if result.get("remaining") not in (None, 0)
                    else ""
                )
                + (
                    f" · how={result.get('how')}"
                    if result.get("how")
                    else ""
                )
                + (
                    f" · err={result.get('skipped')}"
                    if result.get("skipped")
                    else ""
                ),
                action="hide",
                success=bool(result.get("ok")),
            )
            try:
                await self.dispatch(
                    "platform.refresh_orders",
                    {"platform": platform},
                    _locked_platform=_locked_platform or platform,
                )
            except Exception:
                pass
            return result

        if action == "platform.show_orders":
            platform = payload.get("platform")
            adapter = self.adapters.get(platform)
            if not adapter or not hasattr(adapter, "set_orders_visibility"):
                raise ValueError(f"platform {platform} 不支持显示挂单")
            if not await self._ensure_user_browser(adapter):
                raise RuntimeError("浏览器未启动，请先点「启动浏览器」或「登录」")
            ids = payload.get("order_ids")
            result = await adapter.set_orders_visibility(hide=False, order_ids=ids)
            try:
                from adapters.browser_util import hide_browser_window

                await hide_browser_window(
                    getattr(adapter, "page", None)
                    or getattr(adapter, "_page", None)
                )
            except Exception:
                pass
            hows = (result.get("select") or {}).get("hows") or []
            await self.scheduler.log(
                platform,
                f"一键显示: 点击 {len(result.get('clicked') or [])} 次 · "
                f"剩余숨김해제 {result.get('remaining', '?')} · "
                f"how={hows or '-'} · "
                f"err={result.get('skipped') or '-'}",
                action="show",
                success=bool(result.get("ok"))
                and int(result.get("remaining") or 0) == 0,
            )
            try:
                await self.dispatch(
                    "platform.refresh_orders",
                    {"platform": platform},
                    _locked_platform=_locked_platform or platform,
                )
            except Exception:
                pass
            return result

        if action == "platform.delete_orders":
            platform = payload.get("platform")
            adapter = self.adapters.get(platform)
            if not adapter or not hasattr(adapter, "delete_orders"):
                raise ValueError(f"platform {platform} 不支持一键删除（目前仅 Itemmania）")
            if not await self._ensure_user_browser(adapter):
                raise RuntimeError("浏览器未启动，请先点「启动浏览器」或「登录」")
            ids = payload.get("order_ids")
            result = await adapter.delete_orders(order_ids=ids)
            try:
                from adapters.browser_util import hide_browser_window

                await hide_browser_window(
                    getattr(adapter, "page", None)
                    or getattr(adapter, "_page", None)
                )
            except Exception:
                pass
            await self.scheduler.log(
                platform,
                f"一键删除: 点击 {len(result.get('clicked') or [])} / "
                f"扫描 {result.get('scanned', 0)}"
                + (
                    f" · 剩余 {result.get('remaining')}"
                    if result.get("remaining") not in (None, 0)
                    else ""
                )
                + (
                    f" · how={result.get('how')}"
                    if result.get("how")
                    else ""
                )
                + (
                    f" · err={result.get('skipped')}"
                    if result.get("skipped")
                    else ""
                ),
                action="delete",
                success=bool(result.get("ok")),
            )
            try:
                await self.dispatch(
                    "platform.refresh_orders",
                    {"platform": platform},
                    _locked_platform=_locked_platform or platform,
                )
            except Exception:
                pass
            return result

        if action == "monitor.refresh_hang":
            """一单一单：显示→算价→改价。order_ids 为本窗口勾选，避免双客户端冲掉共享 settings。"""
            platform = payload.get("platform") or "itembay"
            raw_ids = payload.get("order_ids", None)
            order_ids: list[str] | None = None
            if isinstance(raw_ids, list):
                order_ids = [
                    str(x).strip() for x in raw_ids if str(x).strip()
                ]
            unit_prices_raw = payload.get("unit_prices") or {}
            if not isinstance(unit_prices_raw, dict):
                unit_prices_raw = {}
            unit_prices = {
                str(k).strip(): int(v or 0)
                for k, v in unit_prices_raw.items()
                if str(k).strip() and int(v or 0) > 0
            }
            quantities_raw = payload.get("quantities") or {}
            if not isinstance(quantities_raw, dict):
                quantities_raw = {}
            quantities = {
                str(k).strip(): str(v or "").strip()
                for k, v in quantities_raw.items()
                if str(k).strip() and str(v or "").strip()
            }
            result = await self.scheduler.refresh_platform_hang_orders(
                platform,
                order_ids=order_ids,
                unit_prices=unit_prices,
                quantities=quantities,
            )
            orders = self.scheduler._my_orders.get(platform) or []
            self._orders_cache[platform] = orders
            account = await self.db.get_account(platform)
            await self.broadcast_event(
                "orders.updated",
                {
                    "platform": platform,
                    "orders": orders,
                    "user": account.get("username") or "",
                    "balance": account.get("balance") or "",
                },
            )
            await self.scheduler.log(
                platform,
                f"一键修改: {result.get('worked', 0)}条（一单一单）",
                action="relist",
                success=True,
            )
            await self.broadcast_event("state", await self.build_state())
            return {"ok": True, "result": result}

        if action == "auto_list.run":
            servers_raw = payload.get("servers")
            servers: list[str] = []
            if isinstance(servers_raw, list):
                servers = [str(s).strip() for s in servers_raw if str(s).strip()]
            elif payload.get("server"):
                servers = [str(payload.get("server") or "").strip()]
            unit_prices = payload.get("unit_prices") or {}
            if not isinstance(unit_prices, dict):
                unit_prices = {}
            result = await self.scheduler.run_auto_list(
                platform=payload.get("platform") or "itemmania",
                label=payload.get("label") or "塔2",
                servers=servers,
                server=str(payload.get("server") or ""),
                quantity=str(payload.get("quantity") or "1억"),
                unit_price=int(payload.get("unit_price") or 0),
                unit_prices={str(k): int(v or 0) for k, v in unit_prices.items()},
                trade_unit=int(payload.get("trade_unit") or 1000),
                title=str(payload.get("title") or ""),
                character=str(payload.get("character") or ""),
                description=str(payload.get("description") or ""),
                dry_run=bool(payload.get("dry_run", True)),
            )
            if result.get("ok") and not result.get("dry_run"):
                # 实盘成功后刷一下挂单（已持有同平台锁，勿再进外层锁）
                try:
                    await self.dispatch(
                        "platform.refresh_orders",
                        {"platform": payload.get("platform") or "itemmania"},
                        _locked_platform=_locked_platform
                        or (payload.get("platform") or "itemmania"),
                    )
                except Exception:
                    pass
            return result

        if action == "auto_list.pause":
            # 不占 adapter 锁：可在 run 进行中打断
            result = await self.scheduler.pause_auto_list()
            return result

        if action == "platform.stop":
            platform = payload.get("platform")
            jobs = await self.db.list_jobs()
            for j in jobs:
                if j["platform"] == platform and j.get("enabled"):
                    await self.scheduler.stop_job(j["id"])
            return {"ok": True}

        raise ValueError(f"unknown action: {action}")


async def main() -> None:
    engine = Engine()
    try:
        await engine.start()
    finally:
        for ad in engine.adapters.values():
            try:
                await ad.close()
            except Exception:
                pass
        await engine.db.close()


if __name__ == "__main__":
    asyncio.run(main())
